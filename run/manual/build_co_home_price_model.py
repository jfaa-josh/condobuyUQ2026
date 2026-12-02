"""Manual script: build forecast_models.home_price (Denver-metro home price appreciation) from
real FRED data.

Pulls the S&P/Case-Shiller Denver-Metro Home Price Index (NSA) from FRED, saves it to
workspace/data/raw/, then fits a continuous-time OU (mean-reverting) model to its annual log growth rate
and saves it to workspace/models/<MODEL_NAME>/fit.json for reuse (see
condobuyuq2026.models.ou.fit_annual_ou for the fitting method -- same one build_general_price_model.py
uses; nothing about it is CPI-specific). Also stores the data for two sanity-check plots in the run
database (a "model_build" run; draw them on the GUI's Results page): the projected price-level term
structure (needs a starting price, p0) and the projected monthly growth-rate path (doesn't -- see
models.ou.project_monthly_rate for why these are different shapes).

NOTE ON THE SERIES: DNXRNSA is a Denver METRO index, not Summit County/Keystone specifically --
there's no dedicated mountain-resort-town Case-Shiller index. Treated as the best available proxy
for local home price appreciation; not the same thing as national CPI (see forecast_models.general
for that).

Run with: uv run python run/manual/build_co_home_price_model.py

NOTE: this makes a real call against FRED's public CSV endpoint. Unlike BLS, FRED has no API key
and no documented daily quota for this endpoint, but still don't loop/hammer it needlessly.
"""

from condobuyuq2026.input_deck import get_outer_band, get_report_quantiles
from condobuyuq2026.presets import load_default_inputs
from condobuyuq2026.sessions import to_deck
from condobuyuq2026.context import RunContext
from condobuyuq2026.plotting.registry import save_plot
from condobuyuq2026.raw_data import load_raw_csv, save_raw_csv, to_monthly_series
from condobuyuq2026.data_sources import fetch_fred_series, filter_monthly
from condobuyuq2026.models.ou import fit_annual_ou, project_monthly_rate, project_term_structure, save_fit
from condobuyuq2026.store import Store
from condobuyuq2026.freshness import STANDARD_FIT_NAMES
from condobuyuq2026.workspace import Workspace

# =============================================================================
# MANUAL INPUTS
# =============================================================================
FRED_SERIES_ID = "DNXRNSA"         # S&P/Case-Shiller Denver-Metro Home Price Index, NSA
MODEL_NAME = STANDARD_FIT_NAMES["home_price"]   # stable: each update rewrites data/raw/<MODEL_NAME>.csv + models/<MODEL_NAME>/
WORKSPACE = Workspace.default()   # $CONDOBUY_WORKSPACE or <repo>/workspace (see workspace.py)
DECK = to_deck(load_default_inputs())  # the default inputs: only the run settings (section 13) are read here
PROJECTION_HORIZON_MONTHS = 120   # the sanity plots project 10 years (runs project their own horizons)
OUTER_CI = get_outer_band(DECK)       # run.outer_band: the wide reference band every plot shows (dashed),
                                    # regardless of report_quantiles -- see plotting.forecast_plots
# =============================================================================


if __name__ == "__main__":
    data_points = fetch_fred_series(FRED_SERIES_ID)
    monthly_points = filter_monthly(data_points)  # no-op here -- FRED already reports M01-M12 only
    out_path = save_raw_csv(WORKSPACE, monthly_points, MODEL_NAME)
    print(f"Saved {len(monthly_points)} monthly observations to {out_path}")

    monthly_points = load_raw_csv(WORKSPACE, MODEL_NAME)
    print(f"Loaded {len(monthly_points)} monthly observations from {WORKSPACE.raw_csv_path(MODEL_NAME)}")

    hpi = to_monthly_series(monthly_points).dropna()
    fit = fit_annual_ou(hpi)
    print(
        f"Fitted OU model: i_inf={fit['i_inf']:.4f}/yr, tau={fit['tau']:.1f}mo, "
        f"phi_monthly={fit['phi_monthly']:.4f}, sig={fit['sig']:.4f}/yr, i0={fit['i0']:.4f}/yr"
    )

    fit_path = save_fit(fit, WORKSPACE.model_fit_path(MODEL_NAME))
    print(f"Saved fitted model to {fit_path}")

    # run.report_quantiles is [lo, ..., hi] (e.g. [0.1, 0.5, 0.9]) -- the outer two are the band
    # plotted below; the middle one(s) are implicit in the median line already plotted separately.
    report_quantiles = get_report_quantiles(DECK)
    projection_ci = (report_quantiles[0], report_quantiles[-1])

    # The plots are saved as plot data in a "model_build" run of the run database (drawn on demand,
    # plotting.registry.render_plot), like every other plot; the fit itself stays a file every run copies in.
    with Store(WORKSPACE) as store:
        ctx = RunContext(deck=DECK, workspace=WORKSPACE, run=store.start_run("model_build", label=MODEL_NAME))
        save_plot(
            ctx, "forecast_term_structure", f"model:{MODEL_NAME}",
            hpi,
            project_term_structure(fit, p0=hpi.iloc[-1], horizon_months=PROJECTION_HORIZON_MONTHS, ci=projection_ci),
            project_term_structure(fit, p0=hpi.iloc[-1], horizon_months=PROJECTION_HORIZON_MONTHS, ci=OUTER_CI),
            title=f"{MODEL_NAME} — fitted price-level projection ({int(projection_ci[0] * 100)}-{int(projection_ci[1] * 100)}% band)",
            outer_band=OUTER_CI,
        )
        save_plot(
            ctx, "forecast_monthly_rate", f"model:{MODEL_NAME}",
            project_monthly_rate(fit, horizon_months=PROJECTION_HORIZON_MONTHS, ci=projection_ci),
            project_monthly_rate(fit, horizon_months=PROJECTION_HORIZON_MONTHS, ci=OUTER_CI),
            title=f"{MODEL_NAME} — fitted monthly growth-rate projection ({int(projection_ci[0] * 100)}-{int(projection_ci[1] * 100)}% band)",
            outer_band=OUTER_CI,
        )
        ctx.require_run().finish("completed")
        print(f"Saved the term-structure and monthly-rate plot data to run {ctx.require_run().run_id} in {store.path}")
