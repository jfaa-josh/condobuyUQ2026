"""Resolves the applicable mortgage rate for one scenario (via classification.get_loan_occupancy_class and
get_loan_product) and amortizes acquisition.compute_acquisition_costs' loan_amount over that scenario's own horizon,
with mortgage insurance (PMI) and the loan points' tax schedule -- see README.md section 4.5.

LOAN PRODUCTS (user 2026-12-08; financing.loan_product):
- fixed: amortizing at the loan type's rate (financing.mortgage_rate.<class>). PMI applies when the loan is more
  than 80% of the price, until the balance falls to 78% of it (the Homeowners Protection Act's automatic end).
- interest_only: the loan type's rate + financing.interest_only.rate_premium; interest only for
  interest_only.years, then amortizing over the rest of the term. No PMI (a non-QM loan; lenders want ~20% down).
- dscr: financing.dscr.rate (an investor loan qualified on the rental's income; only for rentals that aren't your
  main home, classification.get_loan_product), optionally interest-only for dscr.interest_only_years. No PMI.
financing.non_warrantable_premium is added on top in every case.

LOAN POINTS (financing.points, a fraction of the loan, financed with it -- acquisition.loan_for_price): deducted as
interest -- for your main home all in the first month (the year paid), otherwise spread evenly over the term, with
whatever is left deducted when the loan is paid off at the sale (IRS Pub. 936; Pub. 527 for a rental). The
"points_deduction" column carries it; taxes.py adds it to the interest.

MINIMUM DOWN PAYMENT (MIN_DOWN_PAYMENT): typical lender minimums (Fannie Mae's eligibility matrix for a fixed
loan: 3% main home, 10% second home, 15% investment; ~20% for interest-only and DSCR loans). Below them the run
warns (flags), never refuses: lenders differ.

Deliberately NOT part of input_deck.py (deck loading/validation only) or classification.py
(occupancy/tax classification only) -- this is the loan's own cost, the first of this deck section's
computations. Kept separate from classification.py even though it immediately consumes
get_loan_occupancy_class, the same "one computation module per deck section" pattern as acquisition.py.
"""

from __future__ import annotations

from typing import Any

import pandas as pd

from condobuyuq2026.context import RunContext
from condobuyuq2026.input_deck import get_financing_inputs


# Typical minimum down payment, (1 - loan / price), by (product, loan type) -- see the module docstring.
MIN_DOWN_PAYMENT = {
    ("fixed", "primary_residence"): 0.03, ("fixed", "second_home"): 0.10, ("fixed", "investment"): 0.15,
    ("interest_only", "primary_residence"): 0.20, ("interest_only", "second_home"): 0.20,
    ("interest_only", "investment"): 0.20,
    ("dscr", "second_home"): 0.20, ("dscr", "investment"): 0.20,
}
PMI_STARTS_ABOVE_LTV = 0.80  # PMI when the loan is more than 80% of the price ...
PMI_ENDS_AT_LTV = 0.78       # ... until the balance falls to 78% of it
LOAN_TYPE_NAMES = {"primary_residence": "main home", "second_home": "second home", "investment": "investment"}
LOAN_PRODUCT_NAMES = {"fixed": "fixed-rate", "interest_only": "interest-only", "dscr": "DSCR"}


def get_mortgage_rate(loan_occupancy_class: str, ctx: RunContext, loan_product: str = "fixed") -> float:
    """The loan's rate: for "fixed", financing.mortgage_rate.<loan_occupancy_class>; for "interest_only", that plus
    financing.interest_only.rate_premium; for "dscr", financing.dscr.rate. financing.non_warrantable_premium on top."""
    inputs = get_financing_inputs(ctx.deck)
    if loan_product == "dscr":
        base_rate = inputs["dscr_rate"]
    else:
        base_rate = inputs[f"mortgage_rate_{loan_occupancy_class}"]
        if loan_product == "interest_only":
            base_rate += inputs["interest_only_rate_premium"]
    return float(base_rate + inputs["non_warrantable_premium"])


def interest_only_months(loan_product: str, ctx: RunContext) -> int:
    """How many months the loan is interest-only (0 for a fixed loan)."""
    inputs = get_financing_inputs(ctx.deck)
    years = {"interest_only": inputs["interest_only_years"], "dscr": inputs["dscr_interest_only_years"]}.get(loan_product, 0)
    return int(years) * 12


