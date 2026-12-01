"""Loading the OU growth fits the run uses (founding forecast models and derived latents) from the current run's
model snapshot, plus copying the founding fits into a run at its start.
"""

from __future__ import annotations



from condobuyuq2026.context import RunContext
from condobuyuq2026.input_deck import DERIVED_LATENT_COMPONENTS
from condobuyuq2026.input_deck import get_forecast_model_name
from condobuyuq2026.models.ou import load_fit


_OU_FIT_KEYS = frozenset({"alpha", "beta", "i_inf", "tau", "sig", "i0", "phi_monthly"})


def snapshot_forecast_model_fits(ctx: RunContext) -> list[str]:
    """Copies each forecast_models entry's founding fit -- <workspace>/models/<model_name>/fit.json, written by
    its run/manual/build_*.py script (live API data) -- into the current run's model snapshot, so the run is
    self-contained and every later read comes from the run. Returns the model names copied."""
    names = []
    for name in DERIVED_LATENT_COMPONENTS:
        model_name = get_forecast_model_name(name, ctx.deck)
        path = ctx.workspace.model_dir(model_name) / "fit.json"
        if not path.exists() or path.stat().st_size == 0:
            raise FileNotFoundError(
                f"forecast_models.{name} names model {model_name!r}, but {path} doesn't exist or is empty -- run its "
                "build script (run/manual/build_general_price_model.py, build_co_home_price_model.py or "
                "build_market_model.py) first."
            )
        ctx.require_run().save_model(model_name, load_fit(path))
        names.append(model_name)
    return names


def _load_checked_fit(model_name: str, ctx: RunContext) -> dict[str, float]:
    """Loads OU fit `model_name` from the current run's model snapshot (store.RunHandle.load_model: a founding
    fit copied in at run start by snapshot_forecast_model_fits, or a derived latent built this run) and checks
    it's well-formed enough to use as a process: it has every key fit_annual_ou produces, and phi_monthly is a
    valid AR(1) persistence (0 < phi < 1 -- outside that range the fit isn't a proper mean-reverting process;
    see models.ou.fit_annual_ou).
    """
    fit = ctx.require_run().load_model(model_name)
    missing = _OU_FIT_KEYS - fit.keys()
    if missing:
        raise ValueError(f"Fit for model {model_name!r} is missing keys: {sorted(missing)}.")
    if not (0 < fit["phi_monthly"] < 1):
        raise ValueError(
            f"Fit for model {model_name!r} has phi_monthly={fit['phi_monthly']!r}, outside (0, 1) -- "
            "not a valid mean-reverting process."
        )
    return fit


def get_fitted_forecast_model(name: str, ctx: RunContext) -> dict[str, float]:
    """Resolves forecast_models.<name> -- an entry that just names a model fit (model_name) rather
    than holding hand-elicited distribution parameters inline (no `kind` at all -- see the deck's
    schema reference) -- to its checked, loaded fit (see _load_checked_fit). Callers use the fit
    as-is (e.g. via models.ou.project_term_structure/project_monthly_rate, or
    fit["phi_monthly"] directly) -- no conversion into some other shape needed.
    """
    deck = ctx.deck
    return _load_checked_fit(deck["forecast_models"][name]["model_name"], ctx)


def get_forecast_model_general(ctx: RunContext) -> dict[str, float]:
    """Resolves forecast_models.general -- see get_fitted_forecast_model. Fit built by
    run/manual/build_general_price_model.py."""
    return get_fitted_forecast_model("general", ctx)


def get_forecast_model_home_price(ctx: RunContext) -> dict[str, float]:
    """Resolves forecast_models.home_price -- see get_fitted_forecast_model. Fit built by
    run/manual/build_co_home_price_model.py."""
    return get_fitted_forecast_model("home_price", ctx)


def get_forecast_model_market(ctx: RunContext) -> dict[str, float]:
    """Resolves forecast_models.market -- see get_fitted_forecast_model. Fit built by
    run/manual/build_market_model.py."""
    return get_fitted_forecast_model("market", ctx)


def get_derived_latent_fit(name: str, ctx: RunContext) -> dict[str, float]:
    """Resolves derived_latents.<name>'s own BUILT fit (model "derived_variables/<name>" in the run --
    see models.derived_latents.build_derived_latent_model) to its checked, loaded fit (see
    _load_checked_fit -- the same validation get_fitted_forecast_model uses for forecast_models, at
    a different path). name must be an actual derived_latents entry (construction_cost/insurance/
    maintenance/adr/utilities) -- for a `growth.latent` that might instead name one of the three
    FOUNDING processes (general/home_price/market, e.g. carrying_costs.property_tax.market_value's
    own growth), use get_growth_fit instead, which dispatches to whichever this actually is."""
    return _load_checked_fit(f"derived_variables/{name}", ctx)


def get_growth_fit(name: str, ctx: RunContext) -> dict[str, float]:
    """Resolves a `growth.latent` reference to its fitted OU model, whichever kind of process it
    names: one of the three FOUNDING processes (DERIVED_LATENT_COMPONENTS: general/home_price/
    market -- e.g. carrying_costs.property_tax.market_value's own growth, via
    get_fitted_forecast_model) or a derived_latents entry (construction_cost/insurance/maintenance/
    adr/utilities -- e.g. hoa_dues_annual's, via get_derived_latent_fit). Prefer this over calling
    either directly when the caller doesn't already know which kind a given `growth.latent` name is
    -- every models.carrying_cost_priors.build_* carrying-cost-prior function does."""
    if name in DERIVED_LATENT_COMPONENTS:
        return get_fitted_forecast_model(name, ctx)
    return get_derived_latent_fit(name, ctx)
