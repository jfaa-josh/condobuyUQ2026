"""The utilities model: heating types, the three-category calibration against bills (HISTORY), and the per-day
costs scenarios multiply by their own predicted occupied/vacant days (FORECAST).
"""

from __future__ import annotations

import io

from typing import Any

import pandas as pd

from condobuyuq2026.context import RunContext
from condobuyuq2026.input_deck import DAYS_IN_MONTH
from condobuyuq2026.input_deck import MONTH_KEYS
from condobuyuq2026.input_deck import UTILITIES_CALIBRATION_OCCUPANCY_FROM_DECK
from condobuyuq2026.input_deck import UTILITIES_CALIBRATION_OCCUPANCY_FROM_HISTORY
from condobuyuq2026.models.periods import bake_calendar_month_periods
from scipy.optimize import brentq
from condobuyuq2026.models.prior_store import carrying_cost_prior_path
from condobuyuq2026.models.rental_priors import cpi_restatement_factors
from condobuyuq2026.models.rental_priors import expected_occupied_days_by_month
from condobuyuq2026.input_deck import get_closing_date
from condobuyuq2026.models.fits import get_growth_fit
from condobuyuq2026.input_deck import get_outer_band
from condobuyuq2026.input_deck import get_personal_use_plans
from condobuyuq2026.input_deck import get_rental_operations_sources
from condobuyuq2026.input_deck import get_report_quantiles
from condobuyuq2026.input_deck import get_utilities_prior_config
from condobuyuq2026.models.rental_priors import load_history_occupied_days
import math
from scipy.stats import norm
from condobuyuq2026.plotting.registry import save_plot
import statistics


# Heating systems for carrying_costs.utilities.heating_type (2026-11-22). Hardcoded reference data, not
# deck fields: these are equipment physics, not property-specific inputs. `carrier` is the utility
# component whose bill holds the heating cost; `cop` (coefficient of performance: heat delivered per unit
# of electricity) scales an electric-resistance-equivalent heating_share down for heat pumps.
#   1: electric resistance converts electricity to heat 1:1 by definition (COP 1.0).
#   2: cold-climate heat pumps: NEEP's ccASHP specification requires COP >= 1.75 at 5°F; 2.0 is a
#      conservative SEASONAL average for a high-altitude Colorado winter (much of it far colder than the
#      mild-climate ratings, ~3+).
#   3: a standard heat pump leaning on resistance backup in deep cold averages well below its rating:
#      1.5 sits between pure resistance (1.0) and the cold-climate unit above.
#   4: gas furnace/boiler: the gas bill carries the heat (heating_share applies to it directly), plus
#      the blower fan's electricity -- NYSERDA measured ~5-9 kWh of blower electricity per MMBtu of
#      furnace heat; modeled simply as GAS_FURNACE_BLOWER_ELECTRIC_SHARE of the ELECTRIC bill (user
#      decision 2026-11-22: avoids needing gas/electric prices to convert).
#   0: heat supplied by the HOA/common system -- nothing on this unit's own bill.
HEATING_TYPES: dict[int, dict[str, Any]] = {
    0: {"name": "HOA/common heat", "carrier": None, "cop": None},
    1: {"name": "electric resistance (baseboard/wall/radiant)", "carrier": "electric", "cop": 1.0},
    2: {"name": "cold-climate heat pump", "carrier": "electric", "cop": 2.0},
    3: {"name": "standard heat pump with resistance backup", "carrier": "electric", "cop": 1.5},
    4: {"name": "gas furnace/boiler", "carrier": "gas", "cop": None},
}


GAS_FURNACE_BLOWER_ELECTRIC_SHARE = 0.05