def amortize_loan(
    loan_amount: float, annual_rate: float, loan_term_years: int | float, horizon_months: int,
    interest_only_months: int = 0,
) -> pd.DataFrame:
    """Monthly schedule for loan_amount at annual_rate over loan_term_years, truncated to horizon_months (the
    scenario's own holding time -- a sale doesn't wait for the mortgage to fully amortize; a holding time longer than
    the loan just ends at payoff). The first interest_only_months pay interest only; the balance then amortizes over
    the rest of the term (0 = an ordinary fixed-rate loan).

    Returns a DataFrame indexed by month offset h = 0..min(horizon_months, loan_term_years x 12) with
    columns "payment", "interest", "principal", "balance" -- h=0 is the moment the loan originates
    (payment/interest/principal all 0.0, balance = loan_amount); each later row is that month's
    actual cash flows and the balance remaining at the END of that month.
    """
    monthly_rate = annual_rate / 12
    n_payments = int(loan_term_years * 12)
    months_to_run = int(min(horizon_months, n_payments))

    def level_payment(balance: float, n: int) -> float:
        if n <= 0:
            return balance
        return balance / n if monthly_rate == 0 else balance * monthly_rate / (1 - (1 + monthly_rate) ** (-n))

    payments, interests, principals, balances = [0.0], [0.0], [0.0], [loan_amount]
    balance = loan_amount
    payment = level_payment(loan_amount, n_payments - interest_only_months) if interest_only_months == 0 else 0.0
    for month in range(1, months_to_run + 1):
        interest = balance * monthly_rate
        if month <= interest_only_months:
            this_payment = interest
        else:
            if month == interest_only_months + 1 and interest_only_months > 0:
                payment = level_payment(balance, n_payments - interest_only_months)
            this_payment = payment
        principal = this_payment - interest
        balance = max(balance - principal, 0.0)
        payments.append(this_payment)
        interests.append(interest)
        principals.append(principal)
        balances.append(balance)

    return pd.DataFrame(
        {"payment": payments, "interest": interests, "principal": principals, "balance": balances},
        index=pd.Index(range(months_to_run + 1), name="h_months"),
    )


def add_mortgage_insurance(schedule: pd.DataFrame, loan_amount: float, purchase_price: float,
                           pmi_annual_rate: float) -> pd.DataFrame:
    """Adds the "pmi" column: pmi_annual_rate x the original loan / 12 each month while the balance at the start of
    the month is above PMI_ENDS_AT_LTV x the price -- only when the loan starts above PMI_STARTS_ABOVE_LTV x the
    price (0 otherwise)."""
    out = schedule.copy()
    out["pmi"] = 0.0
    if pmi_annual_rate <= 0 or purchase_price <= 0 or loan_amount <= PMI_STARTS_ABOVE_LTV * purchase_price:
        return out
    start_balance = out["balance"].shift(1)
    charged = (out.index > 0) & (start_balance > PMI_ENDS_AT_LTV * purchase_price)
    out.loc[charged, "pmi"] = pmi_annual_rate * loan_amount / 12
    return out


def add_points_deduction(schedule: pd.DataFrame, points_paid: float, loan_term_years: int | float,
                         main_home: bool) -> pd.DataFrame:
    """Adds the "points_deduction" column (tax only, no cash): the loan points deducted as interest -- your main
    home: all in month 1; otherwise points_paid / (term months) a month, plus what's left in the schedule's last month
    when the loan is paid off before its term (the sale)."""
    out = schedule.copy()
    out["points_deduction"] = 0.0
    last = int(out.index.max())
    if points_paid <= 0 or last < 1:
        return out
    if main_home:
        out.loc[1, "points_deduction"] = points_paid
        return out
    monthly = points_paid / (loan_term_years * 12)
    out.loc[out.index > 0, "points_deduction"] = monthly
    out.loc[last, "points_deduction"] += max(0.0, points_paid - monthly * last)
    return out


def down_payment_flags(loan_amount: float, purchase_price: float, loan_product: str, loan_occupancy_class: str) -> list[str]:
    """A warning when the down payment (1 - loan / price) is below the lender minimum for this loan (MIN_DOWN_PAYMENT)."""
    minimum = MIN_DOWN_PAYMENT.get((loan_product, loan_occupancy_class))
    if minimum is None or purchase_price <= 0:
        return []
    down = 1 - loan_amount / purchase_price
    if down >= minimum - 1e-9:
        return []
    return [f"down payment {down:.1%} of the price is below the usual {minimum:.0%} minimum for a "
            f"{LOAN_PRODUCT_NAMES[loan_product]} {LOAN_TYPE_NAMES[loan_occupancy_class]} loan: a lender may not "
            "approve it (financing)"]


