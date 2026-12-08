"""Distribution checks for the three FOUNDING forecast models (general, home_price, market): does each fitted
model's assumed distribution describe the data it was fitted from? (User request, 2026-11-28.) Rebuilt
offline on every run from the saved fit and workspace/data/raw -- no live API calls. Diagnostics only:
nothing downstream reads them except the run's warnings.

Two plots per model, saved as plot data in the run (owner model:<model_name>), plus the numbers
(model distribution_check/<model_name> in the run):

1. forecast_fit_check -- EVERY TRAINING POINT over the distribution the fit assumes for it. The fit
   (models.ou.fit_annual_ou) regresses each 12-month log growth a_(t+12) on the one a year earlier,
   a_(t+12) = alpha + beta x a_t + Gaussian residual (sd = the residual sd). So each point's assumed
   distribution is Normal(alpha + beta x a_t, resid_sd): drawn as a shaded band under the dots. Below: the
   standardized residuals as a histogram against the standard normal, and a QQ plot (straight line = Gaussian).

2. forecast_horizon_check -- THE PROJECTION against history, one time panel per horizon in use (1 year plus every
   scenario.horizon_months, in years). From every historical month t with h years of data after it, the model's own
   projection (models.ou.project_term_structure, started from the growth rate observed at t, a_t) gives a
   median and bands for the change over the next h years; the line is what actually happened. Reported:
   the share of actual outcomes inside the report band (nominal = its width, e.g. 80%) and the outer band
   (e.g. 98%), and the actual / model spread ratio (sd of the standardized outcomes; 1 = matches).

READ WITH CARE: in-sample (the same data fitted the model); consecutive start months overlap almost entirely,
so an h-year panel holds only about (years of data) / h independent outcomes. The 1-year projection and the
fit's own 12-month residual describe the SAME quantity; if their spreads differ, the projection step (an
integrated OU of the trailing 12-month rate) isn't consistent with the fit -- see capital_markets' KNOWN
LIMITATION for the market case.

Derived latents (adr, construction_cost, ...) aren't checked: they have no data of their own (a weighted mix
of these three plus a mostly unobserved own share).
"""

from __future__ import annotations

import math
from typing import Any, cast

import numpy as np
import pandas as pd
from scipy.stats import norm

from condobuyuq2026.context import RunContext
from condobuyuq2026.input_deck import (
    DERIVED_LATENT_COMPONENTS,
    get_forecast_model_name,
    get_horizon_months,
    get_outer_band,
    get_report_band,
    get_warning_thresholds,
)
from condobuyuq2026.models.fits import get_fitted_forecast_model
from condobuyuq2026.plotting.registry import save_plot
from condobuyuq2026.raw_data import load_monthly_series
from condobuyuq2026.models.ou import project_term_structure

ONE_SD = (float(norm.cdf(-1.0)), float(norm.cdf(1.0)))


def check_horizons(deck: dict[str, Any]) -> list[float]:
    """1 year plus every holding time in scenario.horizon_months, IN YEARS (e.g. 1.5 for 18 months): the horizons
    the model is actually used at."""
    return sorted({1.0, *(m / 12 for m in get_horizon_months(deck))})


def _coverage(z: np.ndarray, band: tuple[float, float]) -> float:
    lo, hi = norm.ppf(band)
    return float(np.mean((z >= lo) & (z <= hi))) if z.size else math.nan


