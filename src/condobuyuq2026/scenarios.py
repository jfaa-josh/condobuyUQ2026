"""Assembles the full set of scenarios to run: input_deck.get_scenarios' buy-side sweep, PLUS one
reference case (the other side of the comparison: rent and invest, or invest only -- scenario.comparison) per
distinct (closing_date, horizon_months, residency_state, total_cash_outlay) combination those buy scenarios' own
acquisition costs actually produce -- keyed by a plain generated id (1, 2, 3,
...) rather than inlined as its own bare, always-"rent" scenario dict.

Why a separate id/lookup instead of just another entry in the scenario list (the first version of
this module): every buy scenario dict used to carry a "reference": "rent" field that was the same
literal string on every single entry, while a handful of OTHER entries in the same list also had
"alternative": "rent" -- correct in spirit (every buy case is compared against a reference baseline)
but confusing and clunky as data: nothing tied a specific buy scenario to which of the (deduplicated)
reference cases it should actually be compared against, and skimming the list gave no sense of "6
buy cases, but only 3 distinct reference cases are actually needed."

Now: each buy scenario carries "reference_id" (e.g. 2), a key into a SEPARATE reference_cases dict
returned alongside it. This is what makes pipeline.run.run_cases' run-once-per-distinct-reference /
cache-and-pair strategy possible -- see that module. reference_id is a plain integer, not "rent_2"
-- the other side isn't always renting (scenario.comparison: rent_and_invest or invest_only, more planned).

NOT the rent branch's invested amount: total_cash_outlay is used ONLY to decide how many distinct
reference cases are needed (see below), never as a value to invest -- the inputs'
capital_markets.initial_investment (which points at acquisition.personal_cash_at_closing -- a SEPARATE
input from acquisition.compute_acquisition_costs' total_cash_outlay; README.md sections 4.4 and 4.11) is what
the capital_markets stage reads (input_deck.get_capital_markets_inputs).

Buy scenarios that only differ in purchase_price but land on the same total_cash_outlay (e.g. a
flat acquisition.personal_cash_at_closing/gift_or_loan, as in the current example -- every
purchase_price sweep value produces the identical total_cash_outlay) share ONE reference case
rather than one per purchase_price.
"""

from __future__ import annotations

from typing import Any

from condobuyuq2026.context import RunContext
from condobuyuq2026.acquisition import compute_acquisition_costs
from condobuyuq2026.input_deck import get_scenarios


# What a reference case (the other side of the comparison) is defined by: the buy scenario's fields it shares.
REFERENCE_FIELDS = ("comparison", "closing_date", "closing_month", "closing_year", "horizon_months",
                    "residency_state", "property_state")


def get_scenario_set(
    ctx: RunContext,
) -> tuple[dict[int, dict[str, Any]], list[dict[str, Any]]]:
    """Returns (reference_cases, scenarios):

    - reference_cases: {1: {...}, 2: {...}, ...} -- one entry per distinct (closing_date, horizon_months,
      residency_state, total_cash_outlay) combination among the buy scenarios (see module
      docstring), keyed by a plain generated id in first-seen order. Each value has no
      purchase_price and no dollar figure -- just REFERENCE_FIELDS. The lease cost (rent_reference) needs nothing
      more: it's read from the deck by rent_reference.compute_rent_reference, and the invested amount
      by capital_markets.compute_capital_markets (acquisition.personal_cash_at_closing).
    - scenarios: input_deck.get_scenarios' buy-side sweep, each dict also carrying "reference_id" (one
      of reference_cases' own keys) -- look its
      matching reference case up via reference_cases[scenario["reference_id"]] (see
      pipeline.run.run_cases). Also carries "acquisition" (acquisition.compute_acquisition_costs'
      full result) -- computed here anyway to read total_cash_outlay for dedup, so it's stored
      rather than thrown away; pipeline.run.run_cases reuses it instead of recomputing.
    """
    deck = ctx.deck
    buy_scenarios = get_scenarios(deck)

    reference_cases: dict[int, dict[str, Any]] = {}
    ids_by_key: dict[tuple[Any, ...], int] = {}
    scenarios = []
    for scenario in buy_scenarios:
        acquisition_costs = compute_acquisition_costs(scenario, ctx)
        key = (scenario["closing_date"], scenario["horizon_months"], scenario["residency_state"],
               acquisition_costs["total_cash_outlay"])
        if key not in ids_by_key:
            reference_id = len(reference_cases) + 1
            ids_by_key[key] = reference_id
            reference_cases[reference_id] = {
                field: scenario[field] for field in REFERENCE_FIELDS
            }
        scenarios.append({**scenario, "reference_id": ids_by_key[key], "acquisition": acquisition_costs})
    return reference_cases, scenarios


def upgrade_case_fields(fields: dict[str, Any]) -> dict[str, Any]:
    """A case's saved fields in today's shape: a run from before 2026-12-07 saved horizon_years, closing_month/
    closing_year and family_loan_repaid_at_sale; this adds horizon_months, closing_date, gift_or_loan_repaid_at_sale
    and the three fixed choices (that run compared with renting, with the loan and renting out on), so a stage can be
    re-run from it. A buy case from before 2026-12-08 has no main_home: it was implied by the tax home state being the
    property's state, so that's what it gets. Today's fields come back unchanged."""
    if "horizon_months" in fields:
        if "main_home" in fields or fields.get("alternative") != "buy" or "residency_state" not in fields:
            return fields
        return {**fields, "main_home": fields["residency_state"] == fields["property_state"]}
    out = dict(fields)
    if out.get("alternative") == "buy" and "residency_state" in out and "property_state" in out:
        out.setdefault("main_home", out["residency_state"] == out["property_state"])
    out["horizon_months"] = int(out["horizon_years"]) * 12
    out["closing_date"] = f"{int(out['closing_year']):04d}-{int(out['closing_month']):02d}"
    out.setdefault("comparison", "rent_and_invest")
    if "family_loan_repaid_at_sale" in out:
        out["gift_or_loan_repaid_at_sale"] = out.pop("family_loan_repaid_at_sale")
    out.setdefault("gift_or_loan", True)
    out.setdefault("rental_property", True)
    out.pop("reference", None)
    return out
