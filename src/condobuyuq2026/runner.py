"""Runs every scenario in scenarios.get_scenario_set, pairing each buy scenario with its matching
reference (rent) case's result -- running a given reference case's own computation exactly ONCE
even though multiple buy scenarios may share it (see scenarios.py's module docstring for why that
sharing happens), by caching each reference_id's result the first time it's needed.

STORAGE, not just printing: each stage's computed values are kept, not only printed and discarded -- on the
scenario dict in memory AND in the run database (store.RunHandle: cases "buy:<label>" / "rent:<label>" and one
stage result per stage, see STAGE_RESULT_EXCLUDES), plus each stage's plot data (drawn on demand).
A buy scenario dict gets a new key per stage as it's computed -- so far "acquisition"
(acquisition.compute_acquisition_costs), "classification"
(classification.compute_occupancy_classification), "financing" (financing.compute_financing),
"carrying_costs" (carrying_costs.compute_carrying_costs), "rental_operations"
(rental_operations.compute_rental_operations), "personal_use" (personal_use.compute_personal_use),
"taxes" (taxes.compute_owner_taxes,
which reuses "carrying_costs" for its own property_tax/shared_expenses -- see that module's own
docstring), "exit" (exit.compute_exit, the buy branch's net equity at the sale) and "delta_w"
(delta_w.compute_delta_w: ΔW = W_buy - W_rent against its reference case, the model's headline) -- so by the time
run_scenarios returns, every scenario in its "scenarios" list carries
everything computed for it, not just what got printed along the way. reference_results[
reference_id] is, symmetrically, a dict each reference-side stage adds its own key to -- so far
"rent_reference" (rent_reference.compute_rent_reference, the lease cost), "capital_markets"
(capital_markets.compute_capital_markets, the invested portfolio) and "taxes"
(taxes.compute_renter_taxes, the portfolio's taxes; renting itself has no tax effect).

The buy-vs-reference comparison (ΔW = W_buy - W_rent, see .claude/implementation-plan.md's Goal) runs
last for each buy scenario (delta_w.compute_delta_w), reading both sides' stored results.
"""

from __future__ import annotations

from typing import Any

from condobuyuq2026.context import RunContext
from condobuyuq2026.acquisition import compute_acquisition_costs
from condobuyuq2026.capital_markets import compute_capital_markets
from condobuyuq2026.carrying_costs import compute_carrying_costs
from condobuyuq2026.classification import compute_occupancy_classification
from condobuyuq2026.delta_w import compute_delta_w
from condobuyuq2026.exit import compute_exit
from condobuyuq2026.financing import compute_financing
from condobuyuq2026.input_deck import get_warning_thresholds
from condobuyuq2026.reporting import (
    print_acquisition_report,
    print_capital_markets_report,
    print_carrying_costs_report,
    print_exit_report,
    print_classification_report,
    print_delta_w_report,
    print_financing_report,
    print_plots_stored,
    print_personal_use_report,
    print_reference_cache_hit,
    print_reference_report,
    print_rental_operations_report,
    print_rent_reference_report,
    print_renter_taxes_report,
    print_special_assessment_report,
    print_taxes_report,
)
from condobuyuq2026.personal_use import compute_personal_use
from condobuyuq2026.rent_reference import compute_rent_reference
from condobuyuq2026.rental_operations import compute_rental_operations
from condobuyuq2026.results import (
    reference_label,
    save_capital_markets_result_plots,
    save_carrying_cost_result_plots,
    save_delta_w_result_plots,
    save_exit_result_plots,
    save_personal_use_result_plots,
    save_rent_reference_result_plots,
    save_tax_result_plots,
    save_rental_operations_result_plots,
    scenario_label,
)
from condobuyuq2026.scenarios import get_scenario_set
from condobuyuq2026.taxes import compute_owner_taxes, compute_renter_taxes


# Stage-result keys NOT saved to the run database: objects, not data (the tax jurisdiction is rebuilt from the
# deck snapshot; ΔW's Cornish-Fisher object from its saved moments, delta_w.cornish_fisher_for).
STAGE_RESULT_EXCLUDES: dict[str, tuple[str, ...]] = {"taxes": ("jurisdiction",), "delta_w": ("cornish_fisher",)}