def build_forecast_model_check(name: str, ctx: RunContext) -> dict[str, Any]:
    """Builds the two check plots and the JSON for forecast_models.<name> (see the module docstring). Returns
    {"name", "model_name", "fit_check": {...}, "horizons": {h: {...}}, "plots": {...}, "json_path", "warnings"}."""
    deck = ctx.deck
    model_name = get_forecast_model_name(name, deck)
    fit = get_fitted_forecast_model(name, ctx)
    report, outer = get_report_band(deck), get_outer_band(deck)
    tolerance = get_warning_thresholds(deck)["forecast_band_coverage"]
    index = load_monthly_series(ctx.workspace, model_name)
    log_index = cast(pd.Series, np.log(index))

    # 1. Training points: a_(t+12) against Normal(alpha + beta a_t, resid sd), dated at t+12.
    a = cast(pd.Series, log_index - log_index.shift(12))
    paired = pd.concat([a.rename("start"), a.shift(-12).rename("next")], axis=1).dropna()
    predicted = fit["alpha"] + fit["beta"] * paired["start"]
    resid = paired["next"] - predicted
    resid_sd = float(resid.std())
    z_fit = (resid / resid_sd).to_numpy()
    dates = paired.index + pd.DateOffset(months=12)
    fit_check = {
        "points": int(len(paired)),
        "resid_sd": resid_sd,
        "report_coverage": _coverage(z_fit, report),
        "outer_coverage": _coverage(z_fit, outer),
        "skewness": float(pd.Series(z_fit).skew()),
        "excess_kurtosis": float(pd.Series(z_fit).kurt()),
    }

    # 2. Horizon back-test: from each month t (a_t known), the projection over h years vs the realized change.
    horizons: dict[float, dict[str, Any]] = {}
    series: dict[float, pd.DataFrame] = {}
    years_of_data = (len(log_index) - 12) / 12
    for h in check_horizons(deck):
        months = round(12 * h)
        rows = []
        for t in range(12, len(log_index) - months):
            start_rate = float(a.iloc[t])
            if not math.isfinite(start_rate):
                continue
            # +-1 sd band, so the log-scale spread reads straight off it.
            projection = project_term_structure({**fit, "i0": start_rate}, 1.0, months, ci=ONE_SD)
            median = float(projection["median"].iloc[-1])
            sd = float(math.log(projection["hi"].iloc[-1] / median))
            realized = float(log_index.iloc[t + months] - log_index.iloc[t])
            if not math.isfinite(realized):  # a missing month in the raw data (e.g. BLS "-" placeholders)
                continue
            rows.append({"start": log_index.index[t], "log_median": math.log(median), "log_sd": sd, "realized": realized})
        frame = pd.DataFrame(rows).set_index("start")
        z = ((frame["realized"] - frame["log_median"]) / frame["log_sd"]).to_numpy() if len(frame) else np.array([])
        series[h] = frame
        horizons[h] = {
            "starts": int(len(frame)),
            "independent_periods": round(years_of_data / h, 1),
            "report_coverage": _coverage(z, report),
            "outer_coverage": _coverage(z, outer),
            "spread_ratio": float(np.std(z)) if z.size else math.nan,
            "mean_bias_sd": float(np.mean(z)) if z.size else math.nan,
            "model_log_sd": float(frame["log_sd"].mean()) if len(frame) else math.nan,
            "actual_log_sd": float((frame["realized"] - frame["log_median"]).std()) if len(frame) else math.nan,
        }

    nominal = report[1] - report[0]
    warnings = []
    if abs(fit_check["report_coverage"] - nominal) > tolerance:
        warnings.append(f"forecast_models.{name}: training points inside the fit's {nominal:.0%} band "
                        f"{fit_check['report_coverage']:.0%} (tolerance +/-{tolerance:.0%})")
    for h, numbers in horizons.items():
        if numbers["starts"] and abs(numbers["report_coverage"] - nominal) > tolerance:
            warnings.append(f"forecast_models.{name}: {h:g}-yr outcomes inside the projection's {nominal:.0%} band "
                            f"{numbers['report_coverage']:.0%} (tolerance +/-{tolerance:.0%}; actual/model spread "
                            f"{numbers['spread_ratio']:.2f})")

    title = f"forecast_models.{name} ({model_name})"
    owner = f"model:{model_name}"
    save_plot(ctx, "forecast_fit_check", owner, dates, paired["next"].to_numpy(), predicted.to_numpy(), resid_sd,
              z_fit, report, outer, fit_check, title)
    save_plot(ctx, "forecast_horizon_check", owner, series, horizons, report, outer, title)
    result = {"name": name, "model_name": model_name, "fit_check": fit_check,
              "horizons": {f"{h:g}": v for h, v in horizons.items()}, "report_band": list(report),
              "outer_band": list(outer), "warnings": warnings}
    ctx.require_run().save_model(f"distribution_check/{model_name}", result)
    return {**result, "plots": 2, "model": f"distribution_check/{model_name}"}


def build_all_forecast_model_checks(ctx: RunContext) -> dict[str, dict[str, Any]]:
    """build_forecast_model_check for each founding process."""
    return {name: build_forecast_model_check(name, ctx) for name in DERIVED_LATENT_COMPONENTS}
