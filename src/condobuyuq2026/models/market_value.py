"""The property's market value (assessor) model: the closing-anchored, averaged-window stair-step and its
Denver-to-Keystone linear calibration against the property's known reassessments.
"""

from __future__ import annotations

import io

from typing import Any, cast

import numpy as np
import pandas as pd

from condobuyuq2026.context import RunContext
from condobuyuq2026.input_deck import DERIVED_LATENT_COMPONENTS
from condobuyuq2026.models.prior_store import carrying_cost_prior_path
from condobuyuq2026.input_deck import get_closing_date
from condobuyuq2026.input_deck import get_forecast_model_name
from condobuyuq2026.models.fits import get_growth_fit
from condobuyuq2026.input_deck import get_market_value_config
from condobuyuq2026.input_deck import get_outer_band
from condobuyuq2026.input_deck import get_report_quantiles
from condobuyuq2026.raw_data import load_monthly_series
import math
from scipy.stats import norm
from condobuyuq2026.models.ou import project_term_structure
from condobuyuq2026.plotting.registry import save_plot


REASSESSMENT_AVERAGING_WINDOW_MONTHS = 18  # 1.5 years -- Colorado's own real assessment-cycle


def months_to_first_reassessment(closing_month: int, first_reassessment_year: int) -> int:
    """Whole months from closing to January 1 of (closing_year + first_reassessment_year) -- e.g.
    closing_month=10 (October), first_reassessment_year=2 gives 15 (Nov+Dec of closing_year, all of
    year closing_year+1, plus Jan of closing_year+2 -- 12*2 - (10-1) = 15). closing_year itself
    cancels out of this formula (first_reassessment_year is already relative to it), so only
    closing_month matters here."""
    return first_reassessment_year * 12 - (closing_month - 1)


def reassessment_boundary_months(
    closing_month: int, first_reassessment_year: int, reassessment_frequency_years: int, num_periods: int
) -> list[int]:
    """Returns the month offsets (from closing, t=0) where market_value's assessed value changes:
    [0, M_1, M_1+P, M_1+2P, ..., M_1+(num_periods-1)*P] -- period k spans [boundaries[k],
    boundaries[k+1]) (the last period is open-ended). Period 0 (before the first reassessment) is
    the deterministic initial_price itself; every period from 1 onward is an AVERAGED value -- see
    carrying_costs.project_market_value_schedule's own docstring for the full mechanism."""
    period_months = reassessment_frequency_years * 12
    m1 = months_to_first_reassessment(closing_month, first_reassessment_year)
    return [0] + [m1 + k * period_months for k in range(num_periods)]


def historical_index_level(monthly_series: pd.Series, closing_calendar_date: pd.Timestamp, offset_months: int) -> float:
    """The REAL, already-recorded RAW index level at (closing + offset_months) -- offset_months
    should be <= 0 (a calendar month at or before closing; see
    carrying_costs.project_market_value_schedule's docstring for why only pre-closing months use
    real data instead of a projection). Uses Series.asof, which returns the last valid (non-NaN)
    value AT OR BEFORE a given timestamp -- this both skips real gap months in the raw data AND, if
    closing itself is a near-future month the raw data doesn't extend to yet, pins to the latest
    actually-recorded value rather than needing a separate "today vs. closing" special case.

    Returns the RAW index level (not a ratio to closing) -- market_value's own forward model scales
    by a combined Denver-to-Keystone conversion factor (see compute_market_value_offset), not by a
    growth-factor-relative-to-closing the way an earlier version of this mechanism did.
    """
    target_date = closing_calendar_date + pd.DateOffset(months=offset_months)
    # Series.asof's stub return type is broader than what it actually returns for a scalar `where`
    # (a single float, or NaN) -- cast so downstream arithmetic sees a plain float, not the stub's
    # own overly-wide union (same reasoning as models.ou.py's own np.log cast).
    value = cast(float, monthly_series.asof(target_date))
    if math.isnan(value):
        raise ValueError(
            f"No historical data at or before {target_date.date()} in this founding process's own "
            "raw series -- closing_month/closing_year (or a reassessment window that reaches "
            "further back) predates all available historical data."
        )
    return value


