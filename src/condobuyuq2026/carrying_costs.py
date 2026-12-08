"""Computes one scenario's per-year carrying costs: property tax (REAL, using the property state's own
mechanic from the selected tax jurisdiction -- for Colorado the two-step assessment-rate x mill-levy
system, local AND school components separately; see jurisdictions/property_tax.py and
src/condobuyuq2026/jurisdictions/data/CO/state.yaml -- with the parcel's own mill levies from the deck), plus HOA dues,
insurance, maintenance, and utilities -- each projected from its own pre-built carrying_cost_prior
model (see models.carrying_cost_priors.build_all_carrying_cost_prior_models, the carrying_cost_priors build
stage in pipeline.stages, the same way derived_latents are). Special assessments get their own separate frequency x
size model (compute_special_assessment) that is NEVER part of any carrying-cost total.

Also owns project_sale_price -- the condo's sale price at the horizon as a lognormal (purchase_price
grown via forecast_models.home_price) -- used by taxes.py (sale tax at the EXPECTED price) and exit.py
(net equity at the sale). NOT the same thing as project_market_value_schedule below (the ASSESSOR's own,
only-periodically-updated determination used for property tax specifically) -- see that function's
own docstring for why they're different.

RUNTIME ONLY: this module is per-scenario load-and-scale logic, never fitting/building. Every
carrying_cost_prior (including market_value) is built and saved UNSCALED by models.carrying_cost_priors --
see that module's own docstring for why prior-BUILDING lives there, not here, and for
INFORMED_CARRYING_COST_PRIORS/carrying_cost_prior_path below, which market_value's own build step
also uses to know where to save (a single source of truth for the read/write path scheme, shared
between the two modules without a circular import -- models.carrying_cost_priors.py imports FROM here, not the
other way around).

Deliberately NOT part of input_deck.py (deck loading/validation only) -- this is the section's own
per-scenario computation, the same "one computation module per deck section" pattern
acquisition.py/financing.py established.
"""

from __future__ import annotations

import math
from itertools import combinations_with_replacement
from typing import Any

import numpy as np
import pandas as pd
from scipy.stats import norm

from condobuyuq2026.context import RunContext
from condobuyuq2026.horizon import holding_years, year_end_month, year_fraction
from condobuyuq2026.input_deck import (
    DAYS_IN_MONTH,
    MONTH_KEYS,
    get_closing_date,
    get_outer_band,
    get_property_tax_inputs,
    get_report_quantiles,
    get_tax_jurisdiction_selection,
)
from condobuyuq2026.models.fits import get_forecast_model_home_price, get_growth_fit
from condobuyuq2026.jurisdictions import load_tax_jurisdiction
from condobuyuq2026.models.rental_priors import expected_occupied_days_by_month, rented_nights_by_month
from condobuyuq2026.models.ou import project_term_structure
from condobuyuq2026.models.prior_store import _load_carrying_cost_prior_fit
from condobuyuq2026.models.periods import bake_calendar_month_periods
from condobuyuq2026.models.prior_store import load_market_value_change_magnitude
from condobuyuq2026.models.periods import resolve_period
from condobuyuq2026.models.carrying_cost_priors import special_assessment_count_probabilities
from condobuyuq2026.models.carrying_cost_priors import special_assessment_folded_tail_probability
from condobuyuq2026.models.utilities import utilities_year1_from_daily_costs