def resolve_heating_type(heating_type: int, heating_share: float, components: dict[str, dict[str, float]]) -> dict[str, Any]:
    """Resolves carrying_costs.utilities' heating_type code + heating_share into how much of each
    component's bill is space heating. Raises ValueError for an unknown code, or a heating carrier
    whose weight is 0 (e.g. code 4 with gas weight 0 -- the heat would have nowhere to come from).

    For electric codes (1-3), heating_share S is stated as if heated by electric RESISTANCE, so a heat
    pump with coefficient of performance COP uses S/COP for the same heat while the non-heating
    1 - S is unchanged. Re-expressed as a share of the (smaller) actual electric bill:
        effective share s = (S/COP) / (S/COP + 1 - S)
    For gas (code 4): s = S of the gas bill, plus GAS_FURNACE_BLOWER_ELECTRIC_SHARE of the electric bill.

    Returns {"heating_type", "name", "carrier", "cop", "heating_share" (as entered),
    "heating_fraction_by_component" ({component: share of THAT component's bill that is heating})}."""
    if heating_type not in HEATING_TYPES:
        raise ValueError(
            f"carrying_costs.utilities.heating_type must be one of {sorted(HEATING_TYPES)}, got {heating_type!r}"
        )
    spec = HEATING_TYPES[heating_type]
    carrier, cop = spec["carrier"], spec["cop"]
    fractions = {name: 0.0 for name in components}
    if carrier is not None:
        if components[carrier]["weight"] == 0:
            raise ValueError(
                f"carrying_costs.utilities.heating_type {heating_type} ({spec['name']}) heats with {carrier}, "
                f"but components.{carrier}.weight is 0 -- give {carrier} a weight or pick another heating_type"
            )
        if cop is None:  # gas furnace/boiler
            fractions[carrier] = heating_share
            fractions["electric"] = GAS_FURNACE_BLOWER_ELECTRIC_SHARE
        else:
            per_cop = heating_share / cop
            fractions[carrier] = per_cop / (per_cop + 1 - heating_share)
    return {
        "heating_type": heating_type,
        "name": spec["name"],
        "carrier": carrier,
        "cop": cop,
        "heating_share": heating_share,
        "heating_fraction_by_component": fractions,
    }


def utilities_daily_costs(calibration: dict[str, Any], add_ons_monthly: float) -> dict[str, dict[str, float]]:
    """{month: {"vacant", "occupied"}}: closing-date $ for one vacant / one occupied day, before growth.
    The month's flat cost and add-ons are spread evenly over its days (so vacant x vacant days + occupied x
    occupied days always adds back to the full month); heating uses the calibrated vacant/occupied HDD per
    day; an occupied day also adds the per-occupied-day cost."""
    k = calibration["cost_per_heating_degree_day"]
    u = calibration["cost_per_occupied_day"]
    out = {}
    for month in MONTH_KEYS:
        fixed_per_day = (calibration["flat_monthly"] + add_ons_monthly) / DAYS_IN_MONTH[month]
        hdd = calibration["hdd_per_day"][month]
        out[month] = {
            "vacant": fixed_per_day + k * hdd["vacant"],
            "occupied": fixed_per_day + u + k * hdd["occupied"],
        }
    return out


def utilities_year1_from_daily_costs(
    daily_costs: dict[str, dict[str, float]], occupied_days: dict[str, float]
) -> dict[str, float]:
    """{month: year-1 cost} = occupied days x occupied-day cost + vacant days x vacant-day cost."""
    return {
        month: occupied_days[month] * daily_costs[month]["occupied"]
        + (DAYS_IN_MONTH[month] - occupied_days[month]) * daily_costs[month]["vacant"]
        for month in MONTH_KEYS
    }


def load_temperature_seasonal_data(filename: str, ctx: RunContext) -> dict[str, float]:
    """Loads the input file <workspace>/inputs/files/<filename> (columns "month","avg_temp_f" -- see
    carrying_costs.utilities.seasonal_data_source's deck comment) into {month: avg_temp_f}. Raises ValueError
    unless the rows are exactly MONTH_KEYS, in order -- every month-keyed dict here relies on that order."""
    content = ctx.read_input_file(filename)
    assert content is not None
    df = pd.read_csv(io.BytesIO(content))
    missing = [c for c in ("month", "avg_temp_f") if c not in df.columns]
    if missing:
        raise ValueError(f"input file {filename}: missing column(s) {', '.join(missing)} (expected month, avg_temp_f)")
    temperatures = dict(zip(df["month"], df["avg_temp_f"].astype(float), strict=True))
    if tuple(temperatures) != MONTH_KEYS:
        raise ValueError(f"input file {filename}: months must be exactly {MONTH_KEYS} in order, got {tuple(temperatures)}")
    return temperatures


