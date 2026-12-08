"""The standardized `periods` shape every carrying-cost prior saves ({start_month, end_month, known_value,
projected_value, growth_sigma}): baking projections into periods and looking a month up.
"""

from __future__ import annotations

from typing import Any

from condobuyuq2026.horizon import year_count

import numpy as np
import pandas as pd

from condobuyuq2026.input_deck import MONTH_KEYS
from scipy.stats import norm
from condobuyuq2026.models.ou import project_term_structure


def resolve_period(periods: list[dict[str, Any]], h_months: int) -> dict[str, Any]:
    """Finds the period ({"start_month", "end_month", "known_value", "projected_value",
    "growth_sigma"} -- see models.market_value.build_market_value_change_magnitude for the shape every
    carrying_cost_prior's own saved `periods` list now uses) covering h_months. Public (not
    `_`-prefixed), and generic over ANY prior's periods (not just market_value's, despite the name of
    the concept it originated from -- renamed from resolve_market_value_period 2026-09-29 once every
    carrying_cost_prior started saving this same shape): every `_project_*` read-side function below,
    plus results.py's own per-year distribution plot, resolves periods this exact same way."""
    for period in periods:
        if h_months >= period["start_month"] and (period["end_month"] is None or h_months < period["end_month"]):
            return period
    raise ValueError(
        f"h_months={h_months} isn't covered by any precomputed period -- rebuild via "
        "models.carrying_cost_priors.build_all_carrying_cost_prior_models with a larger horizon_months."
    )


