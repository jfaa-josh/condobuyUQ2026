"""The plot registry: every plot type the code can draw, and plotting ON DEMAND from saved data (user,
2026-11-30: runs draw nothing; the GUI's visualization page lists PLOT_TYPES, then the plot data the run
database holds for the chosen type, and draws it).

How it works: where a build step or a stage used to draw a PNG, it now calls
    save_plot(ctx, "<plot type>", owner, <the draw function's arguments, minus save_path>)
which binds the arguments to the registered draw function's own parameter names and stores them as one plot row
(store.RunHandle.save_plot). `render_plot(store, plot_id)` later calls that same draw function with the saved
arguments and a save_path in the workspace's plot cache -- the identical plot the run would have drawn.

Adding a plot type = writing a draw function (keyword arguments + save_path, returns the path) and one entry in
PLOT_TYPES. Draw functions are imported lazily (module path strings), so this module imports nothing heavy and
creates no import cycles.
"""

from __future__ import annotations

import importlib
import inspect
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from condobuyuq2026.context import RunContext
    from condobuyuq2026.store import Store


@dataclass(frozen=True)
class PlotType:
    """One drawable plot: `function` = "module:function" (lazy), what it shows, and what owns its data
    (model | buy | rent | run)."""

    function: str
    description: str
    owner_kind: str

    def draw_function(self) -> Callable[..., Any]:
        module, name = self.function.split(":")
        return getattr(importlib.import_module(module), name)


_FP = "condobuyuq2026.plotting.forecast_plots"
_RP = "condobuyuq2026.plotting.rental_plots"
_RS = "condobuyuq2026.plotting.result_plots"