def project_sale_price(scenario: dict[str, Any], ctx: RunContext) -> dict[str, Any]:
    """The property's sale price at the horizon (month horizon_months) as a LOGNORMAL: purchase_price grown
    by forecast_models.home_price's fit (models.ou.project_term_structure with p0 = purchase_price),
    proportionally -- the user chose this (2026-11-25) over reusing the property-tax market_value line
    calibration (fitted from only 2 points). Returns {"mu", "sigma"} (log scale), "median", "mean", "sd",
    and the report bands "lo"/"hi" (report_quantiles) and "lo_outer"/"hi_outer" (run.outer_band), plus
    "report_band"/"outer_band" (the probabilities themselves, for labels). Not the same
    quantity as project_market_value_schedule (the assessor's periodic determination, for property tax)."""
    deck = ctx.deck
    report_quantiles = get_report_quantiles(deck)
    ci = (report_quantiles[0], report_quantiles[-1])
    horizon_months = int(scenario["horizon_months"])
    projection = project_term_structure(
        get_forecast_model_home_price(ctx), p0=scenario["acquisition"]["purchase_price"], horizon_months=horizon_months,
        ci=ci,
    )
    median = float(projection.loc[horizon_months, "median"])
    sigma = float(math.log(projection.loc[horizon_months, "hi"] / median) / norm.ppf(ci[1]))
    mu = math.log(median)
    mean = math.exp(mu + sigma**2 / 2)
    outer = get_outer_band(deck)
    bands = {name: math.exp(mu + norm.ppf(p) * sigma)
             for name, p in (("lo", ci[0]), ("hi", ci[1]), ("lo_outer", outer[0]), ("hi_outer", outer[1]))}
    return {"mu": mu, "sigma": sigma, "median": median, "mean": mean, "sd": mean * math.sqrt(math.expm1(sigma**2)),
            **bands, "report_band": ci, "outer_band": outer}


def project_market_value_schedule(scenario: dict[str, Any], ctx: RunContext) -> pd.DataFrame:
    """Projects the COUNTY ASSESSOR'S OWN market_value determination for each holding year of
    scenario["horizon_months"] (horizon.holding_years; a short final year included) -- NOT the same thing as project_sale_price (this model's
    own continuous appreciation estimate). Anchored to scenario.closing_month/closing_year
    (TIMESTEP 0), not "today," and stair-stepped at REAL reassessment years (see
    input_deck.get_market_value_at_closing), each new step an AVERAGE rather than a single point:

    - From closing until January of (closing_year + first_reassessment_year): the value is exactly
      initial_price -- known, constant, zero variance (no reassessment has happened yet).
    - At that reassessment, and every reassessment_frequency_years after: the new value is the
      AVERAGE of the market's own growth over the first 18 months (1.5 years) of the
      reassessment_frequency_years-long window ENDING at this reassessment -- e.g.
      reassessment_frequency_years=2, reassessing Jan 2025 uses the average of Jan 2023-Jun 2024,
      then holds that value until the Jan 2027 reassessment. Whatever part of that window falls
      BEFORE closing uses REAL historical data; whatever part falls at or after closing uses
      `latent`'s own projected distribution -- so a window that's e.g. 80% already-recorded history
      only gets ~20% of a fully-projected window's uncertainty.

    All of the actual computation (real-data lookups, OU projections, the historical/projected
    blend, and the Denver-to-Keystone dollar calibration -- see models.carrying_cost_priors.
    fit_market_value_calibration) happens ONCE at BUILD time (models.carrying_cost_priors.
    build_market_value_informed_model -> build_market_value_change_magnitude) -- this function just
    loads that saved result, ALREADY IN USD, and does two cheap things per requested year: find
    which precomputed period it falls in, and apply the deck's CURRENT report_quantiles (read live,
    so changing quantiles doesn't require a rebuild). No further scaling happens here -- the saved
    periods need no additional conversion.

    Returns a DataFrame indexed by holding year with columns "median"/"lo"/"hi" -- the
    FULL band per year (project_sale_price only covers the sale): this is exactly what's
    meant to flow through into property tax's own assessed_value/tax, per the user's explicit
    request that these come out as a real distribution, not a point estimate -- plus "mean"
    (known + projected x exp(sigma^2 / 2)), for the taxes' expected-value convention.
    """
    deck = ctx.deck
    change_magnitude = _load_carrying_cost_prior_fit("market_value", ctx)
    report_quantiles = get_report_quantiles(deck)
    z_lo, z_hi = norm.ppf((report_quantiles[0], report_quantiles[-1]))

    years = list(holding_years(scenario["horizon_months"]))
    medians, los, his, means = [], [], [], []
    for year in years:
        period = resolve_period(change_magnitude["periods"], year * 12)
        known, projected, sigma = period["known_value"], period["projected_value"], period["growth_sigma"]
        medians.append(known + projected)
        los.append(known + projected * np.exp(z_lo * sigma))
        his.append(known + projected * np.exp(z_hi * sigma))
        means.append(known + projected * np.exp(sigma**2 / 2))
    return pd.DataFrame({"median": medians, "lo": los, "hi": his, "mean": means}, index=pd.Index(years))