def _window_average_index(monthly_series: pd.Series, window_start: pd.Timestamp, window_end: pd.Timestamp) -> float:
    """Real average index level over [window_start, window_end] (inclusive, monthly) -- e.g. the
    18-month averaging window a real reassessment was actually based on."""
    months = pd.date_range(window_start, window_end, freq="MS")
    values = [cast(float, monthly_series.asof(month)) for month in months]
    return sum(values) / len(values)


def fit_market_value_calibration(
    ctx: RunContext, history: list[dict[str, Any]] | None = None
) -> dict[str, Any]:
    """FITTING AND VALIDATION APPROACH, in brief: home_price's own OU fit already captures Denver-
    metro market TREND and uncertainty from real Denver data; this function calibrates that trend
    into actual Keystone dollars via a plain least-squares LINE (slope + intercept) between Denver's
    own real average, over each of this property's known real reassessment windows, and what this
    property was ACTUALLY assessed at over that same window. Every number here is in real units:
    Denver averages are index points, assessed values and the fitted slope/intercept convert index
    points to USD.

    Per the user's own correction (2026-09-28): this is NOT "average several ratios into one scalar"
    (a prior pass did that, and the user rightly pointed out it adds nothing a plain ratio didn't
    already do). A LINE (not a single ratio) is fit instead, because a ratio forces the relationship
    through the origin -- a line lets slope and intercept separately absorb (a) how much Keystone's
    OWN price level differs from Denver's index units and (b) any additional flat gap between the two
    markets that a pure scale factor can't express. With exactly 2 known points (the common case
    today) the line passes through both EXACTLY, matching them with zero error; with more points
    later, it becomes a genuine least-squares regression that can average out noise across cycles;
    with exactly 1 point (no real history yet, just the current one), slope/intercept can't both be
    identified, so this falls back to a pure proportional line through the origin (intercept=0),
    degenerating gracefully to the single-point case.

    CRITICALLY: `market_value.initial_price` is used as one of the fitting points (it IS a real,
    0%-uncertainty known value, valuable for calibrating the line), but the model's own "right now"
    period is NEVER derived from this fitted line -- see build_market_value_change_magnitude, which
    always reports initial_price directly and exactly regardless of what this function returns. This
    function's job is ONLY to calibrate how the model should extrapolate FUTURE reassessments.

    Each observation's own Denver-side value is the Denver-metro index's real average over THAT
    exact averaging window (window_start through window_end, matching what the assessor actually
    used for that record -- see load_market_value_history). load_market_value_history always returns
    at least ONE record (see that function's own docstring), so this always has something to fit
    even before any real workspace/inputs/files/<...>.csv exists.

    Returns {"slope", "intercept", "observations": [{"effective_year", "denver_window_avg",
    "keystone_actual"}, ...]}.
    """
    deck = ctx.deck
    config = get_market_value_config(deck)
    monthly_series = load_monthly_series(ctx.workspace, get_forecast_model_name(config["latent"], deck))
    history = history if history is not None else load_market_value_history(ctx)

    observations = [
        {
            "effective_year": record["effective_year"],
            "denver_window_avg": _window_average_index(monthly_series, record["window_start"], record["window_end"]),
            "keystone_actual": record["assessed_value"],
        }
        for record in history
    ]

    denver_values = [o["denver_window_avg"] for o in observations]
    keystone_values = [o["keystone_actual"] for o in observations]
    if len(observations) == 1:
        # Can't identify both slope and intercept from a single point -- fall back to a pure
        # proportional relationship (a line through the origin AND that one point), the same
        # degenerate case a plain ratio would give.
        slope = keystone_values[0] / denver_values[0]
        intercept = 0.0
    else:
        slope, intercept = np.polyfit(denver_values, keystone_values, 1)

    return {"slope": float(slope), "intercept": float(intercept), "observations": observations}


def _month_index(date: pd.Timestamp) -> int:
    """Whole calendar months since year 0 -- lets month-since-closing arithmetic (e.g. placing a
    real observation's window midpoint on a "months from closing" x-axis) use plain integer
    subtraction instead of pandas Period gymnastics."""
    return date.year * 12 + date.month


