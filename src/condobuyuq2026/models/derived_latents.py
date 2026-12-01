"""Derived latents: moment-matched OU fits of weighted mixes of the three founding forecast models.
"""

from __future__ import annotations

from typing import Any

import numpy as np

from condobuyuq2026.context import RunContext
from condobuyuq2026.input_deck import get_build_horizon_months
from condobuyuq2026.input_deck import get_derived_latents
from condobuyuq2026.models.fits import get_forecast_model_general
from condobuyuq2026.models.fits import get_forecast_model_home_price
from condobuyuq2026.models.fits import get_forecast_model_market
from condobuyuq2026.input_deck import get_outer_band
from condobuyuq2026.input_deck import get_report_quantiles
from condobuyuq2026.models.ou import project_monthly_rate
from condobuyuq2026.plotting.registry import save_plot


def fit_effective_ou(component_fits: dict[str, dict[str, float]], weights: dict[str, float]) -> dict[str, float]:
    """Moment-matches the three founding processes' OWN OU fits (see models.ou.fit_annual_ou) into
    a single "effective" OU fit for a derived latent's weighted blend -- so a derived latent's
    saved model is a MODEL (same {alpha, beta, i_inf, tau, sig, i0, phi_monthly} shape as
    general/home_price/market's own saved model), not a precomputed table of monthly distributions.
    This matters for the plan: other variables' growth propagation (still to build) calls
    project_term_structure/project_monthly_rate on a fit dict at whatever horizon/quantile it
    needs -- a fixed table would only ever answer the exact (horizon, quantile) pairs baked in when
    it was built, while a parametric fit answers any of them, exactly like a founding process's own.

    The blend combined_t = sum(w_k * component_k_t) is itself linear in each component's OU-modeled
    annual rate, so two of its moments are EXACT, not approximated:
    - i_inf_eff = sum(w_k * i_inf_k): a weighted sum of long-run means is exactly the long-run mean
      of the weighted sum.
    - i0_eff = sum(w_k * i0_k): same identity, at the starting point.

    tau/sig/phi/beta/alpha have no single exact closed form for a sum of OU processes with
    different taus (the sum isn't itself a plain OU process in general), so these five are
    recovered by matching the blend's actual variance curve at its two most informationally
    distinctive points, then reading an OU fit off that -- the same "back out phi/tau from two
    moments" style project_monthly_rate's own docstring already uses:
    - Initial slope: d/dh[Var(h)]|_(h=0) = sig^2 for a single OU process (immediate, from
      project_monthly_rate's var(h) formula). Assuming independent idiosyncratic components (no
      correlation term needed -- each w_k*component_k contributes its own variance),
      sig_eff^2 = sum(w_k^2 * sig_k^2) matches the blend's own initial slope exactly.
    - Asymptotic level: each component's own stationary/marginal variance is sig_k^2*tau_k/2 (see
      fit_annual_ou's docstring); the blend's is V_inf_eff = sum(w_k^2 * sig_k^2*tau_k/2) by the
      same independence assumption (deliberately excluding each entry's own idiosyncratic share --
      it has no natural real-unit scale here, consistent with build_derived_latent_model's plot
      already treating the blend as real-unit, not standardized).
    - Solving var(h) = sig_eff^2*(tau_eff/2)*(1 - phi_eff^(2h)) for tau_eff against both matched
      points gives tau_eff = 2*V_inf_eff / sig_eff^2, then phi_eff = exp(-1/tau_eff),
      beta_eff = phi_eff^12, alpha_eff = i_inf_eff*(1 - beta_eff) (backed out purely for interface
      completeness -- project_monthly_rate/project_term_structure only ever read i_inf/tau/sig/i0/
      phi_monthly, never alpha/beta directly).

    Returns a fit dict in exactly fit_annual_ou's own shape, usable everywhere a founding process's
    fit is (project_term_structure, project_monthly_rate, save_fit/load_fit).
    """
    i_inf_eff = sum(weights[key] * component_fits[key]["i_inf"] for key in weights)
    i0_eff = sum(weights[key] * component_fits[key]["i0"] for key in weights)
    sig_sq_eff = sum(weights[key] ** 2 * component_fits[key]["sig"] ** 2 for key in weights)
    v_inf_eff = sum(
        weights[key] ** 2 * component_fits[key]["sig"] ** 2 * component_fits[key]["tau"] / 2 for key in weights
    )
    tau_eff = 2 * v_inf_eff / sig_sq_eff
    sig_eff = np.sqrt(sig_sq_eff)
    phi_eff = np.exp(-1 / tau_eff)
    beta_eff = phi_eff**12
    alpha_eff = i_inf_eff * (1 - beta_eff)
    return {
        "alpha": alpha_eff,
        "beta": beta_eff,
        "i_inf": i_inf_eff,
        "tau": tau_eff,
        "sig": sig_eff,
        "i0": i0_eff,
        "phi_monthly": phi_eff,
    }


