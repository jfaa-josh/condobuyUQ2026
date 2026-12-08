"""The rental-manager comparison model: year-1 gross and net under each rental_operations.managers fee option
(the one model that runs a stage: rental_operations.compute_rental_operations for a 1-year horizon).
"""

from __future__ import annotations

from typing import Any


from condobuyuq2026.context import RunContext
from condobuyuq2026.input_deck import MONTH_KEYS
from condobuyuq2026.models.rental_priors import cpi_restatement_factors
from condobuyuq2026.models.rental_priors import fit_rental_priors
from condobuyuq2026.input_deck import get_outer_band
from condobuyuq2026.input_deck import get_personal_use_plans
from condobuyuq2026.input_deck import get_rental_operations_sources
from condobuyuq2026.input_deck import get_report_quantiles
from condobuyuq2026.input_deck import get_rental_managers
from condobuyuq2026.models.rental_priors import rentable_nights_by_month
from condobuyuq2026.plotting.registry import save_plot
from condobuyuq2026.rental_operations import compute_rental_operations


def _source_year1_gross(source: dict[str, Any], fitted: dict[str, Any] | None, factor: float,
                        rentable: dict[str, float]) -> float:
    """One source's own year-1 gross rent under YOUR personal use: sum over months of its occupancy x the
    nights you leave available x its ADR (closing-date dollars, no growth). Included sources use their
    fitted observation (annual ones spread by season); an excluded annual source uses its flat annual
    occupancy and ADR (no seasonal spread)."""
    if fitted is not None:
        months = fitted["months"]
    elif source["resolution"] == "monthly":
        months = {m: {"occupancy": v["occupancy"], "adr": v["adr"] * factor if v["adr"] is not None else None}
                  for m, v in source["months"].items()}
    else:
        adr = source["adr"] * factor if source["adr"] is not None else None
        months = {m: {"occupancy": source["occupancy"], "adr": adr} for m in MONTH_KEYS}
    return sum(v["occupancy"] * rentable[m] * v["adr"] for m, v in months.items() if v["adr"] is not None)


def build_manager_comparison(ctx: RunContext) -> dict[str, Any]:
    """Compares the rental_operations.managers fee options (user, 2026-11-30: "the 25% manager's projection
    vs Vail's real year at its 50/50 split"). Needs the rental priors (build_rental_operations_prior_models) and
    the `adr` derived latent in the run. Saves model "rental_operations_priors/manager_comparison" and its plot
    data ("manager_comparison"):
      - year-1 gross rent from the FITTED prior (all included sources; rental_operations.compute_rental_
        operations for a 1-year horizon, so the same numbers a scenario's year 1 shows) and each manager's
        net = gross x that manager's keep fraction;
      - each source ON ITS OWN (its own occupancy and ADR, your personal use, closing-date $, no growth) and
        what it nets under every manager; a source tagged `manager:` is highlighted under that manager;
      - break-even: manager B nets more than manager A whenever B's gross >= keep_A / keep_B x A's gross.
    Returns {"model", "plots", "managers": [{name, keep_fraction, net_mean}], "gross_mean"}."""
    deck = ctx.deck
    managers = get_rental_managers(deck)
    sources = get_rental_operations_sources(deck)
    factors, _ = cpi_restatement_factors({s["year"] for s in sources}, ctx)
    fitted = {o["label"]: o for o in fit_rental_priors(ctx)["observations"]}
    plan = get_personal_use_plans(deck)[0]["name"]  # deck-wide figure: the first personal_use plan
    rentable = rentable_nights_by_month(ctx, plan)

    year_1 = compute_rental_operations(
        {"horizon_months": 12, "rental_manager": managers[0]["name"], "personal_use_plan": plan}, ctx
    )["annual"].loc[1]
    bands = ("median", "lo", "hi", "lo_outer", "hi_outer")
    pooled_gross = {"mean": float(year_1["gross_mean"]), **{b: float(year_1[f"gross_{b}"]) for b in bands}}
    source_rows = []
    for index, source in enumerate(sources):
        gross = _source_year1_gross(source, fitted.get(source["label"]) if source["include"] else None,
                                    factors[source["year"]], rentable)
        source_rows.append({
            "label": source["label"], "index": index, "include": source["include"], "kind": source["kind"],
            "year": source["year"], "manager": source["manager"], "gross": gross,
            "net_by_manager": {m["name"]: gross * m["keep_fraction"] for m in managers},
        })
    break_even = [
        {"manager": b["name"], "versus": a["name"],
         "gross_ratio_needed": a["keep_fraction"] / b["keep_fraction"]}
        for a in managers for b in managers if a is not b and b["keep_fraction"] > a["keep_fraction"]
    ]
    payload: dict[str, Any] = {
        "what": ("Year-1 rental income under each rental_operations.managers fee option. Fitted: the prior from "
                 "all included sources (same as a scenario's year 1, incl. a year of ADR growth). Sources: each "
                 "one on its own, under your personal use, closing-date dollars, no growth."),
        "caveat": ("The model uses ONE occupancy/ADR prior for every manager: only fees and the loan class change "
                   "with the manager. A source tagged with a manager shows what THAT manager's own numbers imply."),
        "personal_use_plan": plan,
        "managers": [{**m, "net_mean": pooled_gross["mean"] * m["keep_fraction"],
                      "net_bands": {b: pooled_gross[b] * m["keep_fraction"] for b in bands}} for m in managers],
        "fitted_gross_year1": pooled_gross,
        "sources": source_rows,
        "break_even": break_even,
        "ci": [get_report_quantiles(deck)[0], get_report_quantiles(deck)[-1]],
        "outer_band": list(get_outer_band(deck)),
    }
    name = "rental_operations_priors/manager_comparison"
    ctx.require_run().save_model(name, payload)
    save_plot(ctx, "manager_comparison", f"model:{name}", payload)
    return {"model": name, "plots": 1, "gross_mean": pooled_gross["mean"],
            "managers": [{"name": m["name"], "keep_fraction": m["keep_fraction"], "net_mean": m["net_mean"]}
                         for m in payload["managers"]],
            "break_even": break_even}