def cap_occupied_days(occupied_days: dict[str, float]) -> tuple[dict[str, float], list[str]]:
    """Caps each month's occupied days at the days in that month, so vacant days (days - occupied) can
    never go negative. Expected rented nights are already capped at the nights left available
    (models.rental_priors.rented_nights_by_month), so for this deck's own occupancy it's a safety net; a
    user-entered calibration map can still exceed a month. Returns (capped days, one warning string per
    capped month), so the caller can print the warnings via reporting.py rather than silently
    clipping."""
    capped, warnings = {}, []
    for month in MONTH_KEYS:
        limit = DAYS_IN_MONTH[month]
        days = float(occupied_days[month])
        if days > limit:
            warnings.append(f"{month}: {days:.1f} occupied days exceeds the month's {limit} days -- capped at {limit}")
            days = float(limit)
        capped[month] = days
    return capped, warnings


def expected_heating_degrees_per_day(balance_f: float, mean_f: float, std_f: float) -> float:
    """Expected heating degrees per day, E[max(0, balance - T)], for daily average temperatures
    T ~ Normal(mean_f, std_f) within a month: (balance - mean) x Phi(z) + std x phi(z), with
    z = (balance - mean) / std. Unlike max(0, balance - mean) on the month's AVERAGE, this stays
    positive for a month averaging at or just above the balance point, because some of its days are
    still colder (at mean = balance it is 0.399 x std, with heat needed on about half the days), and
    it falls smoothly toward 0 as the month warms."""
    z = (balance_f - mean_f) / std_f
    return float((balance_f - mean_f) * norm.cdf(z) + std_f * norm.pdf(z))


def heating_degree_days_per_day(
    temperatures: dict[str, float], occupied_balance_f: float, vacant_balance_f: float, std_f: float
) -> dict[str, dict[str, float]]:
    """Expected heating degree-days PER DAY for each calendar month (expected_heating_degrees_per_day),
    for occupied and vacant days at their own BALANCE POINTS (setpoint minus the calibrated gains
    offset, see calibrate_gains_offset).

    APPROXIMATION (flagged so it doesn't read as exact): daily average temperatures are assumed
    normally distributed around the month's average with one deck-supplied spread
    (daily_temperature_std_f, an estimate). NOAA monthly heating degree-day normals at several base
    temperatures would replace this assumption (a possible refinement)."""
    return {
        month: {
            "occupied": expected_heating_degrees_per_day(occupied_balance_f, temperature, std_f),
            "vacant": expected_heating_degrees_per_day(vacant_balance_f, temperature, std_f),
        }
        for month, temperature in temperatures.items()
    }


def heating_weights(occupied_days: dict[str, float], hdd_per_day: dict[str, dict[str, float]]) -> dict[str, float]:
    """Each month's heating weight w = occupied_days x occupied HDD/day + vacant_days x vacant HDD/day
    -- the month's total degree-days of heating actually delivered, occupied and vacant combined.
    Heating cost is proportional to w (cost per heating degree-day x w)."""
    return {
        month: days * hdd_per_day[month]["occupied"] + (DAYS_IN_MONTH[month] - days) * hdd_per_day[month]["vacant"]
        for month, days in occupied_days.items()
    }