def annotate_observation_timing(
    record: dict[str, Any], closing_calendar_date: pd.Timestamp, reassessment_frequency_years: int
) -> dict[str, Any]:
    """Adds a history record's (see load_market_value_history) own timing, all in whole
    months-since-closing, for plotting.forecast_plots.plot_market_value_correction_diagnostic's
    scatter + reference lines:
    - "month_since_closing": the averaging window's own MIDPOINT -- where the "Actuals" dot is drawn.
    - "window_start_month"/"window_end_month": the averaging window itself (window_start through
      window_end, real dates from the record) -- for the thin red "Averaging Window" line.
    - "period_start_month"/"period_end_month": the reassessment_frequency_years-long period, starting
      January 1 of the record's own effective_year, that this assessed value actually HELD for
      real-world tax purposes -- for the right panel's thin black "Assessment Period" line. Distinct
      from the averaging window: the window is what the value was CALCULATED from, the period is when
      it was IN EFFECT (the two don't overlap -- the period starts only after the window ends).
    """
    closing_month_index = _month_index(closing_calendar_date)
    window_start_month = _month_index(pd.Timestamp(record["window_start"])) - closing_month_index
    window_end_month = _month_index(pd.Timestamp(record["window_end"])) - closing_month_index
    period_start_month = _month_index(pd.Timestamp(year=record["effective_year"], month=1, day=1)) - closing_month_index
    return {
        **record,
        "month_since_closing": (window_start_month + window_end_month) // 2,
        "window_start_month": window_start_month,
        "window_end_month": window_end_month,
        "period_start_month": period_start_month,
        "period_end_month": period_start_month + reassessment_frequency_years * 12,
    }


def build_market_value_naive_reference(
    ctx: RunContext, history: list[dict[str, Any]] | None = None, horizon_months: int = 120
) -> pd.DataFrame:
    """MODEL-DIAGNOSTIC ONLY -- never read by any scenario run, and NOT used by
    build_market_value_change_magnitude itself. Projects home_price's raw OU fit as ONE continuous
    trajectory, scaled by a PLAIN proportional factor (initial_price / denver_level_at_closing, no
    intercept) so it passes through initial_price exactly at closing -- i.e. what
    fit_market_value_calibration's line would degenerate to if its intercept were forced to 0. Used
    by build_market_value_informed_model to draw plotting.forecast_plots.
    plot_market_value_correction_diagnostic, so it's visible at a glance whether a plain
    unit-conversion scalar already passes near this property's real known reassessment values, or
    whether (motivating the fitted intercept) it systematically misses them.

    Returns a DataFrame indexed by month-since-closing (negative = real Denver history, via
    historical_index_level; 0..horizon_months = project_term_structure's own projection, evaluated at
    both the deck's report_quantiles and the wide (0.01, 0.99) reference band) with columns
    "median"/"lo"/"hi"/"lo_outer"/"hi_outer", all pre-scaled to USD by the plain factor.
    """
    deck = ctx.deck
    config = get_market_value_config(deck)
    latent_fit = get_growth_fit(config["latent"], ctx)
    monthly_series = load_monthly_series(ctx.workspace, get_forecast_model_name(config["latent"], deck))
    history = history if history is not None else load_market_value_history(ctx)

    closing = get_closing_date(deck)
    closing_calendar_date = pd.Timestamp(year=closing["closing_year"], month=closing["closing_month"], day=1)
    closing_month_index = _month_index(closing_calendar_date)
    denver_level_at_closing = cast(float, monthly_series.asof(closing_calendar_date))
    scale = config["initial_price"] / denver_level_at_closing

    earliest_month = min([0] + [_month_index(pd.Timestamp(r["window_start"])) - closing_month_index for r in history])
    history_months = list(range(earliest_month, 0))
    history_levels = [historical_index_level(monthly_series, closing_calendar_date, m) * scale for m in history_months]

    report_quantiles = get_report_quantiles(deck)
    ci = (report_quantiles[0], report_quantiles[-1])
    projection = project_term_structure(latent_fit, p0=denver_level_at_closing, horizon_months=horizon_months, ci=ci)
    outer_projection = project_term_structure(
        latent_fit, p0=denver_level_at_closing, horizon_months=horizon_months, ci=get_outer_band(deck)
    )

    months = history_months + list(projection.index)
    return pd.DataFrame(
        {
            "median": history_levels + list(projection["median"] * scale),
            "lo": history_levels + list(projection["lo"] * scale),
            "hi": history_levels + list(projection["hi"] * scale),
            "lo_outer": history_levels + list(outer_projection["lo"] * scale),
            "hi_outer": history_levels + list(outer_projection["hi"] * scale),
        },
        index=pd.Index(months, name="month"),
    )