def property_tax_calendar_year(h_months: int, ctx: RunContext) -> int:
    """The calendar (tax) year that scenario month h_months (0 = closing) falls in."""
    closing = get_closing_date(ctx.deck)
    return closing["closing_year"] + (closing["closing_month"] - 1 + h_months) // 12


def property_tax_for_value(
    market_value: Any, tax_year: int, ctx: RunContext
) -> dict[str, np.ndarray]:
    """Assessed value and tax for an assessor market value (scalar or array) in a tax year: the selected
    jurisdiction's property-tax model (see jurisdictions.TaxJurisdiction.property_tax_model) applied with
    the deck's mill levies (input_deck.get_property_tax_inputs). Returns {"assessed_value", "tax"} --
    the combined local+school totals only (the component split is internal)."""
    deck = ctx.deck
    model = load_tax_jurisdiction(get_tax_jurisdiction_selection(deck)).property_tax_model()
    mill_levies = get_property_tax_inputs(deck)["mill_levies"]
    unknown = set(mill_levies) - set(model.components)
    if unknown:
        raise ValueError(
            f"carrying_costs.property_tax.mill_levy has component(s) {sorted(unknown)} the property state's model "
            f"doesn't use (it expects {list(model.components)})"
        )
    return {
        "assessed_value": model.assessed_value(market_value, tax_year),
        "tax": model.tax(market_value, mill_levies, tax_year),
    }


def market_value_periods_to_tax_periods(
    periods: list[dict[str, Any]], ctx: RunContext
) -> list[dict[str, Any]]:
    """Rescales market_value's own saved periods (see models.carrying_cost_priors.
    build_market_value_change_magnitude) into property_tax dollar terms. Each period's known_value/
    projected_value is scaled by its EFFECTIVE tax rate (tax / value at the period's median value, in
    the calendar year the period starts); growth_sigma is a unitless log-space ratio, untouched. Exact
    wherever the model is linear in value (CO: below the $700k point where the local reduction caps),
    a close linearization above it. Exposes the PERIOD STRUCTURE itself, not just
    compute_property_tax_schedule's per-year band, for a caller that groups by underlying period the way
    results.py's own distribution plot does."""
    rescaled = []
    for period in periods:
        median = period["known_value"] + period["projected_value"]
        tax_year = property_tax_calendar_year(period["start_month"], ctx)
        rate = float(property_tax_for_value(median, tax_year, ctx)["tax"]) / median if median > 0 else 0.0
        rescaled.append(
            {**period, "known_value": period["known_value"] * rate, "projected_value": period["projected_value"] * rate}
        )
    return rescaled


def compute_property_tax_schedule(scenario: dict[str, Any], ctx: RunContext) -> pd.DataFrame:
    """REAL: the selected jurisdiction's property-tax model (see property_tax_for_value) applied to
    market_value's own median/lo/hi band each year, in the calendar year that scenario year starts. Every
    model is monotone in value, so the band maps straight through -- see project_market_value_schedule
    for market_value's own band.

    Returns a DataFrame indexed by holding year with columns "assessed_value_median",
    "assessed_value_lo", "assessed_value_hi", "tax_median", "tax_lo", "tax_hi" (each year's tax: a short final
    year pays its months' share, horizon.year_fraction), "tax_mean" (the tax at the
    MEAN market value: the expected tax wherever the model is linear in value, as for CO below the $700k local-
    reduction cap; used by taxes.py's expected-value deductions) -- ONLY the combined
    total (local + school collapsed into one) is ever exposed, per the user's explicit request; the
    component split itself is an internal computation detail.
    """
    market_value_schedule = project_market_value_schedule(scenario, ctx)
    columns: dict[str, list[float]] = {
        f"{what}_{band}": [] for what in ("assessed_value", "tax") for band in ("median", "lo", "hi")
    }
    horizon_months = scenario["horizon_months"]
    for year in market_value_schedule.index:
        tax_year = property_tax_calendar_year((year - 1) * 12, ctx)
        share = year_fraction(year, horizon_months)
        for band in ("median", "lo", "hi"):
            result = property_tax_for_value(market_value_schedule.loc[year, band], tax_year, ctx)
            columns[f"assessed_value_{band}"].append(float(result["assessed_value"]))
            columns[f"tax_{band}"].append(float(result["tax"]) * share)
        columns.setdefault("tax_mean", []).append(
            float(property_tax_for_value(market_value_schedule.loc[year, "mean"], tax_year, ctx)["tax"]) * share
        )
    return pd.DataFrame(columns, index=market_value_schedule.index)