def compute_financing(scenario: dict[str, Any], ctx: RunContext) -> dict[str, Any]:
    """Computes one scenario's financing-stage results: takes scenario["classification"]'s loan_occupancy_class and
    loan_product (the classification stage runs first), resolves the rate (get_mortgage_rate), then amortizes
    acquisition.compute_acquisition_costs' loan_amount over the scenario's own horizon_months (amortize_loan), with
    PMI (add_mortgage_insurance, fixed loans only) and the points' tax schedule (add_points_deduction).

    Returns:
    - loan_occupancy_class / loan_product / mortgage_rate / interest_only_months: as resolved above.
    - loan_term_years: financing.loan_term_years, as given.
    - loan_to_price: loan_amount / purchase_price; pmi_monthly: the PMI charge while it applies (0 if none).
    - amortization_schedule: the month-by-month DataFrame (payment, interest, principal, balance, pmi,
      points_deduction) -- the loan's cost over the scenario's horizon; kept in full so any later stage needing a
      specific month (exit's payoff, the yearly interest deduction) doesn't recompute it.
    - total_interest_paid: the "interest" column summed over the horizon; total_pmi_paid likewise for "pmi".
    - ending_balance: the last "balance" -- what's still owed if the property sells at horizon_months (the exit
      stage subtracts it from the sale proceeds).
    - flags: a below-minimum down payment (down_payment_flags).
    """
    inputs = get_financing_inputs(ctx.deck)
    classification = scenario["classification"]
    loan_occupancy_class = classification["loan_occupancy_class"]
    loan_product = classification.get("loan_product", "fixed")
    mortgage_rate = get_mortgage_rate(loan_occupancy_class, ctx, loan_product)
    io_months = interest_only_months(loan_product, ctx)

    acquisition = scenario["acquisition"]
    loan_amount = acquisition["loan_amount"]
    price = acquisition["purchase_price"]
    schedule = amortize_loan(loan_amount, mortgage_rate, inputs["loan_term_years"], scenario["horizon_months"], io_months)
    schedule = add_mortgage_insurance(schedule, loan_amount, price,
                                      inputs["pmi_annual_rate"] if loan_product == "fixed" else 0.0)
    schedule = add_points_deduction(schedule, acquisition.get("points_paid", 0.0), inputs["loan_term_years"],
                                    bool(classification.get("main_home", False)))
    pmi = schedule["pmi"]

    return {
        "loan_occupancy_class": loan_occupancy_class,
        "loan_product": loan_product,
        "mortgage_rate": mortgage_rate,
        "interest_only_months": io_months,
        "loan_term_years": inputs["loan_term_years"],
        "loan_to_price": loan_amount / price if price else 0.0,
        "pmi_monthly": float(pmi.max()) if len(pmi) else 0.0,
        "amortization_schedule": schedule,
        "total_interest_paid": schedule["interest"].sum(),
        "total_pmi_paid": float(pmi.sum()),
        "ending_balance": schedule["balance"].iloc[-1],
        "flags": down_payment_flags(loan_amount, price, loan_product, loan_occupancy_class),
    }


def dscr_flags(scenario: dict[str, Any], ctx: RunContext) -> list[str]:
    """For a DSCR loan, the lender's test: the first year's expected gross rent / (loan payments + property tax +
    insurance + HOA dues) must reach financing.dscr.min_ratio. A warning when it doesn't (lenders differ, and many
    count only part of a short-term rental's income). Needs the financing, carrying_costs and rental_operations
    results."""
    financing = scenario.get("financing") or {}
    if financing.get("loan_product") != "dscr":
        return []
    minimum = float(get_financing_inputs(ctx.deck)["dscr_min_ratio"])
    schedule = financing["amortization_schedule"]
    payments = float(schedule["payment"].loc[1:12].sum())
    costs = scenario["carrying_costs"]["annual_schedule"]
    first = costs.index.min()
    housing = payments + sum(float(costs.loc[first, column]) for column in ("property_tax_mean", "insurance_mean",
                                                                             "hoa_dues_mean"))
    annual = scenario["rental_operations"]["annual"]
    rent = float(annual["gross_mean"].iloc[0])
    if housing <= 0:
        return []
    ratio = rent / housing
    if ratio >= minimum:
        return []
    return [f"DSCR loan: first-year rent ${rent:,.0f} / payments, property tax, insurance and HOA ${housing:,.0f} = "
            f"{ratio:.2f}, below the {minimum:.2f} a lender would want (financing.dscr.min_ratio)"]
