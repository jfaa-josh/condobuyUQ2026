"""Where each carrying-cost prior lives in the run's model snapshot (one name scheme for the read and write
sides) and the loaders that read them back.
"""

from __future__ import annotations

from typing import Any


from condobuyuq2026.context import RunContext


# Which carrying_cost_prior entries are "informed" (checked against REAL historical data for that
# specific variable, not just a pure growth/derived-latent extrapolation -- see
# models.market_value.build_market_value_informed_model) vs "uninformed" (everything else: a
# hand-elicited level scaled by a growth latent, no variable-specific real data behind it).
INFORMED_CARRYING_COST_PRIORS = frozenset({"market_value"})


def carrying_cost_prior_path(name: str) -> str:
    """The model name carrying_cost_priors/<category>/<name> (in the run's model snapshot) -- category is "informed" or "uninformed" (see
    INFORMED_CARRYING_COST_PRIORS). Single source of truth for this path scheme, shared between the
    read side here (_load_carrying_cost_prior_fit) and the write side (models.carrying_cost_priors's own
    build_* functions) so they can never drift apart."""
    category = "informed" if name in INFORMED_CARRYING_COST_PRIORS else "uninformed"
    return f"carrying_cost_priors/{category}/{name}"


def load_carrying_cost_prior_fit(name: str, ctx: RunContext) -> dict[str, Any]:
    """Public wrapper around _load_carrying_cost_prior_fit -- for a caller (e.g. results.py's own
    per-scenario plots) that needs one of the six carrying_cost_priors' saved `periods`/config
    directly, not just this module's own per-scenario Series/DataFrame projection of them."""
    return _load_carrying_cost_prior_fit(name, ctx)


def load_market_value_change_magnitude(ctx: RunContext) -> dict[str, Any]:
    """Public wrapper around load_carrying_cost_prior_fit("market_value", ctx) -- kept as its own named
    function since market_value's own callers (project_market_value_schedule's own docstring,
    results.py) read more naturally this way than the generic name."""
    return load_carrying_cost_prior_fit("market_value", ctx)


def _load_carrying_cost_prior_fit(name: str, ctx: RunContext) -> dict[str, Any]:
    """Loads carrying-cost prior `name` from the current run's model snapshot, under its model name
    carrying_cost_prior_path(name) (models.carrying_cost_priors's build_* functions save it) -- a plain resolved-config
    dict, not an OU fit itself (no new fitting happens when these are built -- see those functions' own
    docstrings), so this doesn't reuse models.fits._load_checked_fit's OU-key validation."""
    return ctx.require_run().load_model(carrying_cost_prior_path(name))