def _period_value(period: dict[str, Any], statistic: str) -> float:
    """A saved period's median (known + projected) or mean (known + projected x exp(sigma^2 / 2)): its lognormal
    part's median is `projected`."""
    if statistic == "mean":
        return period["known_value"] + period["projected_value"] * math.exp(period["growth_sigma"] ** 2 / 2)
    return period["known_value"] + period["projected_value"]


def _project_carrying_cost_prior(
    name: str, horizon_months: int, ctx: RunContext, statistic: str = "median"
) -> pd.Series:
    """Projects insurance_annual/maintenance_annual to a per-holding-year Series -- a pure
    LOOKUP against its saved FULL-MONTHLY-RESOLUTION `periods` (see
    models.periods.bake_monthly_periods), no re-projection at scenario-run time (standardized
    2026-09-29, matching project_market_value_schedule's own "build once, read many times"
    convention). Each of these represents a CONTINUOUSLY-evolving annual-cost estimate (not a real
    monthly bill), so a single lookup at the year's own end is the right annual figure -- unlike
    hoa_dues_annual/utilities, which are genuine monthly bills and need _project_hoa_dues_annual/
    _project_utilities_annual's own SUM instead. Queries year*12 - 1 (the period covering that month
    holds the value AT h=year*12, its own period's end -- see bake_monthly_periods's own docstring). A short
    final year pays its months' share (horizon.year_fraction)."""
    config = _load_carrying_cost_prior_fit(name, ctx)
    years = holding_years(horizon_months)
    values = [_period_value(resolve_period(config["periods"], year * 12 - 1), statistic)
              * year_fraction(year, horizon_months) for year in years]
    return pd.Series(values, index=pd.Index(years), name=name)


def _project_hoa_dues_annual(horizon_months: int, ctx: RunContext, statistic: str = "median") -> pd.Series:
    """Annual HOA total = sum of the 12 MONTHLY periods falling in that year (see
    models.periods.bake_hoa_monthly_periods -- each month's own payment, including the billing month's
    association-fee spike, already correctly split) -- hoa_dues_annual is a genuine monthly bill, so
    (like utilities) its annual total needs a SUM, not the single year-end lookup
    _project_carrying_cost_prior uses for insurance_annual/maintenance_annual's own continuously-
    evolving estimates. A short final year sums only the months before the sale."""
    config = _load_carrying_cost_prior_fit("hoa_dues_annual", ctx)
    years = holding_years(horizon_months)
    totals = [_sum_months(config["periods"], year, horizon_months, statistic) for year in years]
    return pd.Series(totals, index=pd.Index(years), name="hoa_dues")


def _sum_months(periods: list[dict[str, Any]], year: int, horizon_months: int, statistic: str) -> float:
    """The MONTHLY periods' values summed over holding year `year`'s months before the sale."""
    return sum(_period_value(period, statistic) for period in periods
               if (year - 1) * 12 <= period["start_month"] < year_end_month(year, horizon_months))


def _special_assessment_size_multiplier(size_growth_multiplier: list[float], timing: str, horizon_months: int) -> float:
    """How much ONE assessment's today's-dollar size grows by the time it's paid, given `timing`:
    - "worst_case_year1": paid right at closing (month 0), so no growth: 1.0.
    - "uniform": any month 0..horizon_months-1 equally likely, so the AVERAGE of the saved monthly
      growth multiplier over those months. APPROXIMATION (flagged here so it doesn't read as exact):
      this replaces each assessment's random payment month with the average multiplier, so the cost
      distribution stays a short list of exact points instead of becoming a continuous spread. The
      growth over a 1-10 year horizon is small next to the size_scenarios' own spread, so the effect
      on the distribution's shape is minor.
    `size_growth_multiplier` is the latent's median growth path from today, one value per month
    (see models.carrying_cost_priors.build_special_assessment_prior_model)."""
    if timing == "worst_case_year1":
        return 1.0
    if horizon_months > len(size_growth_multiplier):
        raise ValueError(
            f"horizon_months={horizon_months} exceeds the saved special_assessment growth path -- rebuild via "
            "models.carrying_cost_priors.build_all_carrying_cost_prior_models with a larger horizon_months."
        )
    return float(np.mean(size_growth_multiplier[:horizon_months]))


