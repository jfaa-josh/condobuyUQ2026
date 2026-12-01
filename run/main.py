"""Main entry point (as opposed to run/manual/'s one-off, source-specific API build scripts).

A run: load the deck (the inputs), check the forecast data's freshness (warning only; --refresh re-runs stale
run/manual build scripts -- live API calls, off by default), open the run database (<workspace>/condobuy.sqlite,
condobuyuq2026.store), start a run whose inputs snapshot is the deck, then run the pipeline
(condobuyuq2026.pipeline): every stage in dependency order (condobuyuq2026.pipeline.stages):

  build stages  founding fits copied into the run, forecast checks, derived latents, rental priors, the manager
                comparison, carrying-cost priors
  case stages   per rent case (lease, portfolio, its taxes) and per buy scenario (acquisition, classification,
                financing, carrying costs, rental operations, personal use, taxes, exit, ΔW)
  run outputs   the summary across scenarios, every warning, the run manifest (condobuyuq2026.pipeline.outputs)

Everything a run produces -- results, the models it used, the data for every plot -- goes into the run database;
plots are drawn on demand (condobuyuq2026.plotting.registry.render_plot), never during a run. Any exception marks
the run "failed". A single stage can be re-run later from a saved run (condobuyuq2026.pipeline.run.rerun_stage).

Model builds project as far as the sweep's longest scenario.horizon_years (input_deck.get_build_horizon_months);
every reporting/solver setting comes from the deck's `run` section.

Run with: uv run python run/main.py            (offline; saved data and founding fits only)
          uv run python run/main.py --refresh  (also refreshes stale forecast_models -- live API calls)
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
from condobuyuq2026.pipeline.run import run_pipeline
from condobuyuq2026.reporting import print_stale_forecast_models_warning
from condobuyuq2026.store import Store


def main(refresh: bool) -> None:
    started = datetime.now().astimezone()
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
        ctx = dataclasses.replace(ctx, run=store.start_run("scenario_run", inputs_json=json.dumps(deck)))
        try:
            run_pipeline(ctx, stale_forecasts, started)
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