def calibrate_gains_offset(
    config: dict[str, Any],
    heating_pool: float,
    cop: float,
    gains_occupied_usd_per_day: float,
    gains_vacant_usd_per_day: float,
    calibration_occupied_days: dict[str, float],
    temperatures: dict[str, float],
) -> dict[str, float]:
    """Solves for the GAINS OFFSET (degrees F the balance point sits below the thermostat setpoint)
    from the deck's own utilities numbers -- user decision 2026-11-22: calibrate it rather than guess.

    Physics: the unit's non-heating electricity all ends up as heat indoors, so heat comes on only
    once losses exceed those gains, i.e. below balance = setpoint - offset, with
        offset = gains / heat-loss rate.
    Both are known in dollars: gains = non-heating electric cost per day (occupied days: flat +
    occupancy-driven electric; vacant days: flat electric only); heat-loss rate per degree = cost per
    heating degree-day k x COP (heat delivered per dollar of heating, relative to the gains' 1 kWh in
    = 1 kWh of heat). The electricity price cancels, so no price input is needed:
        offset_occupied = gains_occupied / (k x COP),   offset_vacant = gains_vacant / (k x COP).
    k itself depends on the offset (k = heating pool / annual heating weight, and the weight shrinks
    as the balance point drops), so the occupied offset x solves
        x x COP x H - gains_occupied x sum(w(x)) = 0,
    which increases monotonically in x -> exactly one root, found by brentq. The vacant offset is x
    scaled by gains_vacant / gains_occupied (same k).

    Caveats (roughly offsetting; documented, not modeled): the flat electric part includes fixed
    service charges that produce no heat, and some water-heating energy goes down the drain (both
    overstate gains); body heat, sun and heat from neighboring units are left out (understates).

    Returns {"gains_offset_occupied_f", "gains_offset_vacant_f", "balance_point_occupied_f",
    "balance_point_vacant_f"}."""
    occupied_setpoint, vacant_setpoint = config["occupied_setpoint_f"], config["vacant_setpoint_f"]
    std = config["daily_temperature_std_f"]
    vacant_ratio = gains_vacant_usd_per_day / gains_occupied_usd_per_day if gains_occupied_usd_per_day > 0 else 0.0

    def annual_weight(offset: float) -> float:
        hdd = heating_degree_days_per_day(temperatures, occupied_setpoint - offset, vacant_setpoint - offset * vacant_ratio, std)
        return sum(heating_weights(calibration_occupied_days, hdd).values())

    def balance_equation(offset: float) -> float:
        return offset * cop * heating_pool - gains_occupied_usd_per_day * annual_weight(offset)

    if gains_occupied_usd_per_day > 0:
        # Far enough below every month's temperature that the annual weight is ~0 -> equation > 0.
        upper = occupied_setpoint - min(temperatures.values()) + 12 * std
        offset = float(brentq(balance_equation, 0.0, upper))
    else:
        offset = 0.0
    vacant_offset = offset * vacant_ratio
    return {
        "gains_offset_occupied_f": offset,
        "gains_offset_vacant_f": vacant_offset,
        "balance_point_occupied_f": occupied_setpoint - offset,
        "balance_point_vacant_f": vacant_setpoint - vacant_offset,
    }


def calibrate_utilities(
    config: dict[str, Any],
    heating: dict[str, Any],
    calibration_occupied_days: dict[str, float],
    temperatures: dict[str, float],
) -> dict[str, Any]:
    """CALIBRATION half of the three-category utilities model: sizes the three pools so that, under
    calibration_occupied_days (the occupancy the observed bill was measured under), one year adds up
    to exactly A = 12 x config["average_monthly_cost"] (the combined bill, combine_utility_bills). Kept SEPARATE from apply_utilities so a
    different occupancy profile can be applied to the same calibration (e.g. the previous owner's real
    occupancy for calibration, this deck's for application).

    Steps: split A by component weight; carve each component's heating fraction (carrying_costs.
    resolve_heating_type) out into the HEATING pool H; split each component's non-heating remainder by
    its occupancy_fraction into the OCCUPANCY pool U and the FLAT pool F. The GAINS OFFSET
    (calibrate_gains_offset) then sets the occupied and vacant balance points, which fix each month's
    expected heating degree-days per day. Then rates:
        u = U / sum(occupied days)          (cost per occupied day)
        k = H / sum(heating weights)        (cost per heating degree-day, see heating_weights)
        flat per month = F / 12
    No heating pool (heating type 0): offsets are 0 and unused. Raises ValueError for gas heating
    (type 4) -- the offset calibration needs electric heating (gas would need a gas-to-electric price
    ratio; earmarked) -- and if a pool has cost but nothing to spread it over.

    Returns {"annual_observed_total", "flat_pool", "occupancy_pool", "heating_pool", "flat_monthly",
    "cost_per_occupied_day", "cost_per_heating_degree_day", "internal_gains_usd_per_day" ({"occupied",
    "vacant"}), the four calibrate_gains_offset keys, "hdd_per_day" ({month: {"occupied", "vacant"}},
    what apply_utilities uses), "pools_by_component"}."""
    annual = 12 * config["average_monthly_cost"]
    pools_by_component = {}
    for name, component in config["components"].items():
        amount = component["weight"] * annual
        heat = heating["heating_fraction_by_component"][name] * amount
        rest = amount - heat
        pools_by_component[name] = {
            "heating": heat,
            "occupancy": rest * component["occupancy_fraction"],
            "flat": rest * (1 - component["occupancy_fraction"]),
        }
    heating_pool = sum(p["heating"] for p in pools_by_component.values())
    occupancy_pool = sum(p["occupancy"] for p in pools_by_component.values())
    flat_pool = sum(p["flat"] for p in pools_by_component.values())

    total_days = sum(calibration_occupied_days.values())
    if occupancy_pool > 0 and total_days == 0:
        raise ValueError("carrying_costs.utilities: occupancy-driven cost but zero occupied days all year to spread it over")

    electric = pools_by_component["electric"]
    gains_vacant = electric["flat"] / sum(DAYS_IN_MONTH.values())
    gains_occupied = gains_vacant + (electric["occupancy"] / total_days if total_days > 0 else 0.0)
    if heating_pool > 0:
        if heating["carrier"] != "electric":
            raise ValueError(
                f"carrying_costs.utilities: heating_type {heating['heating_type']} ({heating['name']}) is not supported yet -- "
                "the gains-offset calibration needs electric heating (types 1-3); gas would need a gas-to-electric price ratio"
            )
        offsets = calibrate_gains_offset(
            config, heating_pool, heating["cop"], gains_occupied, gains_vacant, calibration_occupied_days, temperatures
        )
    else:
        offsets = {
            "gains_offset_occupied_f": 0.0,
            "gains_offset_vacant_f": 0.0,
            "balance_point_occupied_f": config["occupied_setpoint_f"],
            "balance_point_vacant_f": config["vacant_setpoint_f"],
        }
    hdd_per_day = heating_degree_days_per_day(
        temperatures, offsets["balance_point_occupied_f"], offsets["balance_point_vacant_f"], config["daily_temperature_std_f"]
    )
    total_weight = sum(heating_weights(calibration_occupied_days, hdd_per_day).values())
    if heating_pool > 0 and total_weight == 0:
        raise ValueError(
            "carrying_costs.utilities: heating cost but zero heating degree-days all year -- check the setpoints against "
            "the temperature data"
        )
    return {
        "annual_observed_total": annual,
        "flat_pool": flat_pool,
        "occupancy_pool": occupancy_pool,
        "heating_pool": heating_pool,
        "flat_monthly": flat_pool / 12,
        "cost_per_occupied_day": occupancy_pool / total_days if total_days > 0 else 0.0,
        "cost_per_heating_degree_day": heating_pool / total_weight if total_weight > 0 else 0.0,
        "internal_gains_usd_per_day": {"occupied": gains_occupied, "vacant": gains_vacant},
        **offsets,
        "hdd_per_day": hdd_per_day,
        "pools_by_component": pools_by_component,
    }


