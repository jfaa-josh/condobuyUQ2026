"""Determines the two DERIVED occupancy classifications every buy scenario needs but no deck field
sets directly (README.md section 4.0, "Derived, never entered"):

- loan_occupancy_class (primary_residence | second_home | investment): what the LENDER cares about
  -- drives financing.mortgage_rate's applicable rate (see financing.py). primary_residence only when the scenario
  is your MAIN HOME (scenario.main_home, which needs the property's state as your tax home; user 2026-12-08: it
  used to follow from the tax home state alone, which made e.g. a Denver resident's Keystone rental a primary
  residence). Otherwise: not rented out -> second_home; rented through a company -> investment; managed yourself ->
  financing.self_managed_rental_loan (second_home by default; some lenders price it as investment).
- loan_product (fixed | interest_only | dscr): financing.loan_product, except that a DSCR loan (an investor loan
  qualified on the rental's income) can't finance your main home or a property that isn't rented out: those
  comparisons get a fixed-rate loan (get_loan_product; the GUI says so).
- tax_use_class (personal_use | mixed_use | rental): what the IRS cares about -- day-count based
  (IRC S280A "vacation home" rules, thresholds read from src/condobuyuq2026/jurisdictions/data/federal.yaml's
  vacation_home block), independent of loan_occupancy_class and of the passive-activity rules (a
  DIFFERENT test -- average guest-stay length, see taxes.py). Consumed by taxes.py.

Both live in one module (rather than loan_occupancy_class in financing.py and tax_use_class in a
future taxes.py) because they're determined from the same category of scenario/deck inputs
(residency, property management, day counts) even though different downstream stages consume them.
"""

from __future__ import annotations

from typing import Any

from condobuyuq2026.context import RunContext
from condobuyuq2026.input_deck import (
    get_annual_personal_days,
    get_financing_inputs,
    get_rental_manager,
    rental_enabled,
)
from condobuyuq2026.jurisdictions import load_federal_layer
from condobuyuq2026.models.rental_priors import rented_nights_by_month


def get_annual_rented_days(ctx: RunContext, plan: str | None = None) -> float:
    """Annual rented days for the day-count rules: the fitted MEDIAN rented nights per month (capped at
    the nights you leave available under personal_use plan `plan`; None -> the first), summed -- a threshold
    rule, so the median, not the mean (see models.rental_priors.rented_nights_by_month). Uncertain occupancy
    could flip the class in a given year; not modeled."""
    return sum(rented_nights_by_month(ctx, "median", plan=plan).values())


def get_loan_occupancy_class(scenario: dict[str, Any], ctx: RunContext) -> str:
    """Resolves loan_occupancy_class for one scenario (see module docstring). scenario must carry
    "main_home"/"rental_manager" (see input_deck.get_scenarios); managed_by comes from that manager's
    rental_operations.managers entry."""
    deck = ctx.deck
    if scenario["main_home"]:
        return "primary_residence"
    if not rental_enabled(deck):  # not rented out: a second home
        return "second_home"
    managed_by = get_rental_manager(scenario, deck)["managed_by"]
    return "investment" if managed_by == "company" else str(get_financing_inputs(deck)["self_managed_rental_loan"])


def get_loan_product(scenario: dict[str, Any], ctx: RunContext) -> str:
    """The loan product this scenario gets (see the module docstring): financing.loan_product, except a DSCR loan
    on your main home or on a property that isn't rented out -> "fixed"."""
    product = str(get_financing_inputs(ctx.deck)["loan_product"])
    if product == "dscr" and (scenario["main_home"] or not rental_enabled(ctx.deck)):
        return "fixed"
    return product


def get_tax_use_class(
    ctx: RunContext,
    annual_rented_days: float | None = None,
    annual_personal_days: float | None = None,
    plan: str | None = None,
) -> str:
    """Resolves tax_use_class from one personal_use plan's annual day counts (see module docstring; plan
    None -> the first listed plan) -- the only scenario input it depends on (residency/purchase_price/manager
    don't affect day counts). annual_rented_days/annual_personal_days are computed from deck if not given --
    pass them through if a caller (compute_occupancy_classification) already has them, to avoid recomputing.
    """
    deck = ctx.deck
    if annual_rented_days is None:
        annual_rented_days = get_annual_rented_days(ctx, plan)
    if annual_personal_days is None:
        annual_personal_days = get_annual_personal_days(deck, plan)

    rule = load_federal_layer().vacation_home
    if annual_rented_days <= rule["max_excluded_rented_days"]:
        return "personal_use"
    if annual_personal_days > max(rule["personal_days_floor"], rule["personal_fraction_of_rented_days"] * annual_rented_days):
        return "mixed_use"
    return "rental"


def compute_occupancy_classification(scenario: dict[str, Any], ctx: RunContext) -> dict[str, Any]:
    """Computes both classifications for one scenario, plus the annual day counts tax_use_class was
    decided from (for transparency/printing -- see reporting.print_classification_report). Returns
    {"main_home", "loan_occupancy_class", "loan_product", "tax_use_class", "annual_rented_days", "annual_personal_days",
    "personal_days_headroom" (personal days you could still add before the year tips into mixed_use: the
    280A limit max(floor, fraction x rented) minus personal days; negative = already over it; None for
    personal_use, where it doesn't apply)}. Day counts come from the scenario's personal_use_plan."""
    deck = ctx.deck
    plan = scenario["personal_use_plan"]
    annual_rented_days = get_annual_rented_days(ctx, plan)
    annual_personal_days = get_annual_personal_days(deck, plan)
    tax_use_class = get_tax_use_class(ctx, annual_rented_days, annual_personal_days)
    rule = load_federal_layer().vacation_home
    limit = max(rule["personal_days_floor"], rule["personal_fraction_of_rented_days"] * annual_rented_days)
    return {
        "main_home": bool(scenario["main_home"]),
        "loan_occupancy_class": get_loan_occupancy_class(scenario, ctx),
        "loan_product": get_loan_product(scenario, ctx),
        "tax_use_class": tax_use_class,
        "annual_rented_days": annual_rented_days,
        "annual_personal_days": annual_personal_days,
        "personal_days_headroom": None if tax_use_class == "personal_use" else limit - annual_personal_days,
    }
