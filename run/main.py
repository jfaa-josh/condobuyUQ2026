"""Main entry point (as opposed to run/manual/'s one-off, source-specific build scripts).

Stage 0: check every forecast_models entry's underlying raw data against its own expected
reporting lag. OFF by default: only with --refresh does a stale entry get its run/manual build
script re-run (live API calls, see condobuyuq2026.freshness.refresh_stale_forecast_models). Without
--refresh, stale entries just get a one-line warning and the run continues on the saved models.

Stage 0.5: check each founding forecast model against its own data (condobuyuq2026.utils.distribution_checks):
plot data forecast_fit_check (every training point over the fit's assumed distribution) and
forecast_horizon_check (the projection vs what actually happened, at 1 year and every horizon in the sweep), with a
warning when coverage strays beyond run.warning_thresholds.forecast_band_coverage.

Stage 1: combine the three fitted forecast_models (general/home_price/market) into each
derived_latents entry's model, per the deck's weights -- see
condobuyuq2026.utils.manual_utils.build_all_derived_latent_models for how, and input_deck.yaml's
derived_latents section comment for the formula being applied.

Stage 1.5: build every carrying_costs prior's CHANGE-MAGNITUDE model (unscaled, price=1.0 basis --
see condobuyuq2026.carrying_costs' own module docstring for why), rebuilt automatically every run
just like Stage 1 (see condobuyuq2026.utils.prior_utils' own module docstring for why this lives
apart from utils.manual_utils' genuinely one-off external-data-pulling scripts): the UNINFORMED
LEVEL+GROWTH entries (hoa_dues_annual/insurance_annual/maintenance_annual/special_assessment/
utilities, a hand-elicited level + a fitted derived-latent's own growth) plus market_value's own
INFORMED build (real-data + OU-projection change-magnitude, PLUS a fitness check against the
property's own known past reassessment value(s) -- see
condobuyuq2026.utils.prior_utils.build_market_value_informed_model) -- see
condobuyuq2026.utils.prior_utils.build_all_carrying_cost_prior_models and input_deck.yaml's
carrying_costs section comment.

Stage 2: run every scenario (see condobuyuq2026.scenarios.get_scenario_set), pairing each buy
scenario with its matching "rent" reference case's result -- each distinct reference case run only
once, even though multiple buy scenarios may share it (see condobuyuq2026.runner.run_scenarios).
Per buy scenario: acquisition costs, occupancy/tax classification, financing, carrying costs, rental
operations, personal use, taxes, exit (net equity at the sale), and ΔW = W_buy - W_rent against its
reference case (condobuyuq2026.delta_w: P(buy beats rent), the band, what drives it). Per reference
case: the lease (rent_reference), the invested portfolio (capital_markets) and its taxes. Each stage's
results and plot data go to the run database (cases buy:<scenario> and rent:rent_ref*).

Stage 3 (deck section 13, `run`; see condobuyuq2026.run_outputs): the cross-scenario summary
(stage result run:summary + plot data run_summary) and the run manifest (when, git commit, deck fingerprint,
run settings, forecast data dates and raw-data hashes, models and plot data saved, every warning) on the run's row.

STORAGE (P2, 2026-11-30): everything a run produces goes into ONE SQLite database, <workspace>/condobuy.sqlite
(condobuyuq2026.store): the run (its inputs snapshot = the deck, status, manifest), a snapshot of every model it
used or built, each case's stage results, and the data for every plot -- drawn on demand
(condobuyuq2026.plotting.registry.render_plot), never during a run. No result folders or image files.

The model builds (stages 1 and 1.5) project as far as the sweep's longest scenario.horizon_years
(input_deck.get_build_horizon_months). Every reporting/solver setting comes from the deck's `run`
section; only --refresh (live data pulls) is a command-line switch.

Run with: uv run python run/main.py            (offline; saved models only)
          uv run python run/main.py --refresh  (also refreshes stale forecast_models)
"""