def apply_utilities(
    calibration: dict[str, Any],
    occupied_days: dict[str, float],
    add_ons: list[dict[str, Any]],
) -> pd.DataFrame:
    """APPLICATION half of the three-category utilities model: one year of monthly costs (before
    growth) for a given occupancy profile, using calibrate_utilities' rates AND its heating degree-days
    per day (the calibrated balance points are part of the calibration, so application must use the
    same ones):
        cost_m = flat/12 + u x occupied_days_m + k x heating_weight_m + sum(add-ons)
    Returns a DataFrame indexed by MONTH_KEYS (calendar order) with columns flat, occupancy, heating,
    add_ons, total, plus heating's own split into heating_occupied (k x occupied days x occupied
    HDD/day) and heating_vacant (k x vacant days x vacant HDD/day, the thermostat-setback days) --
    heating_occupied + heating_vacant = heating -- and the drivers occupied_days,
    hdd_occupied_per_day, hdd_vacant_per_day, heating_weight (kept for the plot and saved model)."""
    hdd_per_day = calibration["hdd_per_day"]
    weights = heating_weights(occupied_days, hdd_per_day)
    add_on_monthly = sum(a["amount_usd"] for a in add_ons)
    rate = calibration["cost_per_heating_degree_day"]
    rows = {}
    for month in MONTH_KEYS:
        flat = calibration["flat_monthly"]
        occupancy = calibration["cost_per_occupied_day"] * occupied_days[month]
        heating = rate * weights[month]
        heating_occupied = rate * occupied_days[month] * hdd_per_day[month]["occupied"]
        rows[month] = {
            "flat": flat,
            "occupancy": occupancy,
            "heating": heating,
            "heating_occupied": heating_occupied,
            "heating_vacant": heating - heating_occupied,
            "add_ons": add_on_monthly,
            "total": flat + occupancy + heating + add_on_monthly,
            "occupied_days": occupied_days[month],
            "hdd_occupied_per_day": hdd_per_day[month]["occupied"],
            "hdd_vacant_per_day": hdd_per_day[month]["vacant"],
            "heating_weight": weights[month],
        }
    return pd.DataFrame.from_dict(rows, orient="index")