def compute_special_assessment(scenario: dict[str, Any], ctx: RunContext) -> dict[str, Any]:
    """One scenario's special-assessment model: how many assessments (N ~ Poisson(annual_rate x
    holding time in years, fractional for e.g. 18 months), see special_assessment_count_probabilities) and the resulting EXACT discrete
    distribution of their total cost, in nominal dollars at payment time (sizes grown per `timing`,
    see _special_assessment_size_multiplier). Reads the saved build (saved model), not the deck, same as
    every other carrying cost here.

    DELIBERATELY KEPT OUT OF EVERY CARRYING-COST TOTAL: compute_carrying_costs stores this under its
    own "special_assessment" key, never in annual_schedule, so total_carrying_costs,
    compute_total_carrying_costs_schedule and taxes.py's expenses never see it. A rare, large bill
    averaged into a smooth yearly cost would hide exactly the risk it represents. It's applied as a
    tail-risk overlay on ΔW instead (delta_w.py, "SPECIAL-ASSESSMENT OVERLAY").

    NOT compounded to the horizon here -- the overlay does that (at expected market growth, for the
    opportunity cost of the cash), since that's a ΔW-level question, not a carrying-cost one.

    EXACT, no Monte Carlo: given k assessments, each independently one of the size_scenarios, every
    possible combination is listed (itertools.combinations_with_replacement -- order doesn't change
    the total) with its multinomial probability, times P(N = k). With k_max ~3 and a few sizes that's
    a few dozen rows at most.

    Returns {"enabled" (False when annual_rate == 0 -- the deck's off switch), "annual_rate", "k_max",
    "timing", "latent", "expected_count" (annual_rate x holding years), "count_probabilities"
    (Series, k -> P), "folded_tail_probability" (P(N > k_max), see the fold-in note above),
    "size_multiplier", "sizes_nominal_usd" ({label: grown size}), "outcomes" (DataFrame: k,
    combination, total_cost_usd, probability -- one row per distinct combination),
    "cost_distribution" (DataFrame: total_cost_usd, probability -- outcomes merged by total),
    "expected_total_cost_usd"}."""
    fit = _load_carrying_cost_prior_fit("special_assessment", ctx)
    horizon_months = int(scenario["horizon_months"])
    horizon_years = horizon_months / 12
    annual_rate, k_max, scenarios = fit["annual_rate"], fit["k_max"], fit["size_scenarios"]

    count_probabilities = special_assessment_count_probabilities(annual_rate, horizon_years, k_max)
    size_multiplier = _special_assessment_size_multiplier(fit["size_growth_multiplier"], fit["timing"], horizon_months)
    sizes = [s["amount_today_usd"] * size_multiplier for s in scenarios]

    rows = []
    # The index is exactly 0..k_max (special_assessment_count_probabilities builds it that way), so the
    # position IS k -- enumerate avoids Series.items()' untyped Hashable labels.
    for k, p_k in enumerate(count_probabilities.to_numpy()):
        for combo in combinations_with_replacement(range(len(scenarios)), k):
            counts = [combo.count(i) for i in range(len(scenarios))]
            ways = math.factorial(k) // math.prod(math.factorial(c) for c in counts)
            p_combo = ways * math.prod(s["probability"] ** c for s, c in zip(scenarios, counts, strict=True))
            rows.append(
                {
                    "k": k,
                    "combination": "+".join(scenarios[i]["label"] for i in combo) or "none",
                    "total_cost_usd": sum(sizes[i] for i in combo),
                    "probability": float(p_k) * p_combo,
                }
            )
    outcomes = pd.DataFrame(rows)
    outcomes = outcomes[outcomes["probability"] > 0].reset_index(drop=True)
    cost_distribution = (
        outcomes.groupby(outcomes["total_cost_usd"].round(2))["probability"]
        .sum()
        .reset_index()
        .sort_values("total_cost_usd", ignore_index=True)
    )

    return {
        "enabled": annual_rate > 0,
        "annual_rate": annual_rate,
        "k_max": k_max,
        "timing": fit["timing"],
        "latent": fit["latent"],
        "expected_count": annual_rate * horizon_years,
        "count_probabilities": count_probabilities,
        "folded_tail_probability": special_assessment_folded_tail_probability(annual_rate, horizon_years, k_max),
        "size_multiplier": size_multiplier,
        "sizes_nominal_usd": {s["label"]: size for s, size in zip(scenarios, sizes, strict=True)},
        "outcomes": outcomes,
        "cost_distribution": cost_distribution,
        "expected_total_cost_usd": float((outcomes["total_cost_usd"] * outcomes["probability"]).sum()),
    }