def bake_calendar_month_periods(
    latent_fit: dict[str, float],
    medians_by_month: dict[str, float],
    ci: tuple[float, float],
    horizon_months: int,
    closing_month: int,
    extra_log_variance: float = 0.0,
) -> list[dict[str, Any]]:
    """(Moved here from models.carrying_cost_priors 2026-11-30 so scenarios can bake their own utilities periods.)
    Bakes utilities' own 12-calendar-month costs into MONTHLY periods, one period per absolute
    month 0..horizon_months (each 1 month wide, `known_value` always 0.0) -- the standardized periods
    shape (see bake_annual_periods), at MONTHLY rather than annual granularity since utilities is the
    one entry with real seasonal (month-to-month) structure to preserve.

    CALENDAR ALIGNMENT (fixed 2026-11-22): absolute month h is calendar month
    MONTH_KEYS[(closing_month - 1 + h) % 12] -- month 0 is the CLOSING month (scenario.closing_month,
    TIMESTEP 0 for every month-indexed model), the same anchoring property tax already used (see
    months_to_first_reassessment). Before this fix, month 0 was always treated as January, so e.g. an
    October closing billed January's heating-season cost in October. medians_by_month must hold all
    12 MONTH_KEYS.

    Each absolute month is sampled from ITS calendar month's own independent OU trajectory (seeded at
    that month's year-1 cost) at h = the END of the absolute month's own scenario YEAR (year*12) --
    every month within a given year is evaluated at the SAME year-end horizon. extra_log_variance
    defaults to 0.0: each month's current value is treated as KNOWN (it's calibrated from a single
    real observed average bill), all uncertainty coming from the latent's own growth process.
    """
    z_hi = norm.ppf(ci[1])
    month_projections = {
        month: project_term_structure(
            latent_fit,
            p0=medians_by_month[month],
            horizon_months=12 * year_count(horizon_months),  # a short final year still samples at its year end
            ci=ci,
            extra_log_variance=extra_log_variance,
        )
        for month in MONTH_KEYS
    }
    periods = []
    for absolute_month in range(horizon_months):
        month_name = MONTH_KEYS[(closing_month - 1 + absolute_month) % 12]
        h = (absolute_month // 12 + 1) * 12
        projection = month_projections[month_name]
        median = projection.loc[h, "median"]
        hi = projection.loc[h, "hi"]
        sigma = float(np.log(hi / median) / z_hi) if hi > median else 0.0
        periods.append(
            {
                "start_month": absolute_month,
                "end_month": absolute_month + 1,
                "calendar_month": month_name,
                "known_value": 0.0,
                "projected_value": float(median),
                "growth_sigma": sigma,
            }
        )
    return periods


def bake_annual_periods(projection: pd.DataFrame, ci: tuple[float, float], horizon_months: int) -> list[dict[str, Any]]:
    """Bakes a continuous project_term_structure-shaped projection (median/lo/hi indexed by month,
    p0 at h=0) into ANNUAL periods -- the same {start_month, end_month, known_value, projected_value,
    growth_sigma} shape build_market_value_change_magnitude's own periods use, one period per year,
    each holding the value sampled at that year's own END (h=year*12) -- the exact sample points
    carrying_costs.py's own per-scenario projections have always used for these entries, just
    precomputed HERE instead of redone at every scenario run (standardized 2026-09-29 so every
    carrying_cost_prior follows the same "build once, read many times" convention market_value
    already did -- see carrying_costs.py's own module docstring).

    known_value is always 0.0 here: unlike market_value's pre-reassessment periods, nothing about
    these entries is ever "already known" -- they're projected from h=0 immediately, every dollar is
    `projected_value`. growth_sigma is reconstructed from that year's own real lo/hi
    (log(hi/median)/z_hi), the SAME CI-independent trick build_market_value_change_magnitude's own
    sigma_at_h uses, so it stays usable at any report_quantiles at READ time, not baked to the one
    band `ci` happened to be when this was built.
    """
    z_hi = norm.ppf(ci[1])
    horizon_years = horizon_months // 12
    periods = []
    for year in range(1, horizon_years + 1):
        h = year * 12
        median = projection.loc[h, "median"]
        hi = projection.loc[h, "hi"]
        sigma = float(np.log(hi / median) / z_hi) if hi > median else 0.0
        periods.append(
            {
                "start_month": (year - 1) * 12,
                "end_month": year * 12,
                "known_value": 0.0,
                "projected_value": float(median),
                "growth_sigma": sigma,
            }
        )
    return periods


def bake_monthly_periods(projection: pd.DataFrame, ci: tuple[float, float], horizon_months: int) -> list[dict[str, Any]]:
    """Bakes a continuous project_term_structure-shaped projection into FULL MONTHLY RESOLUTION
    periods -- one period per calendar month 0..horizon_months-1, each holding the value at h=month+1
    (its own period's END, the same convention bake_annual_periods uses at year boundaries,
    generalized to every month) -- the standardized periods shape, at the SAME resolution
    project_term_structure itself already computes internally.

    Replaces bake_annual_periods for insurance_annual/maintenance_annual/special_assessment
    (2026-09-30): bake_annual_periods threw away 11 of every 12 months project_term_structure had
    already computed, keeping only the year-end sample -- which is why a results plot built from
    those annual samples (10 points, connected by straight lines) looked noticeably coarser than
    model plot's own smooth 121-point curve, even though the underlying numbers matched exactly at
    the sampled points. Saving every month instead means model plot and any results plot reading these
    same periods are now LITERALLY drawing the same data at the same resolution -- the "should look
    nearly identical in form" the user rightly expected. known_value is always 0.0 (nothing here is
    ever already known)."""
    z_hi = norm.ppf(ci[1])
    periods = []
    for month in range(horizon_months):
        h = month + 1
        median = projection.loc[h, "median"]
        hi = projection.loc[h, "hi"]
        sigma = float(np.log(hi / median) / z_hi) if hi > median else 0.0
        periods.append(
            {
                "start_month": month,
                "end_month": month + 1,
                "known_value": 0.0,
                "projected_value": float(median),
                "growth_sigma": sigma,
            }
        )
    return periods


def bake_hoa_monthly_periods(
    annual_periods: list[dict[str, Any]], association_dues_fraction: float, horizon_months: int, closing_month: int,
    association_month: int = 1,
) -> list[dict[str, Any]]:
    """Expands hoa_dues_annual's own ANNUAL periods (bake_annual_periods -- one combined
    dues+association draw per year) into GENUINELY MONTHLY periods with the January association-fee
    spike baked in DIRECTLY (2026-09-30, fixing a real gap the user caught: the earlier design saved
    only the annual periods plus a separate `association_dues_fraction`, so saved model alone couldn't
    be used to recreate "the correct model, which includes the January annual association fee" --
    that reconstruction required extra fraction-math no reader could see just from the periods list).
    Now every month's own period already holds its own correct payment (including January's) --
    a plain lookup, exactly like every other entry, no separate fraction needed downstream at all.

    CALENDAR ALIGNMENT (fixed 2026-11-22, same fix utilities got): scenario month h is calendar month
    MONTH_KEYS[(closing_month - 1 + h) % 12] -- month 0 is the closing month -- so the association
    charge lands in the REAL January (month 3 for an October closing). It used to land on h % 12 == 0,
    i.e. the closing month. Each scenario year still contains exactly one January, so every scenario
    year's total is unchanged; only which month carries the charge moved. Each period records its
    `calendar_month`. The charge's month is property.hoa_association_month (`association_month`, 1-12; user
    2026-12-07 -- it was always January before)."""
    recurring_fraction = 1 - association_dues_fraction
    periods = []
    for month in range(horizon_months):
        year_period = next(p for p in annual_periods if p["start_month"] <= month < p["end_month"])
        calendar_month = MONTH_KEYS[(closing_month - 1 + month) % 12]
        share = recurring_fraction / 12 + (association_dues_fraction if calendar_month == MONTH_KEYS[association_month - 1] else 0.0)
        periods.append(
            {
                "start_month": month,
                "end_month": month + 1,
                "calendar_month": calendar_month,
                "known_value": year_period["known_value"] * share,
                "projected_value": year_period["projected_value"] * share,
                "growth_sigma": year_period["growth_sigma"],
            }
        )
    return periods