def build_market_value_change_magnitude(ctx: RunContext, horizon_months: int = 120) -> dict[str, Any]:
    """Builds market_value's own CHANGE-MAGNITUDE model, already in ACTUAL USD -- no further
    scaling needed downstream (see fit_market_value_calibration's own docstring for the fitting/
    validation approach, and the "no more scaling" rationale below) -- independent of any particular
    scenario's horizon_years or purchase_price. The expensive part (real historical lookups + OU
    projections + the pre-closing/projected averaging blend, see
    carrying_costs.project_market_value_schedule's own docstring for the full per-reassessment
    mechanism) is done ONCE here, so a scenario run never repeats it. Called by
    build_market_value_informed_model (the build step) -- NOT by
    carrying_costs.project_market_value_schedule, which just loads the SAVED result directly.

    horizon_months: the "extrapolation limit" -- how far out to precompute reassessment periods for.
    Must cover whatever scenario.horizon_years the deck's sweep might need; defaults to 120 (10
    years), matching every other carrying_cost_prior build function's own default.

    Returns {"closing_month", "first_reassessment_year", "reassessment_frequency_years", "latent",
    "calibration" (see fit_market_value_calibration -- kept here so the validation plot/report don't
    need to recompute it), "periods": [{"start_month", "end_month" (None for the last, open-ended
    period), "known_value", "projected_value", "growth_sigma"}, ...]}. `known_value`/`projected_value`
    are ALREADY IN USD (unlike an earlier version of this mechanism, which stored raw Denver-index
    units plus a separate scale factor applied at use time) -- this module's job is done producing
    them; nothing downstream needs to know Denver index units exist at all. A period's median/lo/hi
    at a given confidence level is:
        median = known_value + projected_value
        lo/hi  = known_value + projected_value * exp(z_lo/hi * growth_sigma)
    (`known_value` is the window's known/recorded contribution, already converted to USD via the
    fitted calibration line; `projected_value` is the projected contribution, also in USD;
    `growth_sigma` the projected portion's own representative log-space uncertainty -- unaffected by
    the USD conversion, since it's a ratio. `growth_sigma` is deliberately NOT resolved to a lo/hi at
    any particular confidence level here, so the SAME saved model answers any report_quantiles the
    deck is set to at use time, without rebuilding.)

    Period 0 (before the first reassessment) is special-cased to `known_value = initial_price`,
    `projected_value = 0`, `growth_sigma = 0` DIRECTLY -- market_value.initial_price is known exactly
    from the deck (0% uncertainty, the user's own explicit requirement), never re-derived from the
    fitted calibration line even though that line is itself informed by this same value (see
    fit_market_value_calibration's own docstring for why those are different things).
    """
    deck = ctx.deck
    config = get_market_value_config(deck)
    if config["latent"] not in DERIVED_LATENT_COMPONENTS:
        raise NotImplementedError(
            f"market_value.latent={config['latent']!r} isn't a founding process -- the pre-closing "
            "averaging window needs REAL historical market data, which only exists for "
            "forecast_models' three founding processes (general/home_price/market), not a synthetic "
            "derived_latents entry."
        )
    latent_fit = get_growth_fit(config["latent"], ctx)
    monthly_series = load_monthly_series(ctx.workspace, get_forecast_model_name(config["latent"], deck))

    closing = get_closing_date(deck)
    closing_calendar_date = pd.Timestamp(year=closing["closing_year"], month=closing["closing_month"], day=1)
    denver_level_at_closing = cast(float, monthly_series.asof(closing_calendar_date))

    calibration = fit_market_value_calibration(ctx)
    slope, intercept = calibration["slope"], calibration["intercept"]

    reassessment_frequency_months = config["reassessment_frequency_years"] * 12
    m1 = months_to_first_reassessment(closing["closing_month"], config["first_reassessment_year"])
    num_periods = max(1, -(-(horizon_months - m1) // reassessment_frequency_months) + 1)  # ceil division
    boundaries = reassessment_boundary_months(
        closing["closing_month"], config["first_reassessment_year"], config["reassessment_frequency_years"], num_periods
    )

    # Each reassessment k's window looks BACKWARD from its own start: [boundaries[k] - P, boundaries[k]
    # - P + REASSESSMENT_AVERAGING_WINDOW_MONTHS) -- see this module's docstring for the worked
    # example. Collect every window up front so the OU projection below is computed ONCE, far enough
    # to cover the furthest-out month any window actually needs.
    windows = [
        list(range(boundaries[k] - reassessment_frequency_months, boundaries[k] - reassessment_frequency_months + REASSESSMENT_AVERAGING_WINDOW_MONTHS))
        for k in range(1, len(boundaries))
    ]
    projected_months = sorted({m for window in windows for m in window if m > 0})
    report_quantiles = get_report_quantiles(deck)
    ci = (report_quantiles[0], report_quantiles[-1])
    z_hi = norm.ppf(ci[1])
    max_projected_h = max(projected_months) if projected_months else 1
    # p0 = the REAL Denver index level as of closing (not 1.0) -- this projection stays in raw
    # Denver-index units; the calibration's slope/intercept convert to USD only at the very end
    # (see docstring) so growth_sigma (recovered just below) stays a clean, unitless ratio.
    projection = project_term_structure(latent_fit, p0=denver_level_at_closing, horizon_months=max_projected_h, ci=ci)
    # Recover each h's own log-space sigma from the projection's own median/hi (CI-independent once
    # divided back out by z_hi, and scale-invariant -- unaffected by using a raw Denver level instead
    # of 1.0 as p0) -- so it can be re-combined with any ci at USE time, not just the one read here
    # at build time. np.log on a Series returns a Series at runtime (numpy ufuncs respect pandas'
    # __array_ufunc__), but numpy's stubs don't know that and declare NDArray -- cast so type
    # checkers see the real runtime type (same reasoning as models.ou.py's own cast).
    sigma_at_h = cast(pd.Series, np.log(projection["hi"] / projection["median"]) / z_hi)

    periods: list[dict[str, Any]] = [
        {
            "start_month": 0,
            "end_month": boundaries[1],
            "known_value": config["initial_price"],
            "projected_value": 0.0,
            "growth_sigma": 0.0,
        }
    ]
    for k in range(1, len(boundaries)):
        window_months = windows[k - 1]
        known_months = [m for m in window_months if m <= 0]
        window_projected_months = [m for m in window_months if m > 0]
        known_sum = sum(historical_index_level(monthly_series, closing_calendar_date, m) for m in known_months)
        if window_projected_months:
            projected_median_sum = sum(projection.loc[m, "median"] for m in window_projected_months)
            representative_sigma = sum(sigma_at_h.loc[m] for m in window_projected_months) / len(window_projected_months)
        else:
            projected_median_sum = 0.0
            representative_sigma = 0.0
        n_total = len(window_months)
        denver_a = known_sum / n_total
        denver_b = projected_median_sum / n_total
        period_end = boundaries[k + 1] if k + 1 < len(boundaries) else None
        periods.append(
            {
                "start_month": boundaries[k],
                "end_month": period_end,
                # Converted to USD here via the fitted calibration line -- see this function's own
                # docstring for the known_value/projected_value split and why intercept belongs
                # entirely with known_value (it's a deterministic term, unaffected by projection
                # uncertainty).
                "known_value": slope * denver_a + intercept,
                "projected_value": slope * denver_b,
                "growth_sigma": representative_sigma,
            }
        )

    return {
        "closing_month": closing["closing_month"],
        "first_reassessment_year": config["first_reassessment_year"],
        "reassessment_frequency_years": config["reassessment_frequency_years"],
        "latent": config["latent"],
        "calibration": {"slope": slope, "intercept": intercept, "observations": calibration["observations"]},
        "periods": periods,
    }


def _current_cycle_observation(deck: dict[str, Any]) -> dict[str, Any]:
    """Synthesizes THIS cycle's own known-real-value observation from initial_price/
    first_reassessment_year/reassessment_frequency_years directly, rather than requiring it to be
    hand-duplicated as a row in the history CSV (which would risk drifting out of sync with
    initial_price if one gets edited and not the other). "This cycle" means the reassessment
    effective at or before closing -- i.e. the one initial_price itself reflects (see
    market_value's own deck comment for the "reassessment = effective date" convention this
    depends on): effective_year = closing_year + first_reassessment_year - reassessment_frequency_years
    (one cycle earlier than the NEXT reassessment first_reassessment_year points to), and its own
    averaging window is the same first-18-months-of-the-preceding-cycle rule every other
    reassessment uses.

    Returns {"effective_year", "window_start", "window_end", "assessed_value": initial_price} in the
    same shape load_market_value_history's own CSV-sourced records use.
    """
    config = get_market_value_config(deck)
    closing = get_closing_date(deck)
    effective_year = closing["closing_year"] + config["first_reassessment_year"] - config["reassessment_frequency_years"]
    window_start = pd.Timestamp(year=effective_year - config["reassessment_frequency_years"], month=1, day=1)
    window_end = window_start + pd.DateOffset(months=REASSESSMENT_AVERAGING_WINDOW_MONTHS - 1)
    return {
        "effective_year": effective_year,
        "window_start": window_start,
        "window_end": window_end,
        "assessed_value": config["initial_price"],
    }


MARKET_VALUE_HISTORY_COLUMNS = ("effective_year", "window_start", "window_end", "assessed_value")


def load_market_value_history(ctx: RunContext) -> list[dict[str, Any]]:
    """Loads market_value.validation_data_source (a filename under <workspace>/inputs/files/ -- see that field's
    own deck comment for the file format) -- the county assessor's
    own ACTUAL past reassessment records for this property -- PLUS an automatically-synthesized
    record for the CURRENT cycle (see _current_cycle_observation; this is what "add the current
    initial price to the same variable" means -- initial_price is never hand-duplicated into the
    CSV, it's derived from the deck fields that already exist).

    Returns a list of {"effective_year": int, "window_start"/"window_end": pd.Timestamp,
    "assessed_value": float} dicts, sorted chronologically. If validation_data_source is blank/
    absent, returns just the synthesized current-cycle record (so this function ALWAYS returns at
    least one observation) -- compute_market_value_offset's own single-point fallback then
    degenerates to using that one record, equivalent to the model's original initial_price-only
    anchor. A NAMED file that is missing, or lacks the columns effective_year, window_start,
    window_end, assessed_value, is an error (blank the field to run without it).
    """
    deck = ctx.deck
    config = get_market_value_config(deck)
    records: list[dict[str, Any]] = [_current_cycle_observation(deck)]

    filename = config["validation_data_source"]
    if filename:
        content = ctx.read_input_file(filename)
        if content is not None:
            df = pd.read_csv(io.BytesIO(content))
            missing = [c for c in MARKET_VALUE_HISTORY_COLUMNS if c not in df.columns]
            if missing:
                raise ValueError(f"input file {filename}: missing column(s) {', '.join(missing)} "
                                 f"(expected {', '.join(MARKET_VALUE_HISTORY_COLUMNS)})")
            records.extend(
                {
                    "effective_year": int(row["effective_year"]),
                    "window_start": pd.Timestamp(f"{row['window_start']}-01"),
                    "window_end": pd.Timestamp(f"{row['window_end']}-01"),
                    "assessed_value": float(row["assessed_value"]),
                }
                for _, row in df.iterrows()
            )

    return sorted(records, key=lambda r: cast(pd.Timestamp, r["window_start"]))


def build_market_value_informed_model(ctx: RunContext, horizon_months: int = 120) -> dict[str, Any]:
    """Builds carrying_costs.property_tax.market_value's own CHANGE-MAGNITUDE model (see
    build_market_value_change_magnitude for the actual computation and units -- ALREADY in USD, see
    that function's own docstring) and its sanity-check plot, PLUS (this is the "informed" half) a
    validation plot showing the fitted Denver-to-Keystone calibration line against the real
    observations that informed it, if load_market_value_history returns at least 2 records (the
    synthesized current-cycle one plus at least one real historical row from
    market_value.validation_data_source's own CSV).

    FITTING AND VALIDATION, IN BRIEF (see fit_market_value_calibration's own docstring for the full
    version): home_price's OU fit supplies the Denver-metro TREND and its propagated uncertainty from
    real Denver data; a separate least-squares LINE calibrates that trend into actual Keystone
    dollars, fit against however many of this property's own known real reassessment values exist.
    This is NOT diagnostic-only -- the fitted line is genuinely what the saved model uses to convert
    Denver units to USD for every FUTURE reassessment. It's still a bounded, low-risk use of the
    data: only 2 parameters (slope, intercept) are ever estimated, the OU model's own growth-rate/
    variance SHAPE is completely untouched, and market_value.initial_price -- 0% uncertain, the
    actual current answer -- is used to help fit the line but is NEVER itself re-derived from it (see
    build_market_value_change_magnitude's own docstring for the exact guarantee).

    The saved model plot draws each reassessment period as its OWN independent object (see
    plotting.forecast_plots.plot_periods_stairstep) -- a clean vertical break at each
    reassessment instead of a diagonal line connecting periods, since the value doesn't actually
    move between reassessments. Saves model carrying_cost_priors/informed/market_value in the run +
    plot data prior_periods_stairstep (+ market_value_calibration and market_value_correction if history has
    at least 2 rows).

    market_value_correction plot (build_market_value_naive_reference +
    plotting.forecast_plots.plot_market_value_correction_diagnostic) is a MODEL-BUILD-ONLY diagnostic,
    not a scenario result: a naive, intercept-free (pure proportional) reference trajectory next to
    the actual saved model, both with the real known reassessment values overlaid, so the calibration
    line's own effect on the model's dynamics is visible directly over time, not just as the
    two-point scatter market_value_calibration plot already shows.

    Returns {"model", "plots" (count of plot data saved: model + calibration + diagnostic when >= 2
    observations exist), "calibration_report" (only if >= 2 observations exist --
    fit_market_value_calibration's own slope/intercept/observations, for
    reporting.print_carrying_cost_prior_build_report)}.
    """
    deck = ctx.deck
    change_magnitude = build_market_value_change_magnitude(ctx, horizon_months)

    path_segment = carrying_cost_prior_path("market_value")
    ctx.require_run().save_model(path_segment, change_magnitude)

    report_quantiles = get_report_quantiles(deck)
    ci = (report_quantiles[0], report_quantiles[-1])
    save_plot(
        ctx, "prior_periods_stairstep", f"model:{path_segment}",
        change_magnitude["periods"],
        ci,
        get_outer_band(deck),
        horizon_months=horizon_months,
        title=f"Market Value (Stair-Stepped) — Informed Carrying-Cost Prior ({int(ci[0] * 100)}-{int(ci[1] * 100)}% Band)",
    )

    result: dict[str, Any] = {"model": path_segment, "plots": 1}
    calibration = change_magnitude["calibration"]
    if len(calibration["observations"]) >= 2:
        save_plot(
            ctx, "market_value_calibration", f"model:{path_segment}",
            calibration,
            title="Market Value — Denver-to-Keystone Calibration",
        )
        result["plots"] += 1
        result["calibration_report"] = calibration

        history = load_market_value_history(ctx)
        closing = get_closing_date(deck)
        closing_calendar_date = pd.Timestamp(year=closing["closing_year"], month=closing["closing_month"], day=1)
        naive_trajectory = build_market_value_naive_reference(ctx, history, horizon_months)
        observations_with_timing = [
            annotate_observation_timing(record, closing_calendar_date, change_magnitude["reassessment_frequency_years"])
            for record in history
        ]
        save_plot(
            ctx, "market_value_correction", f"model:{path_segment}",
            naive_trajectory,
            change_magnitude["periods"],
            observations_with_timing,
            ci,
            get_outer_band(deck),
            horizon_months=horizon_months,
            title="Market Value: Latent (home price) vs. Linearly Calibrated Model",
        )
        result["plots"] += 1
    return result
