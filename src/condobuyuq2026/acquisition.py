"""Computes `acquisition`'s derived dollar amounts for one scenario -- purchase closing costs, the
amount financed, and the total cash outlay -- see README.md section 4.4 (acquisition inputs) and 4.0 (two-part
costs: fixed fees + a fraction of price).

Deliberately NOT part of input_deck.py: that module's job is loading/validating/normalizing the
deck (see its own docstring), not computing derived business quantities from it. One computation module
per deck section (financing, carrying_costs, exit, ...), each a stage in pipeline.stages.

NOTE on land/building value: acquisition.percent_improved (the listing sheet's "% Improved", read as
building_fraction by input_deck.get_acquisition_inputs) isn't an acquisition-stage cost; it only sets
the depreciable share of the basis, used by taxes.py.
"""

from __future__ import annotations

from typing import Any

from condobuyuq2026.context import RunContext
from condobuyuq2026.input_deck import get_acquisition_inputs, get_financing_inputs


def loan_for_price(purchase_price: float, closing_costs_total: float, total_cash_outlay: float, points: float) -> float:
    """The loan amount: price + closing costs - cash, grossed up for loan points (financing.points, a fraction of the
    LOAN, paid at closing and financed like the closing costs): L = base + points x L -> L = base / (1 - points)."""
    return (purchase_price + closing_costs_total - total_cash_outlay) / (1 - points)


def compute_acquisition_costs(scenario: dict[str, Any], ctx: RunContext) -> dict[str, float]:
    """Computes one scenario's (see input_deck.get_scenarios) acquisition-stage dollar amounts,
    using scenario["purchase_price"] as the actual input for acquisition.purchase_price's
    discoverability stub (see the deck's "SEE scenario.X" note).

    Returns:
    - purchase_price: as given by the scenario.
    - closing_costs_fixed_fees / closing_costs_percent_of_price / closing_costs_agent_fee / closing_costs_total:
      from acquisition.purchase_closing_costs, agent_fee = agent_fee_percent_of_price * purchase_price (your
      agent's fee when you pay it), total = fixed_fees + percent_of_price * purchase_price + agent_fee (the deck's
      "COMPOSITE COST FORMULAS" pattern). The total is part of the cost basis (taxes.py), as an agent's fee is.
    - gift_or_loan: acquisition.gift_or_loan, as given (a 0%-interest loan, so it's treated as
      ordinary cash here too -- no separate interest-cost modeling needed).
    - total_cash_outlay: DERIVED, acquisition.personal_cash_at_closing + gift_or_loan -- ALL cash put
      in at closing. This is the single reported cash figure; used by
      scenarios.get_scenario_set only to dedup how many distinct "rent" reference cases are needed,
      never as a value that scenario actually invests (see that module's own docstring).
    - points_paid: financing.points x loan_amount (loan points; NOT a closing cost here: they aren't in the cost
      basis -- taxes.py deducts them as interest, financing.py spreads them -- user 2026-12-08).
    - loan_amount: DERIVED, (purchase_price + closing_costs_total - total_cash_outlay) / (1 - points) -- the amount
      financed by the mortgage, points included (see loan_for_price). Raises ValueError if this comes out negative -- purchase_price too
      low (or total_cash_outlay too high) to make sense as a mortgage; can't borrow negative money.
    - initial_furnishing: acquisition.initial_furnishing, as given (a cash outlay, not
      depreciated, and NOT folded into total_cash_outlay above -- that's specifically the
      at-closing figure).
    """
    deck = ctx.deck
    inputs = get_acquisition_inputs(deck)

    purchase_price = scenario["purchase_price"]
    agent_fee = inputs["closing_costs_agent_fee_fraction"] * purchase_price
    closing_costs_total = (inputs["closing_costs_fixed_fees"] + inputs["closing_costs_percent_of_price"] * purchase_price
                           + agent_fee)
    total_cash_outlay = inputs["personal_cash_at_closing"] + inputs["gift_or_loan"]
    points = float(get_financing_inputs(deck)["points"])
    loan_amount = loan_for_price(purchase_price, closing_costs_total, total_cash_outlay, points)
    if loan_amount < 0:
        raise ValueError(
            f"scenario purchase_price=${purchase_price:,.0f} is too low for "
            f"total_cash_outlay=${total_cash_outlay:,.0f} (plus closing costs "
            f"${closing_costs_total:,.0f}) -- this would require a negative loan_amount "
            f"(${loan_amount:,.0f}); can't borrow negative money. Lower personal_cash_at_closing/"
            "gift_or_loan, raise this purchase_price, or drop it from scenario.purchase_price's "
            "sweep."
        )

    return {
        "purchase_price": purchase_price,
        "closing_costs_fixed_fees": inputs["closing_costs_fixed_fees"],
        "closing_costs_percent_of_price": inputs["closing_costs_percent_of_price"],
        "closing_costs_agent_fee": agent_fee,
        "closing_costs_total": closing_costs_total,
        "loan_amount": loan_amount,
        "points_paid": points * loan_amount,
        "gift_or_loan": inputs["gift_or_loan"],
        "initial_furnishing": inputs["initial_furnishing"],
        "total_cash_outlay": total_cash_outlay,
    }