def _utilities_balance_point_note(config: dict[str, Any], heating: dict[str, Any], calibration: dict[str, Any]) -> str:
    """One-line caption for utilities_year1_breakdown plot's driver panel: the CALIBRATED balance points (where the
    heat actually comes on) as setpoint minus gains offset, occupied and vacant. Shown on the plot (and
    saved in saved model) rather than printed, per the user (2026-11-22)."""
    if heating["carrier"] is None:
        return "No heating on this bill (heating_type 0) -- balance points not used"
    return (
        f"Heat comes on below (calibrated): occupied {calibration['balance_point_occupied_f']:.1f}°F = "
        f"{config['occupied_setpoint_f']:g}°F setpoint − {calibration['gains_offset_occupied_f']:.1f}°F gains offset;  "
        f"vacant {calibration['balance_point_vacant_f']:.1f}°F = {config['vacant_setpoint_f']:g}°F − "
        f"{calibration['gains_offset_vacant_f']:.1f}°F;  daily temperature spread σ = {config['daily_temperature_std_f']:g}°F"
    )


def combine_utility_bills(bills: list[dict[str, Any]], ctx: RunContext) -> dict[str, Any]:
    """carrying_costs.utilities.bills -> ONE average monthly bill in closing-date dollars (user, 2026-11-30:
    "correct each year for inflation before compiling them"): each included entry's average_monthly_cost is
    restated from its own `year` with the general CPI (the same restatement rental ADR uses,
    models.rental_priors.cpi_restatement_factors), then the plain average is taken. History bills and
    estimates count alike. The spread across entries is REPORTED only (it isn't added as uncertainty:
    utilities' uncertainty comes from its growth latent). Returns {"average_monthly_cost", "entries" (every
    bill + "cpi_factor" and "restated", included or not), "included_count", "spread_sd" (None for one entry),
    "warnings"}."""
    factors, warnings = cpi_restatement_factors(
        {b["year"] for b in bills}, ctx, what="utility bills", where="carrying_costs.utilities.bills"
    )
    entries = [{**b, "cpi_factor": factors[b["year"]], "restated": b["average_monthly_cost"] * factors[b["year"]]}
               for b in bills]
    included = [e["restated"] for e in entries if e["include"]]
    return {
        "average_monthly_cost": sum(included) / len(included),
        "entries": entries,
        "included_count": len(included),
        "spread_sd": statistics.stdev(included) if len(included) > 1 else None,
        "dollars": "closing-date dollars (each entry restated from its own year with the general CPI)",
        "warnings": warnings,
    }


def _bill_year_mismatch_warning(bills: list[dict[str, Any]], history: dict[str, Any], deck: dict[str, Any]) -> list[str]:
    """With calibration_occupied_days_by_month: history, the bill is assumed to have been measured under the
    history sources' occupancy: warn if the included HISTORY bills' years differ from those sources' years."""
    bill_years = sorted({b["year"] for b in bills if b["include"] and b["kind"] == "history"})
    source_years = sorted({s["year"] for s in get_rental_operations_sources(deck) if s["label"] in history["sources"]})
    if not bill_years or bill_years == source_years:
        return []
    return [f"bills from {bill_years} are calibrated against the occupancy of rental history from {source_years} "
            "(calibration_occupied_days_by_month: history) -- the years should match"]


