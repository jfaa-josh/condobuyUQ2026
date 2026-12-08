"""The carrying-cost priors built every run from the deck and the run's growth fits (pipeline stage S4; never an
external API): HOA dues (known value + construction_cost growth), insurance and maintenance (a guess + growth,
with a derived level uncertainty), special assessments (a Poisson count x discrete sizes; plus the count
probabilities the per-scenario model shares), and build_all_carrying_cost_prior_models, which also builds the
market value (models.market_value) and utilities (models.utilities) priors.

TWO CLASSES OF PRIOR (models.prior_store.INFORMED_CARRYING_COST_PRIORS): UNINFORMED (hoa_dues_annual,
insurance_annual, maintenance_annual, special_assessment, utilities) -- a projected distribution grown by a
growth/derived-latent model, no historical data of the cost itself; INFORMED (market_value) -- also calibrated to
this property's real reassessments (models.market_value). Each prior is saved in the run's model snapshot under
models.prior_store.carrying_cost_prior_path(name) as the standardized `periods` shape (models.periods), plus its
resolved config for diagnostics; its plots are saved as plot data (drawn on demand).
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from condobuyuq2026.context import RunContext
from condobuyuq2026.models.prior_store import carrying_cost_prior_path
from condobuyuq2026.input_deck import (
    MONTH_KEYS,
    SPECIAL_ASSESSMENT_NO_GROWTH,
    get_closing_date,
    get_build_horizon_months,
    get_outer_band,
    get_hoa_dues_config,
    get_insurance_config,
    get_maintenance_config,
    get_report_quantiles,
    get_special_assessment_config,
)
from condobuyuq2026.models.fits import get_growth_fit
from condobuyuq2026.plotting.registry import save_plot
from condobuyuq2026.models.ou import project_term_structure
from condobuyuq2026.models.periods import bake_annual_periods
from condobuyuq2026.models.periods import bake_hoa_monthly_periods
from condobuyuq2026.models.periods import bake_monthly_periods
from condobuyuq2026.models.market_value import build_market_value_informed_model
from condobuyuq2026.models.utilities import build_utilities_prior_model
from scipy.stats import poisson


                                            # convention (see README.md section 4.6, market_value,
                                            # for the worked Jan2023/Jun2024/Jan2025 example)


def hoa_charge_month_text(association_month: int) -> str:
    """The HOA plots' subtitle: which month's payments carry the once-a-year charge (association_month 1-12)."""
    return f"{MONTH_KEYS[association_month - 1].capitalize()} payments include the once-a-year charge"


def build_hoa_dues_prior_model(ctx: RunContext, horizon_months: int = 120) -> dict[str, Any]:
    """Builds carrying_costs.hoa_dues_annual's own KNOWN-VALUE+GROWTH projection.

    `initial_annual_dues` and `initial_annual_association_dues` are COMBINED into one starting value
    (`initial_combined`) that gets projected as a single draw from `latent`'s own fitted process --
    the user's own explicit request, so the association charge shares in the same growth and
    uncertainty as the rest, rather than being bolted on afterward as a frozen dollar amount. No
    extra_log_variance (both inputs are real known truth values) and NO floor/clamp: an earlier
    version of this function clipped the band at `initial_combined` to enforce "dues only go up,"
    which the user correctly flagged as producing a mixed/censored shape (a point mass at the floor
    plus a truncated lognormal above it), not a real lognormal one -- removed entirely.

    saved model's saved `periods` are GENUINELY MONTHLY (bake_hoa_monthly_periods), each one already
    holding its own correct payment (the billing-month ones already include the association share) -- fully
    self-sufficient, no separate fraction-math needed to reconstruct "the correct model" from saved model
    alone (fixed 2026-09-30 -- `association_dues_fraction` is still echoed into saved model for
    diagnostics, but nothing downstream needs it any more). model plot reuses the exact same
    plot_periods_stairstep market_value's own stair-step uses (HOA dues are billed monthly and held
    flat for 11 months then jump in the once-a-year charge's billing month, structurally identical in shape to market_value's own
    reassessment stair-step, just monthly instead of multi-year).
    """
    deck = ctx.deck
    config = get_hoa_dues_config(deck)
    latent_fit = get_growth_fit(config["latent"], ctx)
    initial_combined = config["initial_annual_dues"] + config["initial_annual_association_dues"]
    association_dues_fraction = config["initial_annual_association_dues"] / initial_combined

    report_quantiles = get_report_quantiles(deck)
    ci = (report_quantiles[0], report_quantiles[-1])

    projection = project_term_structure(latent_fit, p0=initial_combined, horizon_months=horizon_months, ci=ci)
    annual_periods = bake_annual_periods(projection, ci, horizon_months)
    closing_month = get_closing_date(deck)["closing_month"]
    periods = bake_hoa_monthly_periods(annual_periods, association_dues_fraction, horizon_months, closing_month,
                                       config["association_month"])

    path_segment = carrying_cost_prior_path("hoa_dues_annual")
    ctx.require_run().save_model(
        path_segment,
        {
            "initial_annual_dues": config["initial_annual_dues"],
            "initial_annual_association_dues": config["initial_annual_association_dues"],
            "latent": config["latent"],
            "association_dues_fraction": association_dues_fraction,
            "association_month": config["association_month"],
            "closing_month": closing_month,
            "periods": periods,
        },
    )

    save_plot(
        ctx, "prior_periods_stairstep", f"model:{path_segment}",
        periods,
        ci,
        get_outer_band(deck),
        horizon_months,
        title=(
            "HOA Dues (Monthly) — Uninformed Carrying-Cost Prior\nJanuary payments include the annual association charge "
            f"(month 0 = closing month, {MONTH_KEYS[closing_month - 1].capitalize()})"
        ),
    )
    return {"model": path_segment, "plots": 1}


def _build_guess_plus_growth_model(
    name: str, initial_guess: float, latent: str, ctx: RunContext, horizon_months: int, config_fields: dict[str, Any]
) -> dict[str, Any]:
    """Shared builder for the two GUESS+GROWTH entries (insurance_annual, maintenance_annual): a
    hand-elicited guess at today's value, with NO real truth data behind it, so its own point-in-time
    uncertainty is DERIVED from `latent`'s own fitted process (`extra_log_variance = sig^2 * tau / 2`
    -- the OU process's own MARGINAL/STATIONARY rate variance, the same quantity ou_fitting.
    project_monthly_rate's own docstring calls the process's long-run equilibrium spread) rather than
    a separately hand-picked cv. This is a CONSTANT term, not compounding with horizon -- uncertainty
    in the level NOW, not further inflated by extrapolating over a long horizon.

    config_fields are the caller's own resolved config values to echo into saved model for diagnostics
    (e.g. {"initial_guess_mean": ...}) -- kept generic so both callers can pass their own field name.
    Saves just model plot, drawn DIRECTLY from the saved MONTHLY periods (bake_monthly_periods, full
    resolution -- not a separate project_term_structure recomputation) via plot_periods_projection, so
    model plot is guaranteed to show exactly what saved model holds.
    """
    deck = ctx.deck
    latent_fit = get_growth_fit(latent, ctx)
    extra_log_variance = latent_fit["sig"] ** 2 * latent_fit["tau"] / 2

    report_quantiles = get_report_quantiles(deck)
    ci = (report_quantiles[0], report_quantiles[-1])

    projection = project_term_structure(
        latent_fit, p0=initial_guess, horizon_months=horizon_months, ci=ci, extra_log_variance=extra_log_variance
    )
    periods = bake_monthly_periods(projection, ci, horizon_months)

    path_segment = carrying_cost_prior_path(name)
    ctx.require_run().save_model(
        path_segment,
        {
            **config_fields,
            "latent": latent,
            "derived_extra_log_variance": extra_log_variance,
            "periods": periods,
        },
    )

    save_plot(
        ctx, "prior_periods_projection", f"model:{path_segment}",
        periods,
        ci,
        get_outer_band(deck),
        horizon_months,
        title=f"{name.replace('_', ' ').title()} — Uninformed Carrying-Cost Prior ({int(ci[0] * 100)}-{int(ci[1] * 100)}% Band)",
        ylabel="USD/year",
    )
    return {"model": path_segment, "plots": 1}


def build_insurance_prior_model(ctx: RunContext, horizon_months: int = 120) -> dict[str, Any]:
    """Builds carrying_costs.insurance_annual's own GUESS+GROWTH projection (REDESIGNED 2026-09-30:
    moved from a known-value shape to this one -- a real current premium isn't actually known truth
    data the way hoa_dues_annual's dues are, it's an ESTIMATE, so it needs the same
    point-in-time-uncertainty treatment maintenance_annual already has -- see
    _build_guess_plus_growth_model for the shared mechanism)."""
    deck = ctx.deck
    config = get_insurance_config(deck)
    return _build_guess_plus_growth_model(
        "insurance_annual",
        config["initial_guess_premium"],
        config["latent"],
        ctx,
        horizon_months,
        {"initial_guess_premium": config["initial_guess_premium"]},
    )


def build_maintenance_prior_model(ctx: RunContext, horizon_months: int = 120) -> dict[str, Any]:
    """Builds carrying_costs.maintenance_annual's own GUESS+GROWTH projection -- see
    _build_guess_plus_growth_model for the shared mechanism (insurance_annual uses the same one)."""
    deck = ctx.deck
    config = get_maintenance_config(deck)
    return _build_guess_plus_growth_model(
        "maintenance_annual",
        config["initial_guess_mean"],
        config["latent"],
        ctx,
        horizon_months,
        {"initial_guess_mean": config["initial_guess_mean"]},
    )


def build_special_assessment_prior_model(ctx: RunContext, horizon_months: int = 120) -> dict[str, Any]:
    """Builds carrying_costs.special_assessment's FREQUENCY x SIZE model (redesigned 2026-11-22 from
    the old p x lognormal-severity expected-value projection -- see the deck comment).

    Unlike the other carrying costs, saved model deliberately does NOT hold the standardized `periods`
    shape: a special assessment isn't a smooth cost with a confidence band, it's a count (Poisson)
    times a few discrete sizes, and it's excluded from every carrying-cost total. saved model holds the
    validated deck config plus `size_growth_multiplier`: the growth latent's MEDIAN path from 1.0,
    one value per month h = 0..horizon_months (all 1.0 for `latent: none`). Only the median is used,
    not the latent's band: the size uncertainty is already carried by the discrete size_scenarios,
    and the latent's own spread over a few years is small next to the gap between a minor and a
    major assessment. carrying_costs.compute_special_assessment turns this into each scenario's own
    count and cost distribution.

    model plot shows P(N = k) against horizon length (1..horizon_months/12 years), via the SAME
    models.carrying_cost_priors.special_assessment_count_probabilities the per-scenario model uses."""
    deck = ctx.deck
    config = get_special_assessment_config(deck)

    if config["latent"] == SPECIAL_ASSESSMENT_NO_GROWTH:
        size_growth_multiplier = [1.0] * (horizon_months + 1)
    else:
        projection = project_term_structure(get_growth_fit(config["latent"], ctx), p0=1.0, horizon_months=horizon_months)
        size_growth_multiplier = [float(m) for m in projection["median"]]

    path_segment = carrying_cost_prior_path("special_assessment")
    ctx.require_run().save_model(path_segment, {**config, "size_growth_multiplier": size_growth_multiplier})

    horizons = range(1, horizon_months // 12 + 1)
    count_table = pd.DataFrame(
        {
            years: special_assessment_count_probabilities(config["annual_rate"], years, config["k_max"])
            for years in horizons
        }
    ).T
    save_plot(
        ctx, "special_assessment_count", f"model:{path_segment}",
        count_table,
        config["k_max"],
        config["annual_rate"],
        title="Special Assessments — Number Over the Horizon, P(N = k)",
    )
    return {"model": path_segment, "plots": 1}


def build_all_carrying_cost_prior_models(
    ctx: RunContext, horizon_months: int | None = None
) -> dict[str, dict[str, Any]]:
    """Builds every carrying_costs prior: the five UNINFORMED entries (hoa_dues_annual/
    insurance_annual/maintenance_annual each now their own dedicated build_* function since their
    2026-09-29 redesign gave each a genuinely different shape -- see build_hoa_dues_prior_model/
    build_insurance_prior_model/build_maintenance_prior_model's own docstrings; special_assessment
    its own frequency x size model, see build_special_assessment_prior_model; utilities also
    uninformed, its own seasonal shape), and market_value's INFORMED build
    (see build_market_value_informed_model). See models.prior_store.INFORMED_CARRYING_COST_PRIORS for
    which is which. Returns {name: {"model": ..., "plots": <count>, ...}}. horizon_months defaults to the
    sweep's longest horizon (input_deck.get_build_horizon_months); each build_* below keeps 120 as its own
    default only for one-off calls."""
    deck = ctx.deck
    horizon_months = horizon_months if horizon_months is not None else get_build_horizon_months(deck)
    return {
        "hoa_dues_annual": build_hoa_dues_prior_model(ctx, horizon_months),
        "insurance_annual": build_insurance_prior_model(ctx, horizon_months),
        "maintenance_annual": build_maintenance_prior_model(ctx, horizon_months),
        "market_value": build_market_value_informed_model(ctx, horizon_months),
        "special_assessment": build_special_assessment_prior_model(ctx, horizon_months),
        "utilities": build_utilities_prior_model(ctx, horizon_months),
    }


def special_assessment_count_probabilities(annual_rate: float, horizon_years: float, k_max: int) -> pd.Series:
    """P(N = k) for k = 0..k_max, where N ~ Poisson(annual_rate x horizon_years) is the number of
    special assessments over the horizon.

    THE CUTOFF, IN PLAIN ENGLISH: only the outcomes 0, 1, ..., k_max are listed. The small chance of
    MORE than k_max assessments is not dropped -- it's FOLDED INTO the k_max entry, so the last entry
    means "k_max OR MORE" (P(N >= k_max)). That keeps the probabilities summing to exactly 1, at the
    cost of slightly understating the cost in those rare cases (e.g. 4 assessments get costed as 3).
    See special_assessment_folded_tail_probability for how big that folded-in chance is, which
    reporting.print_special_assessment_report warns about above run.warning_thresholds.special_assessment_tail.

    Shared by the per-scenario model (compute_special_assessment) and the build-time model plot
    (models.carrying_cost_priors.build_special_assessment_prior_model), so both always agree."""
    expected_count = annual_rate * horizon_years
    k = np.arange(k_max + 1)
    if expected_count == 0:
        probabilities = np.zeros(k_max + 1)
        probabilities[0] = 1.0
    else:
        probabilities = poisson.pmf(k, expected_count)
        probabilities[-1] = poisson.sf(k_max - 1, expected_count)  # P(N >= k_max): the fold-in
    return pd.Series(probabilities, index=pd.Index(k, name="k"), name="probability")


def special_assessment_folded_tail_probability(annual_rate: float, horizon_years: float, k_max: int) -> float:
    """P(N > k_max): the chance of MORE assessments than the model lists separately -- the amount
    folded into the k_max outcome (see special_assessment_count_probabilities)."""
    expected_count = annual_rate * horizon_years
    return 0.0 if expected_count == 0 else float(poisson.sf(k_max, expected_count))