# ---------------------------------------------------------------------------------------------------
# Utilities: daily costs -> each scenario's own periods (user, 2026-11-30)
# ---------------------------------------------------------------------------------------------------
#
# The utilities MODEL (models.utilities.build_utilities_prior_model) learns from HISTORY (the bills and the
# occupancy they were run up under) and saves DAILY COSTS: per calendar month, the cost of one vacant and
# one occupied day. Each scenario then PREDICTS: its own expected occupied days (rented nights + its
# personal_use plan's days) x those costs, grown by the utilities latent. Exactly the same math as
# apply_utilities, rearranged (cost_m = flat + add-ons + u x occ_m + k x (occ_m x hddO_m + vac_m x hddV_m)).


def utilities_forecast_readout(scenario: dict[str, Any], ctx: RunContext) -> pd.DataFrame:
    """FORECAST side of utilities for one scenario (its personal_use_plan): per calendar month, expected
    rented nights, your personal days, occupied (sum, capped at the month) and vacant days, the saved daily
    costs, and the year-1 cost before growth. Indexed by MONTH_KEYS."""
    plan = scenario["personal_use_plan"]
    daily = _load_carrying_cost_prior_fit("utilities", ctx)["daily_costs_by_calendar_month"]["by_month"]
    occupied = expected_occupied_days_by_month(ctx, plan)
    rented = rented_nights_by_month(ctx, "mean", plan=plan)
    rows = {}
    for month in MONTH_KEYS:
        days = min(float(occupied[month]), float(DAYS_IN_MONTH[month]))
        rows[month] = {
            "rented_nights": rented[month],
            "personal_days": occupied[month] - rented[month],
            "occupied_days": days,
            "vacant_days": DAYS_IN_MONTH[month] - days,
            "vacant_day_cost": daily[month]["vacant"],
            "occupied_day_cost": daily[month]["occupied"],
        }
    table = pd.DataFrame.from_dict(rows, orient="index")
    costs = utilities_year1_from_daily_costs(daily, table["occupied_days"].to_dict())
    table["year_1_cost"] = pd.Series(costs)
    return table


def utilities_scenario_periods(scenario: dict[str, Any], ctx: RunContext) -> list[dict[str, Any]]:
    """This scenario's MONTHLY utilities periods (the standardized periods shape, see
    bake_calendar_month_periods): utilities_forecast_readout's year-1 costs, grown by the utilities latent,
    over the scenario's horizon. What every per-scenario reader uses (_project_utilities_annual,
    compute_total_carrying_costs_schedule, results' utilities plot, delta_w)."""
    deck = ctx.deck
    fit = _load_carrying_cost_prior_fit("utilities", ctx)
    costs = utilities_forecast_readout(scenario, ctx)["year_1_cost"].to_dict()
    report_quantiles = get_report_quantiles(deck)
    ci = (report_quantiles[0], report_quantiles[-1])
    return bake_calendar_month_periods(
        get_growth_fit(fit["latent"], ctx), costs, ci, int(scenario["horizon_months"]),
        get_closing_date(deck)["closing_month"],
    )


def _project_utilities_annual(
    scenario: dict[str, Any], ctx: RunContext, statistic: str = "median"
) -> pd.Series:
    """Annual utilities cost = sum of the 12 MONTHLY periods falling in that year, from this scenario's own
    periods (utilities_scenario_periods: the saved daily costs x its personal_use plan's days, grown). A short
    final year sums only the months before the sale."""
    horizon_months = int(scenario["horizon_months"])
    periods = utilities_scenario_periods(scenario, ctx)
    years = holding_years(horizon_months)
    totals = [_sum_months(periods, year, horizon_months, statistic) for year in years]
    return pd.Series(totals, index=pd.Index(years), name="utilities")