def run_scenarios(ctx: RunContext) -> dict[str, Any]:
    """Iterates every buy scenario (see scenarios.get_scenario_set), running its matching reference
    case the FIRST time that reference_id is seen (cached after that -- see module docstring), then
    immediately following it with that scenario's own buy-side computation (acquisition,
    classification, financing, carrying_costs, rental_operations, personal_use, taxes today; more as later stages are built), so a
    buy scenario and its reference are always handled as a pair.

    Returns {"reference_cases": ..., "reference_results": ..., "scenarios": ...}:
    - "scenarios": scenarios.get_scenario_set's buy scenarios, each one now ALSO carrying
      "acquisition", "classification", "financing", "carrying_costs", "rental_operations",
      "personal_use", "taxes" (each stage's own
      full result dict for that scenario) -- see module docstring's STORAGE note. Later stages add
      their own key the same way.
    - "reference_cases" / "reference_results": as scenarios.get_scenario_set built them, plus
      "rent_reference" (compute_rent_reference's lease cost), "capital_markets" (compute_capital_markets)
      and "taxes" (compute_renter_taxes, the portfolio's taxes) stored into reference_results[reference_id] the first time each reference case is seen.
    """
    reference_cases, scenarios = get_scenario_set(ctx)
    reference_results: dict[int, dict[str, Any]] = {}
    run = ctx.require_run()

    for scenario in scenarios:
        reference_id = scenario["reference_id"]
        if reference_id in reference_results:
            print_reference_cache_hit(reference_id)
        else:
            reference_case = reference_cases[reference_id]
            rent_key = reference_label(reference_id, reference_case)
            run.save_case("rent", rent_key, {**reference_case, "reference_id": reference_id})
            print_reference_report(reference_id, reference_case)
            rent_reference = compute_rent_reference(reference_case, ctx)
            run.save_stage_result("rent", rent_key, "rent_reference", rent_reference)
            print_rent_reference_report(rent_reference)
            print_plots_stored("rent_reference",
                               save_rent_reference_result_plots(reference_id, reference_case, rent_reference, ctx))
            capital_markets = compute_capital_markets(reference_case, ctx)
            run.save_stage_result("rent", rent_key, "capital_markets", capital_markets)
            print_capital_markets_report(capital_markets)
            print_plots_stored("capital_markets",
                               save_capital_markets_result_plots(reference_id, reference_case, capital_markets, ctx))
            renter_taxes = compute_renter_taxes(capital_markets)
            run.save_stage_result("rent", rent_key, "taxes", renter_taxes)
            reference_results[reference_id] = {
                "rent_reference": rent_reference,
                "capital_markets": capital_markets,
                "taxes": renter_taxes,
            }
            print_renter_taxes_report(renter_taxes)

        buy_key = scenario_label(scenario)
        run.save_case("buy", buy_key, {k: v for k, v in scenario.items() if k != "acquisition"})

        def store(stage: str, result: Any, key: str = buy_key) -> None:
            run.save_stage_result("buy", key, stage, result, exclude=STAGE_RESULT_EXCLUDES.get(stage, ()))

        # scenarios.get_scenario_set already computed this (to dedup reference cases) and stored it
        # on the scenario -- reuse it instead of recomputing.
        acquisition_costs = scenario.get("acquisition") or compute_acquisition_costs(scenario, ctx)
        scenario["acquisition"] = acquisition_costs
        store("acquisition", acquisition_costs)
        print_acquisition_report(scenario, acquisition_costs)

        classification = compute_occupancy_classification(scenario, ctx)
        scenario["classification"] = classification
        store("classification", classification)
        print_classification_report(classification)

        financing = compute_financing(scenario, ctx)
        scenario["financing"] = financing
        store("financing", financing)
        print_financing_report(financing)

        carrying_costs = compute_carrying_costs(scenario, ctx)
        scenario["carrying_costs"] = carrying_costs
        store("carrying_costs", carrying_costs)
        print_carrying_costs_report(carrying_costs)
        print_special_assessment_report(carrying_costs["special_assessment"],
                                        get_warning_thresholds(ctx.deck)["special_assessment_tail"])
        print_plots_stored("carrying-cost", save_carrying_cost_result_plots(scenario, ctx))

        rental_operations = compute_rental_operations(scenario, ctx)
        scenario["rental_operations"] = rental_operations
        store("rental_operations", rental_operations)
        print_rental_operations_report(rental_operations)
        print_plots_stored("rental", save_rental_operations_result_plots(scenario, ctx))

        personal_use = compute_personal_use(scenario, ctx)
        scenario["personal_use"] = personal_use
        store("personal_use", personal_use)
        print_personal_use_report(personal_use)
        print_plots_stored("personal_use", save_personal_use_result_plots(scenario, ctx))

        owner_taxes = compute_owner_taxes(scenario, ctx)
        scenario["taxes"] = owner_taxes
        store("taxes", owner_taxes)
        print_taxes_report(owner_taxes)
        print_plots_stored("taxes", save_tax_result_plots(scenario, ctx))

        exit_result = compute_exit(scenario, ctx)
        scenario["exit"] = exit_result
        store("exit", exit_result)
        print_exit_report(exit_result)
        print_plots_stored("exit", save_exit_result_plots(scenario, ctx))

        delta_w = compute_delta_w(scenario, reference_results[reference_id], ctx)
        scenario["delta_w"] = delta_w
        store("delta_w", delta_w)
        print_delta_w_report(delta_w, reference_id)
        print_plots_stored("delta W", save_delta_w_result_plots(scenario, ctx))
        print()  # blank line -- groups this scenario's reference/alternative/result together

    return {"reference_cases": reference_cases, "reference_results": reference_results, "scenarios": scenarios}