def build_derived_latent_model(
    name: str, ctx: RunContext, horizon_months: int = 120
) -> dict[str, Any]:
    """Builds one derived_latents entry's model: moment-matches the three fitted forecast_models'
    (general/home_price/market) OWN OU fits into a single effective OU fit (see fit_effective_ou)
    for that entry's weights (input_deck.get_derived_latents), then saves that fit -- a MODEL, in
    the same {alpha, beta, i_inf, tau, sig, i0, phi_monthly} shape as any founding process's own
    saved model -- rather than a table of precomputed monthly distributions. Other variables'
    propagation (still to build) can then call project_term_structure/project_monthly_rate on it
    directly, at whatever horizon/quantile they need, exactly like a founding process's fit.

    Saves the fit as model "derived_variables/<name>" in the run database (same keys and float values the old
    saved model held) and the data for a sanity-check plot ("derived_latent_model"): each component's own REAL-UNIT
    monthly-rate curve (models.ou.project_monthly_rate, unweighted -- the same curve as that
    component's own forecast_monthly_rate plot) at an alpha proportional to its weight for this entry (a
    0-weight component is invisible; a high-weight one is prominent), superimposed with the
    effective fit's own projection as a fully-opaque thick black line -- see
    plotting.forecast_plots.plot_derived_latent_model. Components won't necessarily "line up" with
    each other or the combined line (they're different real quantities, only linearly blended for
    comparison) -- that's expected, not a bug.

    Returns {"model": <model name>, "plots": [plot types saved]}.
    """
    deck = ctx.deck
    weights = get_derived_latents(deck)[name]
    component_fits = {
        "market": get_forecast_model_market(ctx),
        "home_price": get_forecast_model_home_price(ctx),
        "general": get_forecast_model_general(ctx),
    }

    report_quantiles = get_report_quantiles(deck)
    ci = (report_quantiles[0], report_quantiles[-1])
    outer_ci = get_outer_band(deck)  # run.outer_band: the wide reference band every plot shows

    effective_fit = fit_effective_ou(component_fits, weights)

    component_projections = {key: project_monthly_rate(fit, horizon_months, ci) for key, fit in component_fits.items()}
    combined_projection = project_monthly_rate(effective_fit, horizon_months, ci)
    combined_outer_projection = project_monthly_rate(effective_fit, horizon_months, outer_ci)

    model = f"derived_variables/{name}"
    ctx.require_run().save_model(model, {key: float(value) for key, value in effective_fit.items()})

    save_plot(
        ctx, "derived_latent_model", f"model:{model}",
        component_projections,
        weights,
        combined_projection,
        combined_outer_projection,
        title=f"{name} — derived latent model ({int(ci[0] * 100)}-{int(ci[1] * 100)}% band)",
        outer_band=outer_ci,
    )
    return {"model": model, "plots": ["derived_latent_model"]}


def build_all_derived_latent_models(
    ctx: RunContext, horizon_months: int | None = None
) -> dict[str, dict[str, Any]]:
    """Calls build_derived_latent_model for every entry in derived_latents. Returns {name:
    {"model": ..., "plots": [...]}}. horizon_months defaults to the sweep's longest horizon
    (input_deck.get_build_horizon_months)."""
    deck = ctx.deck
    horizon_months = horizon_months if horizon_months is not None else get_build_horizon_months(deck)
    names = get_derived_latents(deck)
    return {name: build_derived_latent_model(name, ctx, horizon_months) for name in names}