def compute_carrying_costs_schedule(
    scenario: dict[str, Any], ctx: RunContext, property_tax_schedule: pd.DataFrame | None = None
) -> pd.DataFrame:
    """Computes one scenario's full per-year carrying-cost schedule. property_tax_schedule (see
    compute_property_tax_schedule) is computed fresh if not passed in -- accept it as a parameter so
    compute_carrying_costs can reuse the one call it already made instead of computing it twice.

    Returns a DataFrame indexed by holding year (a short final year covers only its months) with columns:
    property_tax (the MEDIAN
    tax figure only -- see compute_carrying_costs' "property_tax_schedule" for the full band),
    hoa_dues, insurance, maintenance, utilities, total (the sum of the other five, using
    property_tax's median) -- all MEDIANS -- and the same six as EXPECTED values with a "_mean" suffix
    (property_tax_mean, ..., total_mean; taxes.py uses these). No special-assessment column: it's excluded from every total (see
    compute_special_assessment) -- taxes.py sums this frame's columns, so adding one here would
    silently pull it back in."""
    horizon_months = int(scenario["horizon_months"])
    property_tax_schedule = (
        property_tax_schedule if property_tax_schedule is not None else compute_property_tax_schedule(scenario, ctx)
    )

    schedule = pd.DataFrame(
        {
            "property_tax": property_tax_schedule["tax_median"],
            "hoa_dues": _project_hoa_dues_annual(horizon_months, ctx),
            "insurance": _project_carrying_cost_prior("insurance_annual", horizon_months, ctx),
            "maintenance": _project_carrying_cost_prior("maintenance_annual", horizon_months, ctx),
            "utilities": _project_utilities_annual(scenario, ctx),
        }
    )
    schedule["total"] = schedule.sum(axis=1)
    # EXPECTED (mean) values too (2026-11-28): taxes.py deducts these, matching its expected-value convention
    # (gross rent is the mean too). The plain columns above stay the medians the reports and plots show.
    schedule["property_tax_mean"] = property_tax_schedule["tax_mean"]
    schedule["hoa_dues_mean"] = _project_hoa_dues_annual(horizon_months, ctx, "mean")
    schedule["insurance_mean"] = _project_carrying_cost_prior("insurance_annual", horizon_months, ctx, "mean")
    schedule["maintenance_mean"] = _project_carrying_cost_prior("maintenance_annual", horizon_months, ctx, "mean")
    schedule["utilities_mean"] = _project_utilities_annual(scenario, ctx, "mean")
    schedule["total_mean"] = schedule[[f"{c}_mean" for c in ("property_tax", "hoa_dues", "insurance", "maintenance",
                                                             "utilities")]].sum(axis=1)
    return schedule


def compute_carrying_costs(scenario: dict[str, Any], ctx: RunContext) -> dict[str, Any]:
    """Top-level entry point for a buy scenario. Returns {"annual_schedule" (DataFrame, see
    compute_carrying_costs_schedule), "property_tax_schedule" (DataFrame, see
    compute_property_tax_schedule -- the FULL assessed_value/tax median/lo/hi band, not just the
    median folded into annual_schedule's own "property_tax" column), "total_carrying_costs"
    (annual_schedule's "total" column summed over the horizon), "special_assessment" (see
    compute_special_assessment -- kept as its own separate result, NOT part of annual_schedule or
    total_carrying_costs), "utilities_forecast" (utilities_forecast_readout: this scenario's year-1 occupied
    vs vacant days and daily costs)}."""
    property_tax_schedule = compute_property_tax_schedule(scenario, ctx)
    annual_schedule = compute_carrying_costs_schedule(scenario, ctx, property_tax_schedule)
    return {
        "annual_schedule": annual_schedule,
        "property_tax_schedule": property_tax_schedule,
        "total_carrying_costs": annual_schedule["total"].sum(),
        "special_assessment": compute_special_assessment(scenario, ctx),
        "utilities_forecast": utilities_forecast_readout(scenario, ctx),
    }