def build_utilities_prior_model(ctx: RunContext, horizon_months: int = 120) -> dict[str, Any]:
    """Builds carrying_costs.utilities' THREE-CATEGORY model (redesigned 2026-11-22, replacing the
    temperature-sine seasonal shape and its hand-picked 0.3 summer floor -- see the deck comment for the
    three categories). The old shape spread the bill by temperature alone; this one separates what
    actually drives each part of the bill (nothing, occupied days, or occupied days x cold), so a
    different occupancy -- or, later, an uncertain one -- moves the right part of the bill.

    HISTORY vs FORECAST (user, 2026-11-30): step 1 LEARNS what things cost from the bills and the occupancy
    they were run up under; steps 3-4 PREDICT. The model's output is DAILY COSTS (step 3); each scenario
    multiplies them by its own predicted occupied/vacant days (carrying_costs.utilities_scenario_periods), so
    a personal_use plan sweep moves utilities without refitting.

    1. Calibrate (calibrate_utilities) against calibration_occupied_days_by_month ("history" = the previous
       owner's rented + owner nights; a hand-entered map; or "deck" = the FALLBACK when there's no record of
       past occupancy: this deck's own expected occupancy under the FIRST personal_use plan, see
       models.rental_priors.expected_occupied_days_by_month), capped at days in month (cap_occupied_days). This includes the GAINS OFFSET (calibrate_gains_offset), which sets
       the occupied/vacant balance points below the thermostat setpoints.
    2. SELF-CHECK: applying the calibration to its own occupancy, without add-ons, must reproduce
       12 x the observed average bill exactly. Raised as an explicit AssertionError (not `assert`, which
       `python -O` strips) -- it guards the calibration algebra, not user input.
    3. DAILY COSTS (models.utilities.utilities_daily_costs): per calendar month, the cost of one VACANT day
       and one OCCUPIED day (flat + add-ons spread over the month's days, plus heating at the vacant/occupied
       degree-days; occupied also adds the per-occupied-day cost). Self-check: daily costs x the first plan's
       days must equal apply_utilities' year-1 table.
    4. For the model plots only: year 1 and its growth (bake_calendar_month_periods, anchored to
       scenario.closing_month) under the FIRST personal_use plan.

    saved model: the validated config, the resolved heating type, the calibration (incl. the calibrated
    gains offsets, balance points and monthly HDD/day), "history_readout" (per month: occupied vs vacant
    days the bills were run up under), "daily_costs_by_calendar_month" (what scenarios read back), the
    first plan's year-1 table and `periods_first_plan` (model plot only), warnings, closing_month. Plots: model plot (the monthly periods, as before) and utilities_year1_breakdown plot
    (plotting.forecast_plots.plot_utilities_year1_breakdown: year-1 stacked categories over occupied
    days and HDD, captioned with the calibrated balance points).

    Returns {"model", "plots" (count of plot data saved), "utilities_report"} -- the report is
    printed by reporting.print_carrying_cost_prior_build_report."""
    deck = ctx.deck
    config = get_utilities_prior_config(deck)
    combined_bills = combine_utility_bills(config["bills"], ctx)
    config["average_monthly_cost"] = combined_bills["average_monthly_cost"]
    bill_warnings = list(combined_bills["warnings"])
    latent_fit = get_growth_fit(config["latent"], ctx)
    closing_month = get_closing_date(deck)["closing_month"]

    heating = resolve_heating_type(config["heating_type"], config["heating_share"], config["components"])
    temperatures = load_temperature_seasonal_data(config["seasonal_data_source"], ctx)

    first_plan = get_personal_use_plans(deck)[0]["name"]
    deck_days, deck_warnings = cap_occupied_days(expected_occupied_days_by_month(ctx, first_plan))
    calibration_warnings: list[str]
    calibration_choice = config["calibration_occupied_days_by_month"]
    if calibration_choice == UTILITIES_CALIBRATION_OCCUPANCY_FROM_DECK:
        calibration_days, calibration_warnings = deck_days, []
        calibration_source = (f"deck occupancy under personal_use plan '{first_plan}' (assumes the previous owner "
                              "used the unit like you will)")
    elif calibration_choice == UTILITIES_CALIBRATION_OCCUPANCY_FROM_HISTORY:
        history = load_history_occupied_days(ctx)
        if history is None:
            raise ValueError(
                "carrying_costs.utilities.calibration_occupied_days_by_month is 'history', but no included "
                "rental_operations source is kind: history with owner_nights_by_month"
            )
        calibration_days, calibration_warnings = cap_occupied_days(history["days"])
        calibration_source = f"previous owner's history ({', '.join(history['sources'])})"
        bill_warnings += _bill_year_mismatch_warning(config["bills"], history, deck)
    else:
        calibration_days, calibration_warnings = cap_occupied_days(calibration_choice)
        calibration_source = "calibration_occupied_days_by_month map"

    calibration = calibrate_utilities(config, heating, calibration_days, temperatures)
    check = apply_utilities(calibration, calibration_days, add_ons=[])
    check_total = float(check[["flat", "occupancy", "heating"]].to_numpy().sum())
    if not math.isclose(check_total, calibration["annual_observed_total"], rel_tol=1e-9):
        raise AssertionError(
            f"utilities calibration self-check failed: year-1 total excluding add-ons {check_total:.6f} != "
            f"12 x observed average {calibration['annual_observed_total']:.6f}"
        )

    year_1 = apply_utilities(calibration, deck_days, config["additional_flat_monthly"])
    monthly_costs = year_1["total"].to_dict()
    add_ons_monthly = float(sum(a["amount_usd"] for a in config["additional_flat_monthly"]))
    daily_costs = utilities_daily_costs(calibration, add_ons_monthly)
    from_daily = utilities_year1_from_daily_costs(daily_costs, deck_days)
    if not all(math.isclose(from_daily[m], monthly_costs[m], rel_tol=1e-9, abs_tol=1e-9) for m in MONTH_KEYS):
        raise AssertionError("utilities daily-cost self-check failed: daily costs x days != apply_utilities' year 1")
    history_readout = {
        m: {"occupied_days": calibration_days[m], "vacant_days": DAYS_IN_MONTH[m] - calibration_days[m]}
        for m in MONTH_KEYS
    }

    report_quantiles = get_report_quantiles(deck)
    ci = (report_quantiles[0], report_quantiles[-1])
    periods = bake_calendar_month_periods(latent_fit, monthly_costs, ci, horizon_months, closing_month)

    year_1_excluding_add_ons = float(year_1[["flat", "occupancy", "heating"]].to_numpy().sum())
    report = {
        "heating": heating,
        "calibration": calibration,
        "calibration_source": calibration_source,
        "calibration_occupied_days": calibration_days,
        "daily_costs": daily_costs,
        "first_plan": first_plan,
        "year_1_total_excluding_add_ons": year_1_excluding_add_ons,
        "year_1_add_ons_total": float(year_1["add_ons"].sum()),
        "bills": combined_bills,
        "warnings": [f"deck occupancy {w}" for w in deck_warnings]
        + [f"calibration occupancy {w}" for w in calibration_warnings]
        + [f"bills: {w}" for w in bill_warnings],
    }

    path_segment = carrying_cost_prior_path("utilities")
    ctx.require_run().save_model(
        path_segment,
        {
            **config,
            "bills_combined": combined_bills,
            "closing_month": closing_month,
            "heating": heating,
            "calibration": calibration,
            "calibration_occupied_days": calibration_days,
            "history_readout": {
                "what": "HISTORY (learning costs): the occupancy the bills were run up under -- "
                + calibration_source,
                "by_calendar_month": history_readout,
            },
            "daily_costs_by_calendar_month": {
                "what": "Closing-date $ per day, before growth: one vacant day / one occupied day (flat + "
                "add-ons spread over the month's days, plus heating; occupied adds the per-occupied-day "
                "cost). Each scenario multiplies these by its own predicted days "
                "(carrying_costs.utilities_scenario_periods) and grows them by `latent`.",
                "add_ons_monthly": add_ons_monthly,
                "by_month": daily_costs,
            },
            "first_plan": first_plan,
            "year_1_by_calendar_month": year_1.to_dict(orient="index"),
            "warnings": report["warnings"],
            "periods_first_plan": periods,
        },
    )

    save_plot(
        ctx, "prior_periods_projection", f"model:{path_segment}",
        periods,
        ci,
        get_outer_band(deck),
        horizon_months,
        title=(
            f"Utilities (Monthly) — Uninformed Carrying-Cost Prior ({int(ci[0] * 100)}-{int(ci[1] * 100)}% Band)\n"
            f"Month 0 = closing month ({MONTH_KEYS[closing_month - 1].capitalize()}); personal-use plan "
            f"'{first_plan}' (scenarios use their own)"
        ),
        ylabel="USD/month",
        zoom_months=12,
    )

    save_plot(
        ctx, "utilities_year1_breakdown", f"model:{path_segment}",
        year_1,
        title=(
            f"Utilities — Year-1 Monthly Cost by Category (before growth), personal-use plan '{first_plan}'\n"
            f"Heating: {heating['name']}; observed average \\${config['average_monthly_cost']:,.0f}/month "
            f"({combined_bills['included_count']} bill entr{'y' if combined_bills['included_count'] == 1 else 'ies'}, "
            "closing-date \\$)"
        ),
        driver_title=_utilities_balance_point_note(config, heating, calibration),
    )
    return {"model": path_segment, "plots": 2, "utilities_report": report}
