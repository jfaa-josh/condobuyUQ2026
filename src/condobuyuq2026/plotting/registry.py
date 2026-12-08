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
    (model | buy | rent | run). `title` and `question` are how the GUI's Results page lists it (plain words; the
    question is one of QUESTIONS)."""

    function: str
    description: str
    owner_kind: str
    title: str
    question: str

    def draw_function(self) -> Callable[..., Any]:
        module, name = self.function.split(":")
        return getattr(importlib.import_module(module), name)


_FP = "condobuyuq2026.plotting.forecast_plots"
_RP = "condobuyuq2026.plotting.rental_plots"
_RS = "condobuyuq2026.plotting.result_plots"

# What the Results page's plots answer, in the order it lists them.
QUESTIONS = ("Should I buy?", "Costs", "Rental income", "Taxes and the sale", "Model checks")
_BUY, _COSTS, _INCOME, _TAXES, _CHECKS = QUESTIONS

# In the order the Results page lists them within each question.
PLOT_TYPES: dict[str, PlotType] = {
    # --- Should I buy? ---
    "delta_w_distribution": PlotType(
        f"{_RS}:draw_delta_w_distribution",
        "Every likely gain or loss from buying instead of the other side, and the chance that buying wins", "buy",
        title="How much better or worse buying turns out", question=_BUY),
    "run_summary": PlotType(
        f"{_RS}:draw_run_summary",
        "The chance that buying wins, for every comparison in the run", "run",
        title="Chance that buying wins, every comparison", question=_BUY),
    "delta_w_components": PlotType(
        f"{_RS}:draw_delta_w_components",
        "What you own at the sale on each side, on average", "buy",
        title="Where your wealth ends up: buying and the other side", question=_BUY),
    "delta_w_variance_breakdown": PlotType(
        f"{_RS}:draw_delta_w_variance_breakdown",
        "Which unknowns move the gain or loss the most", "buy",
        title="What makes the answer uncertain", question=_BUY),
    "delta_w_difference_fund": PlotType(
        f"{_RS}:draw_delta_w_difference_fund",
        "How much more one side spends each month, and the investment fund that gap feeds", "buy",
        title="The monthly spending gap, and what it grows to", question=_BUY),
    "portfolio": PlotType(
        f"{_RS}:draw_portfolio",
        "The invested portfolio if you rent, and its taxes", "rent",
        title="If you don't buy: your investments", question=_BUY),
    # --- Costs ---
    "total_carrying_costs": PlotType(
        f"{_RS}:draw_total_carrying_costs",
        "Every ongoing cost, per month (special assessments left out)", "buy",
        title="All ongoing costs", question=_COSTS),
    "carrying_cost_projection": PlotType(
        f"{_RS}:draw_carrying_cost_projection",
        "One cost over the years, and its range in the final year", "buy",
        title="Insurance, maintenance and utilities", question=_COSTS),
    "hoa_dues": PlotType(
        f"{_FP}:plot_periods_stairstep",
        "HOA dues per month over the years", "buy",
        title="HOA dues", question=_COSTS),
    "property_tax": PlotType(
        f"{_RS}:draw_property_tax_distributions",
        "The range of property tax in each year", "buy",
        title="Property tax", question=_COSTS),
    "special_assessment_cost": PlotType(
        f"{_FP}:plot_special_assessment_cost",
        "The range of what special assessments add up to over the years", "buy",
        title="Special assessments: total cost", question=_COSTS),
    "special_assessment_count": PlotType(
        f"{_FP}:plot_special_assessment_count_by_horizon",
        "The chance of each number of assessments, by years owned", "model",
        title="Special assessments: how many", question=_COSTS),
    "utilities_year1_breakdown": PlotType(
        f"{_FP}:plot_utilities_year1_breakdown",
        "The first year's utilities by type, with occupied days and cold weather", "model",
        title="Utilities in year 1", question=_COSTS),
    # --- Rental income ---
    "net_rental_income": PlotType(
        f"{_RS}:draw_net_rental_income",
        "Rent each year, split into what you keep and each deduction", "buy",
        title="Rental income and what's taken out of it", question=_INCOME),
    "monthly_projection": PlotType(
        f"{_RS}:draw_monthly_projection",
        "One monthly amount over the years: rented nights, nightly rate, rent, other lodging or your lease", "buy",
        title="Month by month: nights, rates, rent, lodging", question=_INCOME),
    "rental_prior": PlotType(
        f"{_RP}:plot_rental_prior",
        "Occupancy or nightly rate each month: the fit against each of your data sources", "model",
        title="The rental fit against your data", question=_INCOME),
    "manager_comparison": PlotType(
        f"{_RP}:plot_manager_comparison",
        "The first year's rent, and what you keep of it, under each manager", "model",
        title="What you keep under each manager", question=_INCOME),
    # --- Taxes and the sale ---
    "tax_effects_by_year": PlotType(
        f"{_RS}:draw_tax_effects_by_year",
        "How owning the property changes your income tax each year and at the sale", "buy",
        title="The property's effect on your taxes", question=_TAXES),
    "sale_proceeds": PlotType(
        f"{_RS}:draw_sale_proceeds",
        "The sale price, then everything taken out of it", "buy",
        title="From sale price to what you keep", question=_TAXES),
    # --- Model checks ---
    "forecast_fit_check": PlotType(
        f"{_FP}:plot_fit_check",
        "Every past data point over the fitted distribution", "model",
        title="Forecast against its own history", question=_CHECKS),
    "forecast_horizon_check": PlotType(
        f"{_FP}:plot_horizon_check",
        "What the forecast would have said in the past, against what happened", "model",
        title="Past forecasts against what happened", question=_CHECKS),
    "forecast_term_structure": PlotType(
        f"{_FP}:plot_term_structure",
        "The history and the forecast that follows it", "model",
        title="Forecast level", question=_CHECKS),
    "forecast_monthly_rate": PlotType(
        f"{_FP}:plot_monthly_rate",
        "The forecast's yearly growth rate, month by month", "model",
        title="Forecast growth rate", question=_CHECKS),
    "derived_latent_model": PlotType(
        f"{_FP}:plot_derived_latent_model",
        "A cost's growth, built from the forecasts that drive it", "model",
        title="What drives each cost", question=_CHECKS),
    "prior_periods_projection": PlotType(
        f"{_FP}:plot_periods_projection",
        "The insurance, maintenance or utilities model, before it's used in a comparison", "model",
        title="Insurance, maintenance and utilities models", question=_CHECKS),
    "prior_periods_stairstep": PlotType(
        f"{_FP}:plot_periods_stairstep",
        "The HOA dues or assessor's value model, which moves in steps", "model",
        title="HOA dues and assessor's value models", question=_CHECKS),
    "market_value_calibration": PlotType(
        f"{_FP}:plot_market_value_calibration",
        "How the area's home prices were fitted to this property's known values", "model",
        title="Assessor's value: the fit to this property", question=_CHECKS),
    "market_value_correction": PlotType(
        f"{_FP}:plot_market_value_correction_diagnostic",
        "The assessor's value with and without that fit", "model",
        title="Assessor's value: before and after the fit", question=_CHECKS),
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