def compute_total_carrying_costs_schedule(
    scenario: dict[str, Any], ctx: RunContext, outer_ci: tuple[float, float] | None = None
) -> pd.DataFrame:
    """Combines property_tax + hoa_dues + insurance + maintenance + utilities into ONE MONTHLY total
    cost distribution (1..horizon_months). DELIBERATELY EXCLUDES special_assessment -- its own rare,
    spiky risk is modeled separately (compute_special_assessment) and applied later as a tail-risk
    overlay on ΔW: folding a small-probability, large-size event into this sum would misleadingly
    smear a spiky tail risk into an
    ordinary-looking smooth confidence band, which is exactly what the user asked NOT to do. If this
    exclusion is ever revisited, it must be a deliberate decision, not something silently reintroduced
    here.

    property_tax/insurance/maintenance are saved as ANNUAL-cadence quantities (one saved period
    represents the FULL YEAR's cost, evaluated continuously) -- divided by 12 here to get each one's
    own MONTHLY contribution. hoa_dues/utilities are already genuine MONTHLY bills, used as-is (scale
    1.0). Getting this scale factor right per variable is exactly the "some are yearly, some are
    monthly" bookkeeping the user asked to take care with.

    Each contributing period is `known_value + projected_value*exp(Z*growth_sigma)` -- i.e. a
    deterministic `known_value` plus a lognormal-ish `projected_value` component. Summing several such
    (assumed INDEPENDENT -- each driven by a DIFFERENT fitted latent process: construction_cost,
    insurance's own, maintenance's own, utilities' own, home_price for property_tax) components has no
    closed form in general, so this uses the same MOMENT-MATCHING approximation this codebase already
    relies on elsewhere (e.g. combining derived_latents components): sum each component's own real
    MEAN and VARIANCE in closed form, then approximate the total as a single lognormal with that same
    mean/variance (solving for the equivalent median/sigma) -- closed-form throughout, no Monte Carlo.

    Returns a DataFrame indexed by month (1..horizon_months) with columns "median", "lo", "hi" (the
    deck's report quantiles) and "lo_outer", "hi_outer" (outer_ci, default run.outer_band -- the wide reference
    band the results plots show alongside the main one).
    """
    deck = ctx.deck
    horizon_months = int(scenario["horizon_months"])
    report_quantiles = get_report_quantiles(deck)
    z_lo, z_hi = norm.ppf((report_quantiles[0], report_quantiles[-1]))
    outer_ci = outer_ci if outer_ci is not None else get_outer_band(deck)
    z_lo_outer, z_hi_outer = norm.ppf(outer_ci)

    tax_periods = market_value_periods_to_tax_periods(load_market_value_change_magnitude(ctx)["periods"], ctx)
    contributions = [
        (tax_periods, 1 / 12),
        (_load_carrying_cost_prior_fit("hoa_dues_annual", ctx)["periods"], 1.0),
        (_load_carrying_cost_prior_fit("insurance_annual", ctx)["periods"], 1 / 12),
        (_load_carrying_cost_prior_fit("maintenance_annual", ctx)["periods"], 1 / 12),
        (utilities_scenario_periods(scenario, ctx), 1.0),
    ]

    medians, los, his, los_outer, his_outer = [], [], [], [], []
    for month in range(horizon_months):
        combined_mean = 0.0
        combined_var = 0.0
        for periods, scale in contributions:
            period = resolve_period(periods, month)
            known = period["known_value"] * scale
            projected = period["projected_value"] * scale
            sigma = period["growth_sigma"]
            combined_mean += known + projected * np.exp(sigma**2 / 2)
            combined_var += (projected**2) * np.exp(sigma**2) * (np.exp(sigma**2) - 1)

        if combined_var < 1e-12 or combined_mean <= 0:
            medians.append(combined_mean)
            los.append(combined_mean)
            his.append(combined_mean)
            los_outer.append(combined_mean)
            his_outer.append(combined_mean)
            continue
        cv_sq = combined_var / combined_mean**2
        sigma_eff = float(np.sqrt(np.log(1 + cv_sq)))
        median_eff = combined_mean * np.exp(-(sigma_eff**2) / 2)
        medians.append(median_eff)
        los.append(median_eff * np.exp(z_lo * sigma_eff))
        his.append(median_eff * np.exp(z_hi * sigma_eff))
        los_outer.append(median_eff * np.exp(z_lo_outer * sigma_eff))
        his_outer.append(median_eff * np.exp(z_hi_outer * sigma_eff))

    return pd.DataFrame(
        {"median": medians, "lo": los, "hi": his, "lo_outer": los_outer, "hi_outer": his_outer},
        index=pd.Index(range(1, horizon_months + 1), name="month"),
    )