PLOT_TYPES: dict[str, PlotType] = {
    # --- models (built once per run; owner "model:<name>") ---
    "forecast_term_structure": PlotType(f"{_FP}:plot_term_structure",
                                        "Founding forecast model: history + projected index level", "model"),
    "forecast_monthly_rate": PlotType(f"{_FP}:plot_monthly_rate",
                                      "Founding forecast model: projected annualized growth rate", "model"),
    "forecast_fit_check": PlotType(f"{_FP}:plot_fit_check",
                                   "Founding forecast model: every training point over the fitted distribution", "model"),
    "forecast_horizon_check": PlotType(f"{_FP}:plot_horizon_check",
                                       "Founding forecast model: projection vs what actually happened, per horizon",
                                       "model"),
    "derived_latent_model": PlotType(f"{_FP}:plot_derived_latent_model",
                                     "Derived latent: its founding components and the combined growth model", "model"),
    "prior_periods_stairstep": PlotType(f"{_FP}:plot_periods_stairstep",
                                        "Carrying-cost prior as a stair-step (HOA dues, market value)", "model"),
    "prior_periods_projection": PlotType(f"{_FP}:plot_periods_projection",
                                         "Carrying-cost prior projection (insurance, maintenance, utilities)", "model"),
    "special_assessment_count": PlotType(f"{_FP}:plot_special_assessment_count_by_horizon",
                                         "Special assessments: chance of k assessments by horizon", "model"),
    "utilities_year1_breakdown": PlotType(f"{_FP}:plot_utilities_year1_breakdown",
                                          "Utilities: year-1 cost by category, with occupied days and degree-days",
                                          "model"),
    "market_value_calibration": PlotType(f"{_FP}:plot_market_value_calibration",
                                         "Market value: Denver-to-Keystone calibration line through known values",
                                         "model"),
    "market_value_correction": PlotType(f"{_FP}:plot_market_value_correction_diagnostic",
                                        "Market value: naive proportional reference vs the calibrated stair-step",
                                        "model"),
    "rental_prior": PlotType(f"{_RP}:plot_rental_prior",
                             "Rental prior (occupancy or ADR): fitted per month vs each source", "model"),
    "manager_comparison": PlotType(f"{_RP}:plot_manager_comparison",
                                   "Rental managers: year-1 gross and the net you keep under each", "model"),
    # --- buy scenarios (owner "buy:<label>") ---
    "carrying_cost_projection": PlotType(f"{_RS}:draw_carrying_cost_projection",
                                         "Carrying cost over the horizon + final-year distribution", "buy"),
    "hoa_dues": PlotType(f"{_FP}:plot_periods_stairstep", "HOA dues per month over the horizon", "buy"),
    "property_tax": PlotType(f"{_RS}:draw_property_tax_distributions", "Property tax distribution by year", "buy"),
    "special_assessment_cost": PlotType(f"{_FP}:plot_special_assessment_cost",
                                        "Special assessments: total cost distribution over the horizon", "buy"),
    "total_carrying_costs": PlotType(f"{_RS}:draw_total_carrying_costs",
                                     "Total carrying costs per month (special assessments excluded)", "buy"),
    "monthly_projection": PlotType(f"{_RS}:draw_monthly_projection",
                                   "A monthly quantity over the horizon (rented nights, ADR, gross rent, lodging, lease)",
                                   "buy"),
    "net_rental_income": PlotType(f"{_RS}:draw_net_rental_income",
                                  "Net rental income per year: gross split into net + each deduction", "buy"),
    "tax_effects_by_year": PlotType(f"{_RS}:draw_tax_effects_by_year",
                                    "The condo's income-tax effect each year and at the sale", "buy"),
    "sale_proceeds": PlotType(f"{_RS}:draw_sale_proceeds", "Sale-price-to-net-equity waterfall", "buy"),
    "delta_w_distribution": PlotType(f"{_RS}:draw_delta_w_distribution",
                                     "Buy vs rent: the distribution of ΔW and P(buy beats rent)", "buy"),
    "delta_w_variance_breakdown": PlotType(f"{_RS}:draw_delta_w_variance_breakdown",
                                           "What drives the uncertainty in ΔW", "buy"),
    "delta_w_components": PlotType(f"{_RS}:draw_delta_w_components", "Expected wealth at the sale, buy vs rent", "buy"),
    "delta_w_difference_fund": PlotType(f"{_RS}:draw_delta_w_difference_fund",
                                        "Spending gap by source and the difference fund over time", "buy"),
    # --- rent cases (owner "rent:<label>") ---
    "portfolio": PlotType(f"{_RS}:draw_portfolio", "Rent branch: the invested portfolio and its taxes", "rent"),
    # --- the run (owner "run") ---
    "run_summary": PlotType(f"{_RS}:draw_run_summary", "P(buy beats rent) across every scenario", "run"),
}


def save_plot(ctx: RunContext, plot_type: str, owner: str, *args: Any, **kwargs: Any) -> None:
    """Stores one plot's data for the current run: args/kwargs are exactly what the registered draw function
    takes (save_path left out). Bound to the function's parameter names, so a call site converts from
    `draw(a, b, title=..., save_path=...)` to `save_plot(ctx, type, owner, a, b, title=...)` unchanged."""
    spec = PLOT_TYPES[plot_type]
    signature = inspect.signature(spec.draw_function())
    bound = signature.bind_partial(*args, **kwargs)
    if "save_path" in bound.arguments:
        raise TypeError(f"save_plot({plot_type!r}): don't pass save_path -- plots are drawn on demand")
    payload = dict(bound.arguments)
    title = str(payload.get("title") or plot_type).split("\n")[0]
    ctx.require_run().save_plot(plot_type, owner, title, payload)


def render_plot(store: Store, plot_id: int, out_dir: Path | None = None) -> Path:
    """Draws one saved plot (by plot_id) with its registered draw function; returns the image path (in the
    workspace's plot cache unless out_dir is given)."""
    row = store.load_plot(plot_id)
    spec = PLOT_TYPES[row["plot_type"]]
    if out_dir is None:
        out_dir = store.path.parent / "cache" / "plots"
    out_dir.mkdir(parents=True, exist_ok=True)
    save_path = out_dir / f"{plot_id}_{row['plot_type']}.png"
    spec.draw_function()(**row["payload"], save_path=save_path)
    return save_path
