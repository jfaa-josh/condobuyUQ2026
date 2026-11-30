"""Distribution checks for the three FOUNDING forecast models (general, home_price, market): does each fitted
model's assumed distribution describe the data it was fitted from? (User request, 2026-11-28.) Rebuilt
offline on every run (run/main.py) from the saved fit and data/raw -- no live API calls. Diagnostics only:
nothing downstream reads them except the run's warnings.

Two plots per model, saved next to its other plots (models/<model_name>/plots/), plus the numbers
(models/<model_name>/distribution_check.json):

1. fit_check.png -- EVERY TRAINING POINT over the distribution the fit assumes for it. The fit
   (utils.ou_fitting.fit_annual_ou) regresses each 12-month log growth a_(t+12) on the one a year earlier,
   a_(t+12) = alpha + beta x a_t + Gaussian residual (sd = the residual sd). So each point's assumed
   distribution is Normal(alpha + beta x a_t, resid_sd): drawn as a shaded band under the dots. Below: the
   standardized residuals as a histogram against the standard normal, and a QQ plot (straight line = Gaussian).

2. horizon_check.png -- THE PROJECTION against history, one time panel per horizon in use (1 year plus every
   scenario.horizon_years). From every historical month t with h years of data after it, the model's own
   projection (ou_fitting.project_term_structure, started from the growth rate observed at t, a_t) gives a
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

import json
import math
from typing import Any, cast

import numpy as np
import pandas as pd
from scipy.stats import norm

from condobuyuq2026.input_deck import (
    DERIVED_LATENT_COMPONENTS,
    _sweep,
    get_fitted_forecast_model,
    get_forecast_model_name,
    get_outer_band,
    get_report_band,
    get_warning_thresholds,
)
from condobuyuq2026.input_deck import load_deck as _load_deck
from condobuyuq2026.paths import model_dir
from condobuyuq2026.plotting.forecast_plots import plot_fit_check, plot_horizon_check
from condobuyuq2026.raw_data import load_monthly_series
from condobuyuq2026.utils.ou_fitting import project_term_structure

ONE_SD = (float(norm.cdf(-1.0)), float(norm.cdf(1.0)))


def check_horizons(deck: dict[str, Any]) -> list[int]:
    """1 year plus every scenario.horizon_years in the sweep (the horizons the model is actually used at)."""
    return sorted({1, *(int(h) for h in _sweep(deck["scenario"]["horizon_years"]))})


def _coverage(z: np.ndarray, band: tuple[float, float]) -> float:
    lo, hi = norm.ppf(band)
    return float(np.mean((z >= lo) & (z <= hi))) if z.size else math.nan


def build_forecast_model_check(name: str, deck: dict[str, Any] | None = None) -> dict[str, Any]:
    """Builds the two check plots and the JSON for forecast_models.<name> (see the module docstring). Returns
    {"name", "model_name", "fit_check": {...}, "horizons": {h: {...}}, "plots": {...}, "json_path", "warnings"}."""
    deck = deck if deck is not None else _load_deck()
    model_name = get_forecast_model_name(name, deck)
    fit = get_fitted_forecast_model(name, deck)
    report, outer = get_report_band(deck), get_outer_band(deck)
    tolerance = get_warning_thresholds(deck)["forecast_band_coverage"]
    index = load_monthly_series(model_name)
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
    horizons: dict[int, dict[str, Any]] = {}
    series: dict[int, pd.DataFrame] = {}
    years_of_data = (len(log_index) - 12) / 12
    for h in check_horizons(deck):
        months = 12 * h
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
            warnings.append(f"forecast_models.{name}: {h}-yr outcomes inside the projection's {nominal:.0%} band "
                            f"{numbers['report_coverage']:.0%} (tolerance +/-{tolerance:.0%}; actual/model spread "
                            f"{numbers['spread_ratio']:.2f})")

    plots_dir = model_dir(model_name) / "plots"
    title = f"forecast_models.{name} ({model_name})"
    plots = {
        "fit_check": plot_fit_check(dates, paired["next"].to_numpy(), predicted.to_numpy(), resid_sd, z_fit, report,
                                    outer, fit_check, title, plots_dir / "fit_check.png"),
        "horizon_check": plot_horizon_check(series, horizons, report, outer, title, plots_dir / "horizon_check.png"),
    }
    result = {"name": name, "model_name": model_name, "fit_check": fit_check,
              "horizons": {str(h): v for h, v in horizons.items()}, "report_band": list(report),
              "outer_band": list(outer), "warnings": warnings}
    json_path = model_dir(model_name) / "distribution_check.json"
    json_path.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    return {**result, "plots": plots, "json_path": json_path}


def build_all_forecast_model_checks(deck: dict[str, Any] | None = None) -> dict[str, dict[str, Any]]:
    """build_forecast_model_check for each founding process."""
    deck = deck if deck is not None else _load_deck()
    return {name: build_forecast_model_check(name, deck) for name in DERIVED_LATENT_COMPONENTS}
