"""The stage registry: every build stage (S2-S4, once per run) and case stage (S6, once per buy scenario or rent
case) declared in one place, with what it needs. The runner (pipeline.run) orders them from `needs` -- nothing is
ordered by hand -- and stores each one's output in the run database.

A CASE is one buy scenario or one rent case. Its `data` dict is what the compute functions read: for a buy scenario
it is the scenario dict itself, and each stage's result is stored on it under the stage's name (the compute
functions read e.g. scenario["financing"]); a rent case's results go in `results`. A buy case links to its rent
case (`rent`), whose results ΔW reads.

Stage result shapes are the compute functions' own dicts (documented in each one's docstring); `exclude` names
top-level keys that are objects rather than data and aren't stored (each is rebuilt where needed).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from condobuyuq2026.acquisition import compute_acquisition_costs
from condobuyuq2026.capital_markets import compute_capital_markets
from condobuyuq2026.carrying_costs import compute_carrying_costs
from condobuyuq2026.classification import compute_occupancy_classification
from condobuyuq2026.context import RunContext
from condobuyuq2026.delta_w import compute_delta_w
from condobuyuq2026.exit import compute_exit
from condobuyuq2026.financing import compute_financing
from condobuyuq2026.input_deck import get_build_horizon_months, get_comparison, get_warning_thresholds, rental_enabled
from condobuyuq2026.models.carrying_cost_priors import build_all_carrying_cost_prior_models
from condobuyuq2026.models.derived_latents import build_all_derived_latent_models
from condobuyuq2026.models.fits import snapshot_forecast_model_fits
from condobuyuq2026.models.forecast_checks import build_all_forecast_model_checks
from condobuyuq2026.models.manager_comparison import build_manager_comparison
from condobuyuq2026.models.rental_priors import build_rental_operations_prior_models
from condobuyuq2026.personal_use import compute_personal_use
from condobuyuq2026.rent_reference import compute_rent_reference
from condobuyuq2026.rental_operations import compute_rental_operations
from condobuyuq2026.reporting import (
    print_acquisition_report,
    print_capital_markets_report,
    print_carrying_cost_prior_build_report,
    print_carrying_costs_report,
    print_classification_report,
    print_delta_w_report,
    print_derived_latent_build_report,
    print_exit_report,
    print_financing_report,
    print_forecast_model_check_report,
    print_manager_comparison_report,
    print_personal_use_report,
    print_rent_reference_report,
    print_rental_operations_prior_build_report,
    print_rental_operations_report,
    print_renter_taxes_report,
    print_special_assessment_report,
    print_taxes_report,
)
from condobuyuq2026.results import (
    save_capital_markets_result_plots,
    save_carrying_cost_result_plots,
    save_delta_w_result_plots,
    save_exit_result_plots,
    save_personal_use_result_plots,
    save_rent_reference_result_plots,
    save_rental_operations_result_plots,
    save_tax_result_plots,
)
from condobuyuq2026.taxes import compute_owner_taxes, compute_renter_taxes

# ---------------------------------------------------------------------------------------------------
# Stage types
# ---------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class BuildStage:
    """A once-per-run model build (S2-S4). `build(ctx)` saves its models and plot data in the run and returns a
    summary for `report`."""

    name: str
    needs: tuple[str, ...]
    build: Callable[[RunContext], Any]
    report: Callable[[Any], None] | None = None
    description: str = ""
    section: str = ""  # the input section it belongs to (its id): where the GUI's Developer page offers it
    # Built once per closing date (its models depend on the closing date: month 0, closing-date dollars), under a
    # model prefix when the run compares several (pipeline.run); else once per run.
    per_closing: bool = False
    # Whether it applies to these inputs (deck -> bool; None = always). A skipped stage saves nothing.
    enabled: Callable[[dict[str, Any]], bool] | None = None

    def applies(self, deck: dict[str, Any]) -> bool:
        return self.enabled is None or self.enabled(deck)


@dataclass
class Case:
    """One buy scenario ("buy") or rent case ("rent"), keyed by its readable label (results.scenario_label /
    reference_label)."""

    kind: str
    key: str
    data: dict[str, Any]
    results: dict[str, Any] = field(default_factory=dict)
    rent: Case | None = None
    reference_id: int | None = None


@dataclass(frozen=True)
class CaseStage:
    """A per-case stage (S6). `needs` names same-case stages, or "rent:<stage>" for the linked rent case's.
    `compute(case, ctx)` returns the result; the runner stores it, then calls `report` and `plots` (which saves
    plot data and returns how many)."""

    name: str
    case_kind: str
    needs: tuple[str, ...]
    compute: Callable[[Case, RunContext], Any]
    report: Callable[[Case, Any, RunContext], None] | None = None
    plots: Callable[[Case, Any, RunContext], int] | None = None
    plots_label: str = ""
    exclude: tuple[str, ...] = ()
    description: str = ""
    section: str = ""  # the input section it belongs to (its id): where the GUI's Developer page offers it
    enabled: Callable[[dict[str, Any]], bool] | None = None  # as BuildStage.enabled

    def applies(self, deck: dict[str, Any]) -> bool:
        return self.enabled is None or self.enabled(deck)


# ---------------------------------------------------------------------------------------------------
# The registry
# ---------------------------------------------------------------------------------------------------

BUILD_STAGES: tuple[BuildStage, ...] = (
    BuildStage("forecast_fits", (), snapshot_forecast_model_fits,
               description="Copy the three founding forecast fits (written by run/manual scripts) into the run", section="forecast_models"),
    BuildStage("forecast_checks", ("forecast_fits",), build_all_forecast_model_checks,
               report=print_forecast_model_check_report,
               description="Check each founding forecast model against its own data", section="forecast_models"),
    BuildStage("derived_latents", ("forecast_fits",),
               lambda ctx: build_all_derived_latent_models(ctx, get_build_horizon_months(ctx.deck)),
               report=print_derived_latent_build_report,
               description="Weighted mixes of the founding processes", section="derived_latents"),
    BuildStage("rental_priors", (), build_rental_operations_prior_models,
               report=print_rental_operations_prior_build_report,
               description="Occupancy and ADR priors from the rental sources", section="rental_operations",
               per_closing=True, enabled=rental_enabled),
    BuildStage("manager_comparison", ("rental_priors", "derived_latents"), build_manager_comparison,
               report=print_manager_comparison_report,
               description="Year-1 gross and net under each rental manager", section="rental_operations",
               per_closing=True, enabled=rental_enabled),
    BuildStage("carrying_cost_priors", ("forecast_fits", "derived_latents", "rental_priors"),
               lambda ctx: build_all_carrying_cost_prior_models(ctx, get_build_horizon_months(ctx.deck)),
               report=print_carrying_cost_prior_build_report,
               description="HOA, insurance, maintenance, special assessments, market value, utilities", section="carrying_costs",
               per_closing=True),
)


def _carrying_costs_report(case: Case, result: Any, ctx: RunContext) -> None:
    print_carrying_costs_report(result)
    print_special_assessment_report(result["special_assessment"],
                                    get_warning_thresholds(ctx.deck)["special_assessment_tail"])


CASE_STAGES: tuple[CaseStage, ...] = (
    # --- rent cases (each run once, before the first buy scenario that uses it) ---
    CaseStage("rent_reference", "rent", (), lambda c, ctx: compute_rent_reference(c.data, ctx),
              report=lambda c, r, ctx: print_rent_reference_report(r),
              plots=lambda c, r, ctx: save_rent_reference_result_plots(c.reference_id or 0, c.data, r, ctx),
              plots_label="rent_reference", description="The lease cost, when the other side rents", section="rent_reference",
              enabled=lambda deck: get_comparison(deck) == "rent_and_invest"),
    CaseStage("capital_markets", "rent", (), lambda c, ctx: compute_capital_markets(c.data, ctx),
              report=lambda c, r, ctx: print_capital_markets_report(r),
              plots=lambda c, r, ctx: save_capital_markets_result_plots(c.reference_id or 0, c.data, r, ctx),
              plots_label="capital_markets", description="The other side's invested portfolio", section="capital_markets"),
    CaseStage("taxes", "rent", ("capital_markets",), lambda c, ctx: compute_renter_taxes(c.results["capital_markets"]),
              report=lambda c, r, ctx: print_renter_taxes_report(r), description="The portfolio's taxes", section="taxes"),
    # --- buy scenarios ---
    CaseStage("acquisition", "buy", (), lambda c, ctx: compute_acquisition_costs(c.data, ctx),
              report=lambda c, r, ctx: print_acquisition_report(c.data, r),
              description="Closing costs, cash outlay, loan amount", section="acquisition"),
    CaseStage("classification", "buy", (), lambda c, ctx: compute_occupancy_classification(c.data, ctx),
              report=lambda c, r, ctx: print_classification_report(r),
              description="Loan occupancy class and tax use class", section="personal_use"),
    CaseStage("financing", "buy", ("acquisition", "classification"), lambda c, ctx: compute_financing(c.data, ctx),
              report=lambda c, r, ctx: print_financing_report(r), description="Mortgage rate and amortization", section="financing"),
    CaseStage("carrying_costs", "buy", ("acquisition",), lambda c, ctx: compute_carrying_costs(c.data, ctx),
              report=_carrying_costs_report,
              plots=lambda c, r, ctx: save_carrying_cost_result_plots(c.data, ctx), plots_label="carrying-cost",
              description="Property tax, HOA, insurance, maintenance, utilities, special assessments", section="carrying_costs"),
    CaseStage("rental_operations", "buy", (), lambda c, ctx: compute_rental_operations(c.data, ctx),
              report=lambda c, r, ctx: print_rental_operations_report(r),
              plots=lambda c, r, ctx: save_rental_operations_result_plots(c.data, ctx) if rental_enabled(ctx.deck) else 0,
              plots_label="rental",
              description="Rented nights, ADR, gross and net rent", section="rental_operations"),
    CaseStage("personal_use", "buy", (), lambda c, ctx: compute_personal_use(c.data, ctx),
              report=lambda c, r, ctx: print_personal_use_report(r),
              plots=lambda c, r, ctx: save_personal_use_result_plots(c.data, ctx), plots_label="personal_use",
              description="Alternate lodging cost", section="personal_use",
              enabled=lambda deck: get_comparison(deck) == "rent_and_invest"),
    CaseStage("taxes", "buy", ("acquisition", "classification", "financing", "carrying_costs", "rental_operations"),
              lambda c, ctx: compute_owner_taxes(c.data, ctx),
              report=lambda c, r, ctx: print_taxes_report(r),
              plots=lambda c, r, ctx: save_tax_result_plots(c.data, ctx), plots_label="taxes",
              exclude=("jurisdiction",), description="The property's income-tax effect, yearly and at the sale", section="taxes"),
    CaseStage("exit", "buy", ("acquisition", "financing", "taxes"), lambda c, ctx: compute_exit(c.data, ctx),
              report=lambda c, r, ctx: print_exit_report(r),
              plots=lambda c, r, ctx: save_exit_result_plots(c.data, ctx), plots_label="exit",
              description="Net equity at the sale", section="exit"),
    CaseStage("delta_w", "buy", ("acquisition", "carrying_costs", "rental_operations", "taxes", "exit", "financing",
                                 "rent:capital_markets"),
              lambda c, ctx: compute_delta_w(c.data, c.rent.results if c.rent else {}, ctx),
              report=lambda c, r, ctx: print_delta_w_report(r, c.reference_id or 0),
              plots=lambda c, r, ctx: save_delta_w_result_plots(c.data, ctx), plots_label="delta W",
              exclude=("cornish_fisher",), description="ΔW = W_buy - W_other and P(buying wins)", section="run"),
)


def ordered(stages: tuple[Any, ...]) -> list[Any]:
    """Topological order from `needs` (stable: ties keep registry order). Needs naming another case kind
    ("rent:...") or absent stages don't constrain the order within this list."""
    names = {s.name for s in stages}
    done: list[Any] = []
    remaining = list(stages)
    while remaining:
        for stage in remaining:
            if all(n not in names or n in {d.name for d in done} for n in stage.needs):
                done.append(stage)
                remaining.remove(stage)
                break
        else:
            raise ValueError(f"stage dependency cycle among {[s.name for s in remaining]}")
    return done


def case_stages(kind: str) -> list[CaseStage]:
    """The case stages for one case kind, in dependency order."""
    return ordered(tuple(s for s in CASE_STAGES if s.case_kind == kind))


def find_stage(name: str, case_kind: str | None = None) -> BuildStage | CaseStage:
    """A stage by name (case stages also by kind, since buy and rent both have a "taxes")."""
    for build in BUILD_STAGES:
        if build.name == name and case_kind is None:
            return build
    for stage in CASE_STAGES:
        if stage.name == name and (case_kind is None or stage.case_kind == case_kind):
            return stage
    raise KeyError(f"no stage {name!r}" + (f" for {case_kind} cases" if case_kind else ""))
