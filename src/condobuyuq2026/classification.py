"""Determines the two DERIVED occupancy classifications every buy scenario needs but no deck field
sets directly (see input_deck.yaml's "derived variables" schema-reference note):

- loan_occupancy_class (primary_residence | second_home | investment): what the LENDER cares about
  -- drives financing.mortgage_rate's applicable rate (see financing.py). Residency decides primary
  vs not (a CO resident living in the CO property IS a primary residence; FL residency can NEVER
  be, however many days spent there -- see financing section's own deck comment); if not primary,
  the scenario's rental manager's managed_by (rental_operations.managers) decides second_home (self-managed) vs investment (run through a
  property manager).
- tax_use_class (personal_use | mixed_use | rental): what the IRS cares about -- day-count based
  (IRC S280A "vacation home" rules, thresholds read from data/tax_jurisdictions/federal.yaml's
  vacation_home block), independent of loan_occupancy_class and of the passive-activity rules (a
  DIFFERENT test -- average guest-stay length, see taxes.py). Consumed by taxes.py.

Both live in one module (rather than loan_occupancy_class in financing.py and tax_use_class in a
future taxes.py) because they're determined from the same category of scenario/deck inputs
(residency, property management, day counts) even though different downstream stages consume them.
"""

from __future__ import annotations

from typing import Any

from condobuyuq2026.input_deck import (
    get_annual_personal_days,
    get_rental_manager,
    load_deck,
)
from condobuyuq2026.jurisdictions import load_federal_layer
from condobuyuq2026.rental_operations import rented_nights_by_month


def get_annual_rented_days(deck: dict[str, Any] | None = None, plan: str | None = None) -> float:
    """Annual rented days for the day-count rules: the fitted MEDIAN rented nights per month (capped at
    the nights you leave available under personal_use plan `plan`; None -> the first), summed -- a threshold
    rule, so the median, not the mean (see rental_operations.rented_nights_by_month). Uncertain occupancy
    could flip the class in a given year; not modeled."""
    return sum(rented_nights_by_month(deck, "median", plan=plan).values())


def get_loan_occupancy_class(scenario: dict[str, Any], deck: dict[str, Any] | None = None) -> str:
    """Resolves loan_occupancy_class for one scenario (see module docstring). scenario must carry
    "residency_state"/"property_state"/"rental_manager" (see input_deck.get_scenarios); managed_by comes from
    that manager's rental_operations.managers entry."""
    deck = deck if deck is not None else load_deck()
    if scenario["residency_state"] == scenario["property_state"]:
        return "primary_residence"
    managed_by = get_rental_manager(scenario, deck)["managed_by"]
    return "investment" if managed_by == "company" else "second_home"


def get_tax_use_class(
    deck: dict[str, Any] | None = None,
    annual_rented_days: float | None = None,
    annual_personal_days: float | None = None,
    plan: str | None = None,
) -> str:
    """Resolves tax_use_class from one personal_use plan's annual day counts (see module docstring; plan
    None -> the first listed plan) -- the only scenario input it depends on (residency/purchase_price/manager
    don't affect day counts). annual_rented_days/annual_personal_days are computed from deck if not given --
    pass them through if a caller (compute_occupancy_classification) already has them, to avoid recomputing.
    """
    deck = deck if deck is not None else load_deck()
    if annual_rented_days is None:
        annual_rented_days = get_annual_rented_days(deck, plan)
    if annual_personal_days is None:
        annual_personal_days = get_annual_personal_days(deck, plan)

    rule = load_federal_layer().vacation_home
    if annual_rented_days <= rule["max_excluded_rented_days"]:
        return "personal_use"
    if annual_personal_days > max(rule["personal_days_floor"], rule["personal_fraction_of_rented_days"] * annual_rented_days):
        return "mixed_use"
    return "rental"


def compute_occupancy_classification(scenario: dict[str, Any], deck: dict[str, Any] | None = None) -> dict[str, Any]:
    """Computes both classifications for one scenario, plus the annual day counts tax_use_class was
    decided from (for transparency/printing -- see reporting.print_classification_report). Returns
    {"loan_occupancy_class", "tax_use_class", "annual_rented_days", "annual_personal_days",
    "personal_days_headroom" (personal days you could still add before the year tips into mixed_use: the
    280A limit max(floor, fraction x rented) minus personal days; negative = already over it; None for
    personal_use, where it doesn't apply)}. Day counts come from the scenario's personal_use_plan."""
    deck = deck if deck is not None else load_deck()
    plan = scenario["personal_use_plan"]
    annual_rented_days = get_annual_rented_days(deck, plan)
    annual_personal_days = get_annual_personal_days(deck, plan)
    tax_use_class = get_tax_use_class(deck, annual_rented_days, annual_personal_days)
    rule = load_federal_layer().vacation_home
    limit = max(rule["personal_days_floor"], rule["personal_fraction_of_rented_days"] * annual_rented_days)
    return {
        "loan_occupancy_class": get_loan_occupancy_class(scenario, deck),
        "tax_use_class": tax_use_class,
        "annual_rented_days": annual_rented_days,
        "annual_personal_days": annual_personal_days,
        "personal_days_headroom": None if tax_use_class == "personal_use" else limit - annual_personal_days,
    }