import argparse
import dataclasses
import json
from datetime import datetime

from condobuyuq2026.context import RunContext
from condobuyuq2026.freshness import (
    FORECAST_MODEL_BUILD_SCRIPTS,
    is_forecast_model_stale,
    refresh_stale_forecast_models,
)
from condobuyuq2026.input_deck import get_build_horizon_months, snapshot_forecast_model_fits
from condobuyuq2026.reporting import (
    print_carrying_cost_prior_build_report,
    print_derived_latent_build_report,
    print_forecast_model_check_report,
    print_manager_comparison_report,
    print_rental_operations_prior_build_report,
    print_run_manifest_report,
    print_run_summary_report,
    print_stale_forecast_models_warning,
)
from condobuyuq2026.results import save_run_summary
from condobuyuq2026.run_outputs import collect_warnings, finish_run, summary_table
from condobuyuq2026.runner import run_scenarios
from condobuyuq2026.store import Store
from condobuyuq2026.utils.distribution_checks import build_all_forecast_model_checks
from condobuyuq2026.utils.manual_utils import build_all_derived_latent_models
from condobuyuq2026.utils.prior_utils import build_all_carrying_cost_prior_models
from condobuyuq2026.utils.rental_prior_utils import build_manager_comparison, build_rental_operations_prior_models


def main(refresh: bool) -> None:
    started = datetime.now().astimezone()
    # One explicit context for the whole run: the deck and the workspace (where every produced file goes).
    ctx = RunContext.from_deck_file()
    deck = ctx.deck

    if refresh:
        refresh_stale_forecast_models(ctx)
    stale_forecasts = [
        name
        for name in FORECAST_MODEL_BUILD_SCRIPTS
        if is_forecast_model_stale(name, deck["forecast_models"][name]["model_name"], ctx.workspace)
    ]
    if stale_forecasts and not refresh:
        print_stale_forecast_models_warning(stale_forecasts)

    with Store(ctx.workspace) as store:
        # The run: everything it produces goes into the run database; the deck is its inputs snapshot.
        ctx = dataclasses.replace(ctx, run=store.start_run("scenario_run", inputs_json=json.dumps(deck)))
        try:
            snapshot_forecast_model_fits(ctx)  # the founding fits, copied into the run

            # Stage 0.5: check each founding model against its own data (diagnostic plot data + coverage warnings).
            forecast_checks = build_all_forecast_model_checks(ctx)
            print_forecast_model_check_report(forecast_checks)

            build_horizon_months = get_build_horizon_months(deck)  # the sweep's longest horizon
            results = build_all_derived_latent_models(ctx, build_horizon_months)
            print_derived_latent_build_report(results)

            # Before the carrying-cost priors: utilities reads expected rented nights from these.
            rental_prior_results = build_rental_operations_prior_models(ctx)
            print_rental_operations_prior_build_report(rental_prior_results)
            print_manager_comparison_report(build_manager_comparison(ctx))

            carrying_cost_prior_results = build_all_carrying_cost_prior_models(ctx, build_horizon_months)
            print_carrying_cost_prior_build_report(carrying_cost_prior_results)

            print()
            run = run_scenarios(ctx)

            # Stage 3: run-level outputs (deck section 13).
            table = summary_table(run, ctx)
            save_run_summary(table, ctx)
            print_run_summary_report(len(table))
            warnings = collect_warnings(run, stale_forecasts, rental_prior_results, carrying_cost_prior_results, ctx,
                                        forecast_checks)
            manifest = finish_run(run, ctx, started, warnings)
            print_run_manifest_report(manifest, len(warnings), store.path)
        except BaseException:
            ctx.require_run().finish("failed")
            raise


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Run the condobuyUQ2026 pipeline.")
    parser.add_argument(
        "--refresh",
        action="store_true",
        help="Re-run stale forecast_models' build scripts (live API calls). Off by default.",
    )
    main(parser.parse_args().refresh)
