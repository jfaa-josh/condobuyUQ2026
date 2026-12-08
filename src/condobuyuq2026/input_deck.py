"""VALIDATING every input -- the single source of truth for what a valid set of inputs is (a run's preflight and the
GUI's server check both use it). Field-by-field documentation: README.md, section 4 ("Input reference").

THE DECK SHAPE. The inputs as the validators and the stages read them (sections scenario, forecast_models,
derived_latents, acquisition, ...; sessions.to_deck builds it from the session format the GUI, saved sessions and
the shipped defaults/examples use; a run stores it as its inputs snapshot).
A scalar input is a WRAPPED leaf, `{kind: constant, value: ...}` or, for the scenario sweeps, `{kind: sweep,
values: [...]}`; compound inputs (market_value, hoa_dues_annual, insurance_annual, maintenance_annual,
special_assessment, utilities) carry a block-level `kind` naming their shape, checked by `_expect_kind`. Saved
sessions store the same inputs without the wrappers (sessions.to_deck / from_deck convert exactly).

GETTERS. One `get_*` function per section or block unwraps, validates and returns plain values (each docstring
lists what it returns). Getters raise ValueError with a message that STARTS with the field's dotted path (e.g.
"personal_use.plans[0].personal_use_days_by_month.feb: ..."), which is how the GUI puts each error next to its
field. Stages call the getters they need; nothing else reads the raw deck's wrapped values.

VALIDATE ONCE, UP FRONT. `validate_deck(deck)` runs every getter and returns every error (not just the first);
pipeline.run.preflight runs it before a run starts, and sessions.validate runs it for the GUI. Cross-field rules
live here too (e.g. sweep names must exist in rental_operations.managers / personal_use.plans, every `latent`
must name a founding process or a derived latent). The inputs of a switched-off part (renting out, the gift or
0% loan, the lease and alternate lodging under the invest_only comparison) are kept but not checked (`_when`).

Model fits are loaded by models.fits (not here): this module never touches the workspace.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any, cast


from condobuyuq2026.jurisdictions import available_jurisdictions, property_tax_states

DERIVED_LATENT_COMPONENTS = ("market", "home_price", "general")


def _constant(entry: dict[str, Any]) -> Any:
    """Unwraps a `{kind: constant, value}` deck leaf to its plain value."""
    if not isinstance(entry, dict) or entry.get("kind") != "constant":
        raise ValueError(f"expected a {{kind: constant, value}} entry, got {entry!r}")
    return entry["value"]


def _sweep(entry: dict[str, Any]) -> list[Any]:
    """Unwraps a `{kind: sweep, values}` deck leaf to its list of values."""
    if not isinstance(entry, dict) or entry.get("kind") != "sweep":
        raise ValueError(f"expected a {{kind: sweep, values}} entry, got {entry!r}")
    values = entry["values"]
    if not isinstance(values, list):
        raise ValueError(f"a sweep's values must be a list, got {values!r}")
    return values


def _is_number(value: Any) -> bool:
    """A real number (bool excluded -- YAML true/false aren't numbers here)."""
    return isinstance(value, int | float) and not isinstance(value, bool)


def _number(value: Any, where: str, *, minimum: float | None = None, above: float | None = None,
            below: float | None = None) -> float:
    """Validates a number (>= minimum, > above, < below when given) and returns it as a float."""
    if not _is_number(value):
        raise ValueError(f"{where}: expected a number, got {value!r}")
    if minimum is not None and value < minimum:
        raise ValueError(f"{where}: must be >= {minimum:g}, got {value!r}")
    if above is not None and value <= above:
        raise ValueError(f"{where}: must be > {above:g}, got {value!r}")
    if below is not None and value >= below:
        raise ValueError(f"{where}: must be < {below:g}, got {value!r}")
    return float(value)


def _whole(value: Any, where: str, *, minimum: int = 0, maximum: int | None = None) -> int:
    """Validates a whole number in [minimum, maximum] and returns it."""
    if not (isinstance(value, int) and not isinstance(value, bool)) or value < minimum or (maximum is not None and value > maximum):
        bound = f"{minimum}..{maximum}" if maximum is not None else f">= {minimum}"
        raise ValueError(f"{where}: must be a whole number {bound}, got {value!r}")
    return value


def _distinct(values: list[Any], where: str) -> None:
    """A sweep may not list a value twice (each combination is one scenario, keyed by its values)."""
    seen: list[Any] = []
    for value in values:
        if value in seen:
            raise ValueError(f"{where}: lists {value!r} twice")
        seen.append(value)


def _file_name(value: Any, where: str) -> str:
    """An input file's name (the file itself is checked when a run starts: pipeline.run.preflight)."""
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{where}: must name an input file, got {value!r}")
    return value


def known_latents(deck: dict[str, Any]) -> list[str]:
    """Every name a `latent` field may use: the founding processes, then the derived latents."""
    return [*DERIVED_LATENT_COMPONENTS, *(deck.get("derived_latents") or {})]


def _latent(name: Any, where: str, deck: dict[str, Any], extra: tuple[str, ...] = ()) -> str:
    """Validates a latent reference: one of known_latents(deck) (or `extra`, e.g. "none")."""
    allowed = [*known_latents(deck), *extra]
    if name not in allowed:
        raise ValueError(f"{where}: must be one of {', '.join(allowed)}, got {name!r}")
    return str(name)


def _expect_kind(entry: dict[str, Any], expected: str, where: str) -> None:
    """Validates a COMPOUND deck entry's own `kind` label (market_value, hoa_dues_annual, etc. --
    a whole multi-field sub-object, not a single scalar leaf the way _constant/_sweep's own `kind`
    is) actually matches the shape its own getter is about to read. Before 2026-09-29 these
    block-level `kind` tags were pure, UNCHECKED documentation -- and wrong at least once
    (market_value was labeled `kind: constant` despite being a multi-field stair-step config, not a
    single value, which is exactly the kind of mistake this catches going forward instead of
    silently reading a mislabeled block)."""
    actual = entry.get("kind")
    if actual != expected:
        raise ValueError(f"{where}: expected kind: {expected!r}, got {actual!r} -- deck entry shape looks wrong")


SCENARIO_COMPARISONS = ("rent_and_invest", "invest_only")
# Shown in the GUI but not built yet (needs inputs for more than one property): refused with a clear message.
SCENARIO_COMPARISONS_PLANNED = ("another_property",)
MAX_HORIZON_MONTHS = 600
_CLOSING_DATE = re.compile(r"^(\d{4})-(\d{2})$")


def get_scenario_options(deck: dict[str, Any]) -> dict[str, Any]:
    """The scenario's three fixed choices (not sweeps): {"comparison" (what buying is compared with:
    "rent_and_invest" = rent a place to live and invest the cash; "invest_only" = your housing doesn't change either
    way, so the other side only invests the cash -- no lease, and the buy side has no alternate lodging),
    "gift_or_loan" (bool: acquisition.gift_or_loan money is part of the purchase), "rental_property" (bool: the
    property is rented out; off = no rental income, no managers, no rental fits), "main_home" (bool: you'd live there
    as your main home -- only possible with the property's state as your tax home, so it applies to the comparisons
    with that tax home state; user 2026-12-08: it used to be implied by the tax home state alone)}."""
    scenario = deck["scenario"]
    comparison = _constant(scenario["comparison"])
    if comparison in SCENARIO_COMPARISONS_PLANNED:
        raise ValueError(f"scenario.comparison: {comparison!r} isn't built yet; pick one of {', '.join(SCENARIO_COMPARISONS)}")
    if comparison not in SCENARIO_COMPARISONS:
        raise ValueError(f"scenario.comparison: must be one of {', '.join(SCENARIO_COMPARISONS)}, got {comparison!r}")
    options: dict[str, Any] = {"comparison": comparison}
    for name in ("gift_or_loan", "rental_property", "main_home"):
        value = _constant(scenario[name])
        if not isinstance(value, bool):
            raise ValueError(f"scenario.{name}: must be true or false, got {value!r}")
        options[name] = value
    return options


def rental_enabled(deck: dict[str, Any]) -> bool:
    """scenario.rental_property: is the property rented out at all?"""
    return bool(get_scenario_options(deck)["rental_property"])


def gift_or_loan_enabled(deck: dict[str, Any]) -> bool:
    """scenario.gift_or_loan: is gift or 0% loan money part of the purchase?"""
    return bool(get_scenario_options(deck)["gift_or_loan"])


def get_comparison(deck: dict[str, Any]) -> str:
    """scenario.comparison (see get_scenario_options)."""
    return str(get_scenario_options(deck)["comparison"])


def _parse_closing_date(value: Any, where: str) -> dict[str, Any]:
    """'YYYY-MM' -> {"closing_date", "closing_month", "closing_year"}."""
    match = _CLOSING_DATE.match(value) if isinstance(value, str) else None
    month = int(match.group(2)) if match else 0
    year = int(match.group(1)) if match else 0
    if not match or not 1 <= month <= 12 or not 2000 <= year <= 2100:
        raise ValueError(f"{where}: must be a month and year from 2000-01 to 2100-12 (YYYY-MM), got {value!r}")
    return {"closing_date": value, "closing_month": month, "closing_year": year}


def get_closing_dates(deck: dict[str, Any]) -> list[dict[str, Any]]:
    """scenario.closing_date, a sweep of 'YYYY-MM' values (when you'd buy; month 0 of every month-indexed model).
    Returns [{"closing_date", "closing_month", "closing_year"}] in the order given."""
    values = _sweep(deck["scenario"]["closing_date"])
    if not values:
        raise ValueError("scenario.closing_date: must list at least one closing date")
    _distinct(values, "scenario.closing_date")
    return [_parse_closing_date(v, "scenario.closing_date") for v in values]


def get_closing_date(deck: dict[str, Any]) -> dict[str, int]:
    """THE closing date (TIMESTEP 0 for every month-indexed model, e.g. carrying_costs.project_market_value_schedule):
    {"closing_month", "closing_year"}. A deck comparing several closing dates is run once per date
    (pipeline.run, deck_for_closing), so the stages always see one; asking a deck with several raises."""
    dates = get_closing_dates(deck)
    if len(dates) != 1:
        raise ValueError("scenario.closing_date: this step needs ONE closing date; the run handles each in turn "
                         f"(input_deck.deck_for_closing), got {[d['closing_date'] for d in dates]}")
    return {"closing_month": dates[0]["closing_month"], "closing_year": dates[0]["closing_year"]}


def deck_for_closing(deck: dict[str, Any], closing_date: str) -> dict[str, Any]:
    """A copy of the deck with ONE closing date (scenario.closing_date = [closing_date]): what every stage of that
    closing date's scenarios sees (pipeline.run)."""
    copy = {**deck, "scenario": {**deck["scenario"], "closing_date": {"kind": "sweep", "values": [closing_date]}}}
    return copy


def get_horizon_months(deck: dict[str, Any]) -> list[int]:
    """scenario.horizon_months: how long you keep the property (or the investments), in whole months, 1 to
    MAX_HORIZON_MONTHS (the GUI enters years and months)."""
    horizons = _sweep(deck["scenario"]["horizon_months"])
    if not horizons:
        raise ValueError("scenario.horizon_months: must list at least one holding time")
    for h in horizons:
        _whole(h, "scenario.horizon_months", minimum=1, maximum=MAX_HORIZON_MONTHS)
    _distinct(horizons, "scenario.horizon_months")
    return [int(h) for h in horizons]


def get_scenarios(deck: dict[str, Any]) -> list[dict[str, Any]]:
    """Expands `scenario`'s sweeps -- closing_date x horizon_months x residency_state x purchase_price x
    gift_or_loan_repaid_at_sale (bool; only when scenario.gift_or_loan is on) x rental_manager (a name from
    rental_operations.managers; only when scenario.rental_property is on) x personal_use_plan (a name from
    personal_use.plans) -- into the full cartesian product of buy scenarios. Each dict also carries the fixed
    choices (comparison, gift_or_loan, rental_property), property_state and main_home (scenario.main_home AND this
    tax home state is the property's state), e.g.:

        {"alternative": "buy", "comparison": "rent_and_invest", "closing_date": "2026-10", "closing_month": 10,
         "closing_year": 2026, "horizon_months": 60, "residency_state": "FL", "property_state": "CO", "main_home": False,
         "purchase_price": 375000, "gift_or_loan": True, "gift_or_loan_repaid_at_sale": True,
         "rental_property": True, "rental_manager": "company_b", "personal_use_plan": "ski_and_summer"}

    With the gift/loan off, gift_or_loan_repaid_at_sale is None; with renting off, rental_manager is None.
    A scenario dict's "purchase_price" is what acquisition.compute_acquisition_costs and any other per-scenario
    computation reads.
    """

    scenario = deck["scenario"]
    options = get_scenario_options(deck)
    closings = get_closing_dates(deck)
    horizons = get_horizon_months(deck)
    states_with_data = sorted(available_jurisdictions())
    property_state = get_property_location(deck)["state"]
    residency_states = _sweep(scenario["residency_state"])
    if not residency_states or any(r not in states_with_data for r in residency_states):
        raise ValueError(f"scenario.residency_state: must list states with tax data ({', '.join(states_with_data)}), "
                         f"got {residency_states!r}")
    _distinct(residency_states, "scenario.residency_state")
    if options["main_home"] and property_state not in residency_states:
        raise ValueError(f"scenario.main_home: a main home needs {property_state} (the property's state) as a tax home "
                         "state; add it under tax home state, or switch Your main home off")
    prices = _sweep(scenario["purchase_price"])
    if not prices:
        raise ValueError("scenario.purchase_price: must list at least one price")
    for price in prices:
        _number(price, "scenario.purchase_price", above=0)
    _distinct(prices, "scenario.purchase_price")

    loan_repaid_values: list[Any] = [None]
    if options["gift_or_loan"]:
        loan_repaid_values = _sweep(scenario["gift_or_loan_repaid_at_sale"])
        if not loan_repaid_values or any(not isinstance(v, bool) for v in loan_repaid_values):
            raise ValueError(f"scenario.gift_or_loan_repaid_at_sale must list true and/or false, got {loan_repaid_values!r}")
        _distinct(loan_repaid_values, "scenario.gift_or_loan_repaid_at_sale")

    manager_values: list[Any] = [None]
    if options["rental_property"]:
        manager_values = _sweep(scenario["rental_manager"])
        manager_names = [m["name"] for m in get_rental_managers(deck)]
        if not manager_values or any(v not in manager_names for v in manager_values):
            raise ValueError(
                f"scenario.rental_manager must list names from rental_operations.managers ({', '.join(manager_names)}), "
                f"got {manager_values!r}"
            )
        _distinct(manager_values, "scenario.rental_manager")

    plan_values = _sweep(scenario["personal_use_plan"])
    plan_names = [p["name"] for p in get_personal_use_plans(deck)]
    if not plan_values or any(v not in plan_names for v in plan_values):
        raise ValueError(
            f"scenario.personal_use_plan must list names from personal_use.plans ({', '.join(plan_names)}), "
            f"got {plan_values!r}"
        )
    _distinct(plan_values, "scenario.personal_use_plan")

    return [
        {
            "alternative": "buy",
            "comparison": options["comparison"],
            **closing,
            "horizon_months": horizon_months,
            "residency_state": residency_state,
            "property_state": property_state,
            "main_home": options["main_home"] and residency_state == property_state,
            "purchase_price": purchase_price,
            "gift_or_loan": options["gift_or_loan"],
            "gift_or_loan_repaid_at_sale": repaid,
            "rental_property": options["rental_property"],
            "rental_manager": rental_manager,
            "personal_use_plan": personal_use_plan,
        }
        for closing in closings
        for horizon_months in horizons
        for residency_state in residency_states
        for purchase_price in prices
        for repaid in loan_repaid_values
        for rental_manager in manager_values
        for personal_use_plan in plan_values
    ]


# Listing-sheet facts kept for the user's records only (no number in the model depends on them).
PROPERTY_RECORD_FIELDS = ("address", "property_type", "bedrooms", "bathrooms", "square_feet", "year_built")
PROPERTY_TYPES = ("condo", "townhouse", "house", "other")


def get_property_records(deck: dict[str, Any]) -> dict[str, Any]:
    """The property's records-only facts (PROPERTY_RECORD_FIELDS): address (text, REQUIRED since 2026-12-07: the
    street address and unit, which names the runs), property_type (PROPERTY_TYPES), bedrooms, bathrooms,
    square_feet, year_built (numbers, each may be blank). No number in the model depends on them."""
    prop = deck["property"]
    address = _constant(prop["address"])
    if not isinstance(address, str) or not address.strip():
        raise ValueError("property.address: enter the street address (and unit, if any)")
    if len(address) > 120:
        raise ValueError(f"property.address: at most 120 characters, got {len(address)}")
    kind = _constant(prop["property_type"])
    if kind not in (*PROPERTY_TYPES, None, ""):
        raise ValueError(f"property.property_type: must be one of {', '.join(PROPERTY_TYPES)}, got {kind!r}")
    out: dict[str, Any] = {"address": address.strip(), "property_type": kind or None}
    for name, maximum in (("bedrooms", 100), ("bathrooms", 100), ("square_feet", 1_000_000), ("year_built", 2100)):
        value = _constant(prop[name])
        if value is not None and (not _is_number(value) or not 0 <= value <= maximum):
            raise ValueError(f"property.{name}: must be blank or a number from 0 to {maximum}, got {value!r}")
        out[name] = value
    return out


def get_property_address(deck: dict[str, Any]) -> str | None:
    """property.address, trimmed (None when blank or missing): what names a run (pipeline.run.execute_run)."""
    entry = (deck.get("property") or {}).get("address")
    address = _constant(entry) if isinstance(entry, dict) else None
    return address.strip() or None if isinstance(address, str) else None


def get_property_location(deck: dict[str, Any]) -> dict[str, str | None]:
    """Where the property is: property.state / county / municipality -> {"state", "county", "municipality"}
    (county/municipality None = that tax layer off). The state must have property-tax data; whether the county and
    town layers exist is checked when jurisdictions.load_tax_jurisdiction loads them."""
    prop = deck["property"]
    state = _constant(prop["state"])
    states = property_tax_states()
    if state not in states:
        raise ValueError(f"property.state: no property-tax data for {state!r} (states with it: {', '.join(states)}; "
                         "see src/condobuyuq2026/jurisdictions/data/README.md)")
    county = _constant(prop["county"]) or None
    municipality = _constant(prop["municipality"]) or None
    if municipality and not county:
        raise ValueError("property.municipality: a town needs its county selected too")
    return {"state": str(state), "county": str(county) if county else None,
            "municipality": str(municipality) if municipality else None}


def get_acquisition_inputs(deck: dict[str, Any]) -> dict[str, float]:
    """Unwraps `acquisition`'s own `kind: constant` fields to plain values -- everything except
    purchase_price, which is a discoverability stub only (the real value comes from a scenario's
    own "purchase_price", see get_scenarios). Returns:
    {"closing_costs_fixed_fees", "closing_costs_percent_of_price", "closing_costs_agent_fee_fraction",
    "building_fraction", "personal_cash_at_closing", "gift_or_loan", "initial_furnishing"}, straight off
    acquisition.purchase_closing_costs.fixed_fees/.percent_of_price/.agent_fee_percent_of_price (your agent's fee
    when you pay it, user 2026-12-08), property.percent_improved
    (the listing sheet's "% Improved", 0-100, returned as a 0-1 building_fraction -- the depreciable
    share), acquisition.personal_cash_at_closing, acquisition.gift_or_loan (0 when scenario.gift_or_loan is off:
    the amount is kept in the inputs but not used), acquisition.initial_furnishing respectively.
    total_cash_outlay (personal_cash_at_closing + gift_or_loan) is DERIVED, not read here -- see
    acquisition.compute_acquisition_costs.
    """

    acquisition = deck["acquisition"]
    closing_costs = acquisition["purchase_closing_costs"]
    where = "acquisition"
    return {
        "closing_costs_fixed_fees": _number(_constant(closing_costs["fixed_fees"]), f"{where}.purchase_closing_costs.fixed_fees", minimum=0),
        "closing_costs_percent_of_price": _fraction(_constant(closing_costs["percent_of_price"]),
                                                    f"{where}.purchase_closing_costs.percent_of_price", upper_inclusive=False),
        "closing_costs_agent_fee_fraction": _fraction(_constant(closing_costs["agent_fee_percent_of_price"]),
                                                      f"{where}.purchase_closing_costs.agent_fee_percent_of_price",
                                                      upper_inclusive=False),
        "building_fraction": _fraction(_constant(deck["property"]["percent_improved"]), "property.percent_improved",
                                       upper=100) / 100,
        "personal_cash_at_closing": _number(_constant(acquisition["personal_cash_at_closing"]), f"{where}.personal_cash_at_closing", minimum=0),
        "gift_or_loan": (_number(_constant(acquisition["gift_or_loan"]), f"{where}.gift_or_loan", minimum=0)
                         if gift_or_loan_enabled(deck) else 0.0),
        "initial_furnishing": _number(_constant(acquisition["initial_furnishing"]), f"{where}.initial_furnishing", minimum=0),
    }


LOAN_CLASSES = ("primary_residence", "second_home", "investment")
SELF_MANAGED_LOAN_CLASSES = ("second_home", "investment")
# fixed: an ordinary amortizing loan at the loan type's rate; interest_only: interest-only for the first years, then
# amortizing over the rest of the term; dscr: an investor loan qualified on the rental's income (rentals that aren't
# your main home only). An adjustable rate (arm) is shown in the GUI but not built.
LOAN_PRODUCTS = ("fixed", "interest_only", "dscr")
LOAN_PRODUCTS_PLANNED = ("arm",)


def get_financing_inputs(deck: dict[str, Any]) -> dict[str, Any]:
    """Unwraps `financing`'s own `kind: constant` fields to plain values. Returns
    {"mortgage_rate_primary_residence", "mortgage_rate_second_home", "mortgage_rate_investment",
    "non_warrantable_premium", "loan_term_years", "self_managed_rental_loan", "loan_product",
    "interest_only_years", "interest_only_rate_premium", "dscr_rate", "dscr_interest_only_years", "dscr_min_ratio",
    "points", "pmi_annual_rate"}. loan_occupancy_class itself is DERIVED, not read here -- see
    classification.get_loan_occupancy_class; which product a comparison gets is classification.get_loan_product.
    A DSCR loan is refused when no comparison can have one (the property isn't rented out, or every comparison is your
    main home)."""

    financing = deck["financing"]
    mortgage_rate = financing["mortgage_rate"]
    rates = {name: _number(_constant(mortgage_rate[name]), f"financing.mortgage_rate.{name}", minimum=0, below=1)
             for name in LOAN_CLASSES}
    term = _whole(_constant(financing["loan_term_years"]), "financing.loan_term_years", minimum=1, maximum=50)
    self_managed = _constant(financing["self_managed_rental_loan"])
    if self_managed not in SELF_MANAGED_LOAN_CLASSES:
        raise ValueError(f"financing.self_managed_rental_loan: must be one of {', '.join(SELF_MANAGED_LOAN_CLASSES)}, "
                         f"got {self_managed!r}")
    product = _constant(financing["loan_product"])
    if product in LOAN_PRODUCTS_PLANNED:
        raise ValueError(f"financing.loan_product: {product!r} isn't built yet; pick one of {', '.join(LOAN_PRODUCTS)}")
    if product not in LOAN_PRODUCTS:
        raise ValueError(f"financing.loan_product: must be one of {', '.join(LOAN_PRODUCTS)}, got {product!r}")
    interest_only, dscr = financing["interest_only"], financing["dscr"]
    io_years = _whole(_constant(interest_only["years"]), "financing.interest_only.years", minimum=1, maximum=term - 1) \
        if product == "interest_only" else _whole(_constant(interest_only["years"]), "financing.interest_only.years")
    dscr_io_years = _whole(_constant(dscr["interest_only_years"]), "financing.dscr.interest_only_years",
                           maximum=max(term - 1, 0))
    if product == "dscr":
        options = get_scenario_options(deck)
        if not options["rental_property"]:
            raise ValueError("financing.loan_product: a DSCR loan is for a property you rent out; switch Rental property "
                             "on, or pick another loan")
        property_state = get_property_location(deck)["state"]
        if options["main_home"] and all(r == property_state for r in _sweep(deck["scenario"]["residency_state"])):
            raise ValueError("financing.loan_product: a DSCR loan isn't for your main home, and every comparison is your "
                             "main home; pick another loan")
    return {
        "mortgage_rate_primary_residence": rates["primary_residence"],
        "mortgage_rate_second_home": rates["second_home"],
        "mortgage_rate_investment": rates["investment"],
        "non_warrantable_premium": _number(_constant(financing["non_warrantable_premium"]),
                                           "financing.non_warrantable_premium", minimum=0, below=1),
        "loan_term_years": term,
        "self_managed_rental_loan": self_managed,
        "loan_product": product,
        "interest_only_years": io_years,
        "interest_only_rate_premium": _number(_constant(interest_only["rate_premium"]),
                                              "financing.interest_only.rate_premium", minimum=0, below=1),
        "dscr_rate": _number(_constant(dscr["rate"]), "financing.dscr.rate", minimum=0, below=1),
        "dscr_interest_only_years": dscr_io_years,
        "dscr_min_ratio": _number(_constant(dscr["min_ratio"]), "financing.dscr.min_ratio", minimum=0, below=10),
        "points": _fraction(_constant(financing["points"]), "financing.points", upper=0.2),
        "pmi_annual_rate": _number(_constant(financing["pmi_annual_rate"]), "financing.pmi_annual_rate", minimum=0,
                                   below=0.1),
    }


RENTAL_SOURCE_KINDS = ("history", "estimate")
RENTAL_SOURCE_RESOLUTIONS = ("annual", "monthly")


def _fraction(value: Any, where: str, *, upper: float = 1.0, upper_inclusive: bool = True) -> float:
    """Validates a fraction in [0, upper] (or [0, upper) if not upper_inclusive) and returns it as a float."""
    if not _is_number(value):
        raise ValueError(f"{where}: expected a number, got {value!r}")
    ok = 0 <= value <= upper if upper_inclusive else 0 <= value < upper
    if not ok:
        bracket = "]" if upper_inclusive else ")"
        raise ValueError(f"{where}: must be in [0, {upper}{bracket}, got {value}")
    return float(value)


def get_rental_operations_inputs(deck: dict[str, Any]) -> dict[str, Any]:
    """Unwraps and validates `rental_operations`'s `kind: constant` fields (everything except
    `sources` and `managers`, see get_rental_operations_sources / get_rental_managers). Returns:
      occupancy_adr_correlation: in [-1, 1];
      adr_growth_latent: name of the derived latent that grows ADR."""

    rental_operations = deck["rental_operations"]
    where = "rental_operations"
    correlation = _constant(rental_operations["occupancy_adr_correlation"])
    if not _is_number(correlation) or not -1 <= correlation <= 1:
        raise ValueError(f"{where}.occupancy_adr_correlation: must be a number in [-1, 1], got {correlation!r}")
    return {
        "occupancy_adr_correlation": float(correlation),
        "adr_growth_latent": _latent(_constant(rental_operations["adr_growth_latent"]), f"{where}.adr_growth_latent", deck),
    }


MANAGED_BY_OPTIONS = ("self", "company")
_MANAGER_NAME_CHARS = set("abcdefghijklmnopqrstuvwxyz0123456789_")


def get_rental_managers(deck: dict[str, Any]) -> list[dict[str, Any]]:
    """Validates `rental_operations.managers` (the named fee options; scenario.rental_manager sweeps over
    their names). Returns a list of {"name", "managed_by" (self | company, read by
    classification.get_loan_occupancy_class), "channel_commission_fraction", "mgmt_fee_fraction" (both in
    [0, 1)), "keep_fraction" = (1 - channel_commission_fraction) x (1 - mgmt_fee_fraction), the share of
    gross rent you keep}. Names: lowercase letters, digits and _ (they go into results folder names)."""

    raw_managers = deck["rental_operations"].get("managers")
    if not isinstance(raw_managers, list) or not raw_managers:
        raise ValueError("rental_operations.managers: must be a non-empty list (see its deck comment)")
    managers, seen = [], set()
    for index, raw in enumerate(raw_managers):
        where = f"rental_operations.managers[{index}]"
        name = raw.get("name") if isinstance(raw, dict) else None
        if not isinstance(name, str) or not name or not set(name) <= _MANAGER_NAME_CHARS:
            raise ValueError(f"{where}.name: lowercase letters, digits and _ only (used in folder names), got {name!r}")
        if name in seen:
            raise ValueError(f"{where}.name: {name!r} is listed twice")
        seen.add(name)
        where = f"rental_operations.managers[{index}] ({name})"
        managed_by = raw.get("managed_by")
        if managed_by not in MANAGED_BY_OPTIONS:
            raise ValueError(f"{where}.managed_by: must be one of {MANAGED_BY_OPTIONS}, got {managed_by!r}")
        commission = _fraction(raw.get("channel_commission_fraction"), f"{where}.channel_commission_fraction",
                               upper_inclusive=False)
        fee = _fraction(raw.get("mgmt_fee_fraction"), f"{where}.mgmt_fee_fraction", upper_inclusive=False)
        managers.append({"name": name, "managed_by": managed_by, "channel_commission_fraction": commission,
                         "mgmt_fee_fraction": fee, "keep_fraction": (1 - commission) * (1 - fee)})
    return managers


def get_rental_manager(scenario: dict[str, Any], deck: dict[str, Any]) -> dict[str, Any]:
    """The rental_operations.managers entry scenario["rental_manager"] names (see get_rental_managers)."""
    by_name = {m["name"]: m for m in get_rental_managers(deck)}
    name = scenario["rental_manager"]
    if name not in by_name:
        raise ValueError(f"scenario rental_manager {name!r} isn't in rental_operations.managers ({', '.join(by_name)})")
    return by_name[name]


def _rental_observation(raw: Any, where: str) -> dict[str, float | None]:
    """Validates one {occupancy, adr} pair: occupancy in [0, 1]; adr > 0 when occupancy > 0 (no
    bookings -> no ADR, so adr must be null/omitted when occupancy is 0)."""
    if not isinstance(raw, dict):
        raise ValueError(f"{where}: expected {{occupancy, adr}}, got {raw!r}")
    occupancy = _fraction(raw.get("occupancy"), f"{where}.occupancy")
    adr = raw.get("adr")
    if occupancy == 0:
        if adr is not None:
            raise ValueError(f"{where}: occupancy is 0 (no bookings), so adr must be null, got {adr!r}")
        return {"occupancy": 0.0, "adr": None}
    if not _is_number(adr) or float(cast(float, adr)) <= 0:
        raise ValueError(f"{where}.adr: occupancy is {occupancy}, so adr must be a number > 0, got {adr!r}")
    return {"occupancy": occupancy, "adr": float(cast(float, adr))}


def get_rental_operations_sources(deck: dict[str, Any]) -> list[dict[str, Any]]:
    """Validates and normalizes `rental_operations.sources` (see that field's deck comment for what
    each field means). Returns EVERY source, included or not (the fit plots show excluded ones too),
    each as {"label", "include", "kind", "year", "resolution", "occupancy"/"adr" (annual only),
    "months" (monthly only: {month: {"occupancy", "adr" (None if no bookings)}}),
    "owner_nights_by_month" (history only, None if not given), "manager" (optional: the
    rental_operations.managers name whose performance/fees the source reflects, None if not given; used only
    by the manager comparison plot)}. Raises if no source is included."""

    raw_sources = deck["rental_operations"]["sources"]
    if not isinstance(raw_sources, list) or not raw_sources:
        raise ValueError("rental_operations.sources: must be a non-empty list (see its deck comment)")

    sources = []
    for index, raw in enumerate(raw_sources):
        label = raw.get("label") or f"source {index + 1}"
        where = f"rental_operations.sources[{index}] ({label})"
        include = raw.get("include", True)
        if not isinstance(include, bool):
            raise ValueError(f"{where}.include: must be true or false, got {include!r}")
        kind = raw.get("kind")
        if kind not in RENTAL_SOURCE_KINDS:
            raise ValueError(f"{where}.kind: must be one of {RENTAL_SOURCE_KINDS}, got {kind!r}")
        year = raw.get("year")
        if not isinstance(year, int) or isinstance(year, bool):
            raise ValueError(f"{where}.year: must be a whole year (e.g. 2025), got {year!r}")
        resolution = raw.get("resolution")
        if resolution not in RENTAL_SOURCE_RESOLUTIONS:
            raise ValueError(f"{where}.resolution: must be one of {RENTAL_SOURCE_RESOLUTIONS}, got {resolution!r}")

        source: dict[str, Any] = {"label": label, "include": include, "kind": kind, "year": year, "resolution": resolution}
        if resolution == "annual":
            source.update(_rental_observation(raw, where))
        else:
            months = raw.get("months")
            if not isinstance(months, dict) or set(months) != set(MONTH_KEYS):
                raise ValueError(f"{where}.months: must list all 12 months ({', '.join(MONTH_KEYS)})")
            source["months"] = {month: _rental_observation(months[month], f"{where}.months.{month}") for month in MONTH_KEYS}

        owner_nights = raw.get("owner_nights_by_month")
        if owner_nights is not None:
            if kind != "history":
                raise ValueError(f"{where}.owner_nights_by_month: only meaningful for kind: history")
            if not isinstance(owner_nights, dict) or set(owner_nights) != set(MONTH_KEYS):
                raise ValueError(f"{where}.owner_nights_by_month: must list all 12 months")
            for month in MONTH_KEYS:
                nights = owner_nights[month]
                if not _is_number(nights) or not 0 <= nights <= DAYS_IN_MONTH[month]:
                    raise ValueError(f"{where}.owner_nights_by_month.{month}: must be 0..{DAYS_IN_MONTH[month]}, got {nights!r}")
            owner_nights = {month: float(owner_nights[month]) for month in MONTH_KEYS}
        source["owner_nights_by_month"] = owner_nights
        manager = raw.get("manager")
        if manager is not None:
            names = [m["name"] for m in get_rental_managers(deck)]
            if manager not in names:
                raise ValueError(f"{where}.manager: must be one of rental_operations.managers ({', '.join(names)}), "
                                 f"got {manager!r}")
        source["manager"] = manager
        sources.append(source)

    if not any(source["include"] for source in sources):
        raise ValueError("rental_operations.sources: at least one source must have include: true")
    return sources


def get_personal_use_plans(deck: dict[str, Any]) -> list[dict[str, Any]]:
    """Validates `personal_use.plans` (the named personal-use options; scenario.personal_use_plan sweeps over
    their names, user 2026-11-30). Returns a list of {"name", "personal_use_days_by_month" ({month: days},
    each 0..days in that month, no leap-day February)}. Names: lowercase letters, digits and _ (they go into
    results folder names). The FIRST plan is the default for deck-wide figures that need one occupancy (the
    rental fit report, the manager comparison, utilities' `plan` calibration choice)."""

    raw_plans = deck["personal_use"].get("plans")
    if not isinstance(raw_plans, list) or not raw_plans:
        raise ValueError("personal_use.plans: must be a non-empty list (see its deck comment)")
    plans, seen = [], set()
    for index, raw in enumerate(raw_plans):
        where = f"personal_use.plans[{index}]"
        name = raw.get("name") if isinstance(raw, dict) else None
        if not isinstance(name, str) or not name or not set(name) <= _MANAGER_NAME_CHARS:
            raise ValueError(f"{where}.name: lowercase letters, digits and _ only (used in folder names), got {name!r}")
        if name in seen:
            raise ValueError(f"{where}.name: {name!r} is listed twice")
        seen.add(name)
        where = f"personal_use.plans[{index}] ({name})"
        days_by_month = raw.get("personal_use_days_by_month")
        if not isinstance(days_by_month, dict) or set(days_by_month) != set(MONTH_KEYS):
            raise ValueError(f"{where}.personal_use_days_by_month: must give all 12 months ({', '.join(MONTH_KEYS)})")
        days = {}
        for month in MONTH_KEYS:
            value = days_by_month[month]
            if not _is_number(value) or not 0 <= value <= DAYS_IN_MONTH[month]:
                raise ValueError(
                    f"{where}.personal_use_days_by_month.{month}: must be 0..{DAYS_IN_MONTH[month]}, got {value!r}"
                )
            days[month] = float(value)
        plans.append({"name": name, "personal_use_days_by_month": days})
    return plans


def get_personal_use_days_by_month(deck: dict[str, Any], plan: str | None = None) -> dict[str, float]:
    """{month: days} YOU stay in the unit under personal_use.plans' `plan` (a scenario's personal_use_plan);
    plan=None -> the FIRST listed plan (deck-wide figures, see get_personal_use_plans)."""
    plans = get_personal_use_plans(deck)
    if plan is None:
        return plans[0]["personal_use_days_by_month"]
    by_name = {p["name"]: p for p in plans}
    if plan not in by_name:
        raise ValueError(f"personal_use_plan {plan!r} isn't in personal_use.plans ({', '.join(by_name)})")
    return by_name[plan]["personal_use_days_by_month"]


def get_annual_personal_days(deck: dict[str, Any], plan: str | None = None) -> float:
    """That plan's personal days summed over the year (see get_personal_use_days_by_month). Used for
    occupancy/tax classification (classification.get_tax_use_class)."""
    return sum(get_personal_use_days_by_month(deck, plan).values())


def get_personal_use_inputs(deck: dict[str, Any], plan: str | None = None) -> dict[str, Any]:
    """Unwraps and validates section 8 (`personal_use`) for one plan (None -> the first). Returns:
      plan: the plan's name;
      personal_use_days_by_month: {month: days} (see get_personal_use_days_by_month);
      alternate_lodging_cost_by_month: {month: USD >= 0}, today's (closing-date) dollars, charged IN
        FULL every month as entered -- no proration by personal days or bookings (user decision,
        2026-11-23: the user works out what they'd really pay and enters that);
      alternate_lodging_growth_latent: name of the derived latent that grows it (resolved later by
        get_growth_fit)."""

    personal_use = deck["personal_use"]
    plan = plan if plan is not None else get_personal_use_plans(deck)[0]["name"]
    return {
        "plan": plan,
        "personal_use_days_by_month": get_personal_use_days_by_month(deck, plan),
        "alternate_lodging_cost_by_month": _monthly_costs(
            personal_use["alternate_lodging_cost_by_month"], "personal_use.alternate_lodging_cost_by_month"
        ),
        "alternate_lodging_growth_latent": _latent(_constant(personal_use["alternate_lodging_growth_latent"]),
                                                   "personal_use.alternate_lodging_growth_latent", deck),
    }


def get_rent_reference_inputs(deck: dict[str, Any]) -> dict[str, Any]:
    """Unwraps and validates section 10 (`rent_reference`). Returns:
      lease_cost_by_month: {month: USD >= 0}, today's (closing-date) dollars, all-in, charged IN FULL every
        month as entered (any lease arrangement -- 12-month, month to month, seasonal -- is expressed by the
        user's own month values);
      lease_growth_latent: name of the latent that grows it, ONCE A YEAR at each closing anniversary
        (resolved later by get_growth_fit)."""

    rent_reference = deck["rent_reference"]
    return {
        "lease_cost_by_month": _monthly_costs(rent_reference["lease_cost_by_month"], "rent_reference.lease_cost_by_month"),
        "lease_growth_latent": _latent(_constant(rent_reference["lease_growth_latent"]), "rent_reference.lease_growth_latent", deck),
    }


def _monthly_costs(entry: Any, where: str) -> dict[str, float]:
    """A `kind: constant` {month: USD/month} map: all 12 months, each a number >= 0."""
    costs = _constant(entry)
    if not isinstance(costs, dict) or set(costs) != set(MONTH_KEYS):
        raise ValueError(f"{where}: must list all 12 months ({', '.join(MONTH_KEYS)})")
    for month in MONTH_KEYS:
        if not _is_number(costs[month]) or costs[month] < 0:
            raise ValueError(f"{where}.{month}: must be a number >= 0 (USD/month), got {costs[month]!r}")
    return {month: float(costs[month]) for month in MONTH_KEYS}


def get_property_tax_inputs(deck: dict[str, Any]) -> dict[str, dict[str, float]]:
    """Unwraps `property.mill_levy` -- the parcel's own levies, one per component of
    the property state's property-tax model (CO: local, school), each a plain fraction >= 0. The
    mechanic itself (assessment rates, value reductions, classification) comes from the tax
    jurisdiction's state layer (jurisdictions.TaxJurisdiction.property_tax_model), which also checks the
    component names match. Returns {"mill_levies": {component: fraction}}. market_value has its own
    dedicated shape -- see get_market_value_config."""

    raw = deck["property"]["mill_levy"]
    mill_levies = {}
    for name, entry in raw.items():
        value = _constant(entry)
        if not _is_number(value) or value < 0:
            raise ValueError(f"property.mill_levy.{name} must be a number >= 0, got {value!r}")
        mill_levies[str(name)] = float(value)
    return {"mill_levies": mill_levies}


def get_hoa_dues_config(deck: dict[str, Any]) -> dict[str, Any]:
    """Unwraps carrying_costs.hoa_dues_annual's KNOWN-VALUE+GROWTH shape (REDESIGNED 2026-09-30 --
    see that field's own deck comment for the full reasoning). Two separate REAL truth inputs --
    `initial_annual_dues` (the regular monthly-billed dues, annualized) and
    `initial_annual_association_dues` (a separate once-a-year special charge) -- are COMBINED into
    ONE value (models.carrying_cost_priors.build_hoa_dues_prior_model) that gets grown/uncertain TOGETHER via
    `latent` (construction_cost)'s own fitted OU process: the user's own explicit call, so the
    association charge shares in the same growth and uncertainty as the rest instead of being frozen
    at today's dollar amount forever. No hand-elicited cv (0% uncertain at h=0, same role as
    market_value.initial_price) and NO floor/clamp of any kind (an earlier version of this design
    clipped the whole band at the initial value to enforce "dues only go up" -- the user correctly
    called this out as producing a mixed/censored shape, not a real lognormal one; removed entirely --
    a real lognormal, driven purely by construction_cost's own fitted drift, is trusted as-is).
    The two dues are property facts (property.hoa_annual_dues / property.hoa_annual_association_dues, since
    2026-12-07), and so is the once-a-year charge's billing month (property.hoa_association_month, a month key
    "jan".."dec", user 2026-12-07; it was always January before); the growth latent stays here. Returns
    {"initial_annual_dues", "initial_annual_association_dues", "association_month" (1-12), "latent"}."""

    where = "carrying_costs.hoa_dues_annual"
    entry = deck["carrying_costs"]["hoa_dues_annual"]
    _expect_kind(entry, "known_plus_growth", where)
    prop = deck["property"]
    return {
        "initial_annual_dues": _number(_constant(prop["hoa_annual_dues"]), "property.hoa_annual_dues", minimum=0),
        "initial_annual_association_dues": _number(_constant(prop["hoa_annual_association_dues"]),
                                                   "property.hoa_annual_association_dues", minimum=0),
        "association_month": _month_key(_constant(prop["hoa_association_month"]), "property.hoa_association_month"),
        "latent": _latent(entry["growth"]["latent"], f"{where}.growth.latent", deck),
    }


def get_insurance_config(deck: dict[str, Any]) -> dict[str, Any]:
    """Unwraps carrying_costs.insurance_annual's GUESS+GROWTH shape (REDESIGNED 2026-09-30: moved
    from a KNOWN-VALUE shape to the same shape maintenance_annual uses, per the user's own
    correction -- a real current insurance premium isn't actually known truth data the way
    hoa_dues_annual's dues are; it's an ESTIMATE, so there should be real point-in-time uncertainty
    about it too). `initial_guess_premium` is a genuine hand-elicited guess; its own point-uncertainty
    is DERIVED from `latent`'s own fitted process rather than a separately hand-picked cv -- see
    get_maintenance_config's own docstring for the exact reasoning, shared identically here (both
    built by models.carrying_cost_priors's shared _build_guess_plus_growth_model). Returns
    {"initial_guess_premium", "latent"}."""

    where = "carrying_costs.insurance_annual"
    entry = deck["carrying_costs"]["insurance_annual"]
    _expect_kind(entry, "guess_plus_growth", where)
    return {"initial_guess_premium": _number(entry["initial_guess_premium"], f"{where}.initial_guess_premium", above=0),
            "latent": _latent(entry["growth"]["latent"], f"{where}.growth.latent", deck)}


def get_maintenance_config(deck: dict[str, Any]) -> dict[str, Any]:
    """Unwraps carrying_costs.maintenance_annual's GUESS+GROWTH shape: there's no real truth data for
    TODAY's maintenance cost -- `initial_guess_mean` is a genuine hand-elicited guess, so there IS
    real point-in-time uncertainty about it. Rather than a separately hand-picked cv, that
    point-uncertainty is DERIVED from `latent`'s own fitted process (see models.carrying_cost_priors.
    _build_guess_plus_growth_model for the exact formula: the OU process's own marginal/stationary
    rate variance, sig^2*tau/2, applied as a CONSTANT extra_log_variance -- i.e. "how uncertain is a
    plausible guess about the level right now," not "how much does this compound over a 10-year
    horizon," which is what a naively-large cv would otherwise smuggle in). Returns
    {"initial_guess_mean", "latent"}."""

    where = "carrying_costs.maintenance_annual"
    entry = deck["carrying_costs"]["maintenance_annual"]
    _expect_kind(entry, "guess_plus_growth", where)
    return {"initial_guess_mean": _number(entry["initial_guess_mean"], f"{where}.initial_guess_mean", above=0),
            "latent": _latent(entry["growth"]["latent"], f"{where}.growth.latent", deck)}


def _month_key(value: Any, where: str) -> int:
    """A calendar month given as its key ("jan".."dec", MONTH_KEYS) -> 1..12."""
    if value not in MONTH_KEYS:
        raise ValueError(f"{where}: must be a month ({', '.join(MONTH_KEYS)}), got {value!r}")
    return MONTH_KEYS.index(value) + 1


def get_market_value_config(deck: dict[str, Any]) -> dict[str, Any]:
    """The assessor's value schedule: carrying_costs.property_tax.market_value's own shape (the reassessment cycle and
    the growth latent) plus the property fact property.assessor_values (user design 2026-12-07; it replaced the
    assessor's value at closing plus an optional CSV file of past values, and the first_reassessment_year input).

    property.assessor_values is a table [{year, value}], one row per reassessment: `year` is the year the value took
    effect (Colorado: odd years) and `value` the assessor's ACTUAL value, i.e. the county's estimate of market value
    as printed on the notice of valuation -- NOT the much smaller "assessed value" the tax step works out from it
    (jurisdictions/property_tax.py). The row in effect at closing (the latest year <= the closing year) is the value
    at closing, known exactly; every row up to it calibrates the forecast of later reassessments
    (models.market_value). Each row's averaging window follows from its year and the cycle length
    (models.market_value.reassessment_window). Validated against EVERY closing date: the cycle in effect at each one
    must be in the table (a closing after the next reassessment needs that year's value). Returns
    {"assessor_values": [{"year", "value"}] by year, "reassessment_frequency_years", "latent"}; see
    get_market_value_at_closing for the per-closing-date view the models use."""

    where = "carrying_costs.property_tax.market_value"
    entry = deck["carrying_costs"]["property_tax"]["market_value"]
    _expect_kind(entry, "market_value_schedule", where)
    frequency = _whole(entry["reassessment_frequency_years"], f"{where}.reassessment_frequency_years", minimum=1, maximum=10)
    rows = _constant(deck["property"]["assessor_values"])
    if not isinstance(rows, list) or not rows:
        raise ValueError("property.assessor_values: enter at least the assessor's value in effect at closing")
    values: list[dict[str, Any]] = []
    for i, row in enumerate(rows):
        at = f"property.assessor_values[{i}]"
        if not isinstance(row, dict):
            raise ValueError(f"{at}: expected {{year, value}}, got {row!r}")
        year = _whole(row.get("year"), f"{at}.year", minimum=1950, maximum=2100)
        values.append({"year": year, "value": _number(row.get("value"), f"{at}.value", above=0)})
    _distinct([v["year"] for v in values], "property.assessor_values (years)")
    values.sort(key=lambda v: v["year"])
    for closing in get_closing_dates(deck):
        _value_in_effect(values, frequency, closing["closing_year"], closing["closing_date"])
    return {"assessor_values": values, "reassessment_frequency_years": frequency,
            "latent": _latent(entry["latent"], f"{where}.latent", deck)}


def _value_in_effect(values: list[dict[str, Any]], frequency: int, closing_year: int, closing_date: str) -> dict[str, Any]:
    """The assessor_values row in effect at a closing in closing_year (the latest year <= it); an error when there's
    none, or when the next reassessment after it (year + frequency) is already in effect by then."""
    earlier = [v for v in values if v["year"] <= closing_year]
    if not earlier:
        raise ValueError(f"property.assessor_values: no value in effect at closing {closing_date} "
                         f"(the earliest year given is {values[0]['year']})")
    current = earlier[-1]
    if current["year"] + frequency <= closing_year:
        raise ValueError(f"property.assessor_values: closing {closing_date} falls after the {current['year'] + frequency} "
                         f"reassessment; add that year's value (the latest given is {current['year']})")
    return current


def get_market_value_at_closing(deck: dict[str, Any]) -> dict[str, Any]:
    """get_market_value_config for a deck with ONE closing date (what every stage sees), plus that closing's view:
    "initial_price" (the value in effect at closing, known exactly), "current_year" (the year it took effect),
    "first_reassessment_year" (years from the closing year to the next reassessment: current_year + frequency -
    closing_year, >= 1) and "history" (the rows up to and including the current one -- later rows are after
    closing and aren't used)."""
    config = get_market_value_config(deck)
    closing = get_closing_date(deck)
    year = closing["closing_year"]
    current = _value_in_effect(config["assessor_values"], config["reassessment_frequency_years"], year,
                               f"{year}-{closing['closing_month']:02d}")
    return {**config, "initial_price": current["value"], "current_year": current["year"],
            "first_reassessment_year": current["year"] + config["reassessment_frequency_years"] - year,
            "history": [v for v in config["assessor_values"] if v["year"] <= current["year"]]}


SPECIAL_ASSESSMENT_TIMINGS = ("uniform", "worst_case_year1")
SPECIAL_ASSESSMENT_NO_GROWTH = "none"


def get_special_assessment_config(deck: dict[str, Any]) -> dict[str, Any]:
    """Unwraps and VALIDATES carrying_costs.special_assessment's frequency_severity shape
    (redesigned 2026-11-22 from the old p x lognormal-severity mixture -- see the deck comment).
    Validated here, not later, because every bad value below would otherwise produce a silently
    wrong probability table rather than a crash: probabilities that don't sum to 1 make the whole
    cost distribution sum to something other than 100%, and a negative rate or amount has no
    meaning. Same "raise on an invalid deck state rather than guess" convention as
    get_derived_latents.

    Returns {"annual_rate", "size_scenarios" (list of {"label", "amount_today_usd", "probability"}),
    "latent" (a forecast_models/derived_latents key, or "none" for no size growth), "timing",
    "k_max"}."""

    where = "carrying_costs.special_assessment"
    entry = deck["carrying_costs"]["special_assessment"]
    _expect_kind(entry, "frequency_severity", where)

    annual_rate = entry["annual_rate"]
    if isinstance(annual_rate, bool) or not isinstance(annual_rate, int | float) or not annual_rate >= 0:
        raise ValueError(f"{where}.annual_rate must be a number >= 0, got {annual_rate!r}")

    scenarios = entry["size_scenarios"]
    if not isinstance(scenarios, list) or not scenarios:
        raise ValueError(f"{where}.size_scenarios must be a non-empty list")
    labels = [s.get("label") for s in scenarios]
    if any(not isinstance(label, str) or not label for label in labels) or len(set(labels)) != len(labels):
        raise ValueError(f"{where}.size_scenarios: every label must be a non-empty, unique string, got {labels!r}")
    for s in scenarios:
        for key in ("amount_today_usd", "probability"):
            value = s.get(key)
            if isinstance(value, bool) or not isinstance(value, int | float) or not value >= 0:
                raise ValueError(f"{where}.size_scenarios[{s['label']}].{key} must be a number >= 0, got {value!r}")
    probability_total = sum(s["probability"] for s in scenarios)
    if abs(probability_total - 1.0) > 1e-6:
        raise ValueError(
            f"{where}.size_scenarios probabilities must sum to 1 (they're conditional on an assessment "
            f"happening), got {probability_total}"
        )

    latent = entry["growth"]["latent"]
    known_latents = set(deck["forecast_models"]) | set(deck["derived_latents"]) | {SPECIAL_ASSESSMENT_NO_GROWTH}
    if latent not in known_latents:
        raise ValueError(f"{where}.growth.latent must be one of {sorted(known_latents)}, got {latent!r}")

    timing = entry["timing"]
    if timing not in SPECIAL_ASSESSMENT_TIMINGS:
        raise ValueError(f"{where}.timing must be one of {SPECIAL_ASSESSMENT_TIMINGS}, got {timing!r}")

    k_max = entry["k_max"]
    if isinstance(k_max, bool) or not isinstance(k_max, int) or k_max < 1:
        raise ValueError(f"{where}.k_max must be an integer >= 1, got {k_max!r}")

    return {
        "annual_rate": float(annual_rate),
        "size_scenarios": [
            {"label": s["label"], "amount_today_usd": float(s["amount_today_usd"]), "probability": float(s["probability"])}
            for s in scenarios
        ],
        "latent": latent,
        "timing": timing,
        "k_max": k_max,
    }


MONTH_KEYS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")
# Non-leap days per calendar month. February uses 28: leap years add one day every 4 years, a ~0.1%
# effect on annual figures, not worth modeling.
DAYS_IN_MONTH = dict(zip(MONTH_KEYS, (31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31), strict=True))
UTILITY_COMPONENTS = ("electric", "gas", "water", "sewer", "trash", "internet")
UTILITY_BILL_KINDS = ("history", "estimate")
UTILITIES_CALIBRATION_OCCUPANCY_FROM_PLAN = "plan"
# The same option's name before 2026-12-01 (kept readable so OLD runs' stored inputs still re-run).
UTILITIES_CALIBRATION_OCCUPANCY_LEGACY_PLAN = "deck"
UTILITIES_CALIBRATION_OCCUPANCY_FROM_HISTORY = "history"


def get_utilities_prior_config(deck: dict[str, Any]) -> dict[str, Any]:
    """Unwraps and VALIDATES carrying_costs.utilities' THREE-CATEGORY shape (redesigned 2026-11-22,
    replacing the temperature-sine seasonal shape -- see the deck comment and
    models.utilities.build_utilities_prior_model). Validated here because every bad value below
    would otherwise yield a silently wrong calibration rather than a crash (e.g. weights not summing
    to 1 would make year 1 no longer match the observed bill). heating_type itself is checked by
    models.utilities.resolve_heating_type, next to the HEATING_TYPES table it indexes (that table
    can't live here: carrying_costs imports this module, not the other way around).

    Returns {"bills" (every entry, included or not: {"label", "include", "kind" (history | estimate),
    "year", "average_monthly_cost"} in that year's dollars -- combined into one closing-date average by
    models.utilities.combine_utility_bills), "calibration_occupied_days_by_month" ("plan",
    "history" or a {month: days} dict; the old name "deck" is read as "plan"), "components" ({name: {"weight", "occupancy_fraction"}}, every name in
    UTILITY_COMPONENTS, missing ones filled with zeros), "heating_type", "heating_share",
    "occupied_setpoint_f", "vacant_setpoint_f", "daily_temperature_std_f", "additional_flat_monthly" (list of {"label",
    "amount_usd"}), "seasonal_data_source", "latent"}."""

    where = "carrying_costs.utilities"
    entry = deck["carrying_costs"]["utilities"]
    _expect_kind(entry, "three_category", where)

    raw_bills = entry.get("bills")
    if not isinstance(raw_bills, list) or not raw_bills:
        raise ValueError(f"{where}.bills must be a non-empty list (see its deck comment)")
    bills = []
    for index, raw in enumerate(raw_bills):
        label = raw.get("label") or f"bill {index + 1}"
        at = f"{where}.bills[{index}] ({label})"
        include = raw.get("include", True)
        if not isinstance(include, bool):
            raise ValueError(f"{at}.include: must be true or false, got {include!r}")
        kind = raw.get("kind")
        if kind not in UTILITY_BILL_KINDS:
            raise ValueError(f"{at}.kind: must be one of {UTILITY_BILL_KINDS}, got {kind!r}")
        year = raw.get("year")
        if not isinstance(year, int) or isinstance(year, bool):
            raise ValueError(f"{at}.year: must be a whole year (e.g. 2025), got {year!r}")
        cost = raw.get("average_monthly_cost")
        if not _is_number(cost) or not cost > 0:
            raise ValueError(f"{at}.average_monthly_cost must be a number > 0, got {cost!r}")
        bills.append({"label": label, "include": include, "kind": kind, "year": year,
                      "average_monthly_cost": float(cost)})
    if not any(b["include"] for b in bills):
        raise ValueError(f"{where}.bills: at least one entry must have include: true")

    calibration = entry["calibration_occupied_days_by_month"]
    if calibration == UTILITIES_CALIBRATION_OCCUPANCY_LEGACY_PLAN:
        calibration = UTILITIES_CALIBRATION_OCCUPANCY_FROM_PLAN
    if calibration not in (UTILITIES_CALIBRATION_OCCUPANCY_FROM_PLAN, UTILITIES_CALIBRATION_OCCUPANCY_FROM_HISTORY):
        if not isinstance(calibration, dict) or set(calibration) != set(MONTH_KEYS):
            raise ValueError(
                f"{where}.calibration_occupied_days_by_month must be 'plan', 'history' or a map of all 12 months "
                f"({', '.join(MONTH_KEYS)}), got {calibration!r}"
            )
        bad = {m: d for m, d in calibration.items() if not _is_number(d) or d < 0}
        if bad:
            raise ValueError(f"{where}.calibration_occupied_days_by_month: days must be numbers >= 0, got {bad}")
        calibration = {month: float(calibration[month]) for month in MONTH_KEYS}
    if calibration == UTILITIES_CALIBRATION_OCCUPANCY_FROM_HISTORY and not rental_enabled(deck):
        raise ValueError(f"{where}.calibration_occupied_days_by_month: 'history' reads the rental history, and this "
                         "property isn't rented out (scenario.rental_property); use 'plan' or enter the days")

    raw_components = entry["components"]
    unknown = set(raw_components) - set(UTILITY_COMPONENTS)
    if unknown:
        raise ValueError(f"{where}.components: unknown component(s) {sorted(unknown)}; allowed: {UTILITY_COMPONENTS}")
    components = {}
    for name in UTILITY_COMPONENTS:
        component = raw_components.get(name, {"weight": 0.0, "occupancy_fraction": 0.0})
        weight, fraction = component.get("weight"), component.get("occupancy_fraction")
        if not _is_number(weight) or weight < 0:
            raise ValueError(f"{where}.components.{name}.weight must be a number >= 0, got {weight!r}")
        if not _is_number(fraction) or not 0 <= fraction <= 1:
            raise ValueError(f"{where}.components.{name}.occupancy_fraction must be between 0 and 1, got {fraction!r}")
        components[name] = {"weight": float(weight), "occupancy_fraction": float(fraction)}
    weight_total = sum(c["weight"] for c in components.values())
    if abs(weight_total - 1.0) > 1e-6:
        raise ValueError(f"{where}.components weights must sum to 1, got {weight_total}")

    heating_share = entry["heating_share"]
    if not _is_number(heating_share) or not 0 <= heating_share < 1:
        raise ValueError(f"{where}.heating_share must be >= 0 and < 1, got {heating_share!r}")
    occupied_setpoint = entry["occupied_setpoint_f"]
    if not _is_number(occupied_setpoint):
        raise ValueError(f"{where}.occupied_setpoint_f must be a number, got {occupied_setpoint!r}")
    vacant_setpoint = entry["vacant_setpoint_f"]
    if not _is_number(vacant_setpoint) or vacant_setpoint > occupied_setpoint:
        raise ValueError(
            f"{where}.vacant_setpoint_f must be a number <= occupied_setpoint_f ({occupied_setpoint!r}), got {vacant_setpoint!r}"
        )
    temperature_std = entry["daily_temperature_std_f"]
    if not _is_number(temperature_std) or not temperature_std > 0:
        raise ValueError(f"{where}.daily_temperature_std_f must be a number > 0, got {temperature_std!r}")
    heating_type = _constant(deck["property"]["heating_type"])
    if not isinstance(heating_type, int) or isinstance(heating_type, bool):
        raise ValueError(f"property.heating_type must be an integer code, got {heating_type!r}")

    add_ons = entry.get("additional_flat_monthly") or []
    if not isinstance(add_ons, list):
        raise ValueError(f"{where}.additional_flat_monthly must be a list of {{label, amount_usd}}, got {add_ons!r}")
    labels = [a.get("label") for a in add_ons]
    if any(not isinstance(label, str) or not label for label in labels) or len(set(labels)) != len(labels):
        raise ValueError(f"{where}.additional_flat_monthly: labels must be non-empty and unique, got {labels!r}")
    for a in add_ons:
        if not _is_number(a.get("amount_usd")) or a["amount_usd"] < 0:
            raise ValueError(f"{where}.additional_flat_monthly[{a['label']}].amount_usd must be >= 0, got {a.get('amount_usd')!r}")

    latent = entry["growth"]["latent"]
    known_latents = set(deck["forecast_models"]) | set(deck["derived_latents"])
    if latent not in known_latents:
        raise ValueError(f"{where}.growth.latent must be one of {sorted(known_latents)}, got {latent!r}")

    return {
        "bills": bills,
        "calibration_occupied_days_by_month": calibration,
        "components": components,
        "heating_type": heating_type,
        "heating_share": float(heating_share),
        "occupied_setpoint_f": float(occupied_setpoint),
        "vacant_setpoint_f": float(vacant_setpoint),
        "daily_temperature_std_f": float(temperature_std),
        "additional_flat_monthly": [{"label": a["label"], "amount_usd": float(a["amount_usd"])} for a in add_ons],
        "seasonal_data_source": _file_name(entry["seasonal_data_source"], f"{where}.seasonal_data_source"),
        "latent": latent,
    }


TAX_FILING_STATUSES = ("mfj",)


def get_tax_jurisdiction_selection(deck: dict[str, Any]) -> dict[str, str | None]:
    """The tax layers below federal: the property's location (get_property_location) -> {"state", "county",
    "municipality"}. Before 2026-12-07 this was its own input (taxes.jurisdiction), kept equal to the property's
    state by hand."""
    return get_property_location(deck)


def get_taxes_inputs(deck: dict[str, Any]) -> dict[str, Any]:
    """Unwraps `taxes`' household facts (the law lives in src/condobuyuq2026/jurisdictions/data/, selected by
    get_tax_jurisdiction_selection). Returns {"jurisdiction" (see get_tax_jurisdiction_selection),
    "filing_status", "household_agi", "other_itemized_deductions", "other_salt_paid" (USD/year, >= 0),
    "average_guest_stay_nights" (> 0), "owner_materially_participates" (bool)}."""

    taxes = deck["taxes"]
    filing_status = _constant(taxes["filing_status"])
    if filing_status not in TAX_FILING_STATUSES:
        raise ValueError(f"taxes.filing_status must be one of {TAX_FILING_STATUSES}, got {filing_status!r}")
    dollars = {}
    for name in ("household_agi", "other_itemized_deductions", "other_salt_paid"):
        value = _constant(taxes[name])
        if not _is_number(value) or value < 0:
            raise ValueError(f"taxes.{name} must be a number >= 0 (USD/year), got {value!r}")
        dollars[name] = float(value)
    stay = _constant(taxes["average_guest_stay_nights"])
    if not _is_number(stay) or stay <= 0:
        raise ValueError(f"taxes.average_guest_stay_nights must be a number > 0, got {stay!r}")
    participates = _constant(taxes["owner_materially_participates"])
    if not isinstance(participates, bool):
        raise ValueError(f"taxes.owner_materially_participates must be true or false, got {participates!r}")
    return {
        "jurisdiction": get_tax_jurisdiction_selection(deck),
        "filing_status": filing_status,
        **dollars,
        "average_guest_stay_nights": float(stay),
        "owner_materially_participates": participates,
    }


def get_exit_inputs(deck: dict[str, Any]) -> dict[str, float]:
    """Unwraps `exit.selling_costs`' own `kind: constant` fields. Returns
    {"selling_costs_fixed_fees", "selling_costs_percent_of_price"}. exit_year/sale_price are
    DERIVED, not read here -- see carrying_costs.project_sale_price."""

    selling_costs = deck["exit"]["selling_costs"]
    return {
        "selling_costs_fixed_fees": _number(_constant(selling_costs["fixed_fees"]), "exit.selling_costs.fixed_fees", minimum=0),
        "selling_costs_percent_of_price": _fraction(_constant(selling_costs["percent_of_price"]),
                                                    "exit.selling_costs.percent_of_price", upper_inclusive=False),
    }


CAPITAL_MARKETS_ACCOUNTS = ("market", "cash")


def get_capital_markets_inputs(deck: dict[str, Any]) -> dict[str, Any]:
    """Unwraps and validates section 11 (`capital_markets`). Returns:
      initial_investment: acquisition.personal_cash_at_closing (USD; the stub in capital_markets only
        points there -- never gift_or_loan or total_cash_outlay, see the deck comment);
      allocation: {"market", "cash"} fractions >= 0 summing to 1;
      cash_yield: annual interest rate on the cash account (>= 0);
      dividend_paying_fraction (0-1) and dividend_yield (>= 0): effective dividend yield on the market
        account = paying_fraction x yield."""

    section = deck["capital_markets"]
    if _constant(section["initial_investment"]) is not None:
        raise ValueError(
            "capital_markets.initial_investment must stay null: the amount is acquisition.personal_cash_at_closing"
        )
    investment = get_acquisition_inputs(deck)["personal_cash_at_closing"]
    if not _is_number(investment) or investment < 0:
        raise ValueError(f"acquisition.personal_cash_at_closing must be a number >= 0, got {investment!r}")

    allocation = _constant(section["allocation"])
    if not isinstance(allocation, dict) or set(allocation) != set(CAPITAL_MARKETS_ACCOUNTS):
        raise ValueError(f"capital_markets.allocation must list exactly {CAPITAL_MARKETS_ACCOUNTS}")
    for account in CAPITAL_MARKETS_ACCOUNTS:
        if not _is_number(allocation[account]) or allocation[account] < 0:
            raise ValueError(f"capital_markets.allocation.{account} must be a number >= 0, got {allocation[account]!r}")
    if abs(sum(allocation.values()) - 1.0) > 1e-9:
        raise ValueError(f"capital_markets.allocation must add up to 1, got {sum(allocation.values()):g}")

    cash_yield = _constant(section["cash_yield"])
    paying = _constant(section["dividends"]["paying_fraction"])
    dividend_yield = _constant(section["dividends"]["yield"])
    if not _is_number(cash_yield) or cash_yield < 0:
        raise ValueError(f"capital_markets.cash_yield must be a number >= 0, got {cash_yield!r}")
    if not _is_number(paying) or not 0 <= paying <= 1:
        raise ValueError(f"capital_markets.dividends.paying_fraction must be 0..1, got {paying!r}")
    if not _is_number(dividend_yield) or dividend_yield < 0:
        raise ValueError(f"capital_markets.dividends.yield must be a number >= 0, got {dividend_yield!r}")
    return {
        "initial_investment": float(investment),
        "allocation": {account: float(allocation[account]) for account in CAPITAL_MARKETS_ACCOUNTS},
        "cash_yield": float(cash_yield),
        "dividend_paying_fraction": float(paying),
        "dividend_yield": float(dividend_yield),
    }


def get_report_quantiles(deck: dict[str, Any]) -> list[float]:
    """Returns run.report_quantiles (e.g. [0.1, 0.5, 0.9]), validated: at least 2 probabilities, each in
    (0, 1), strictly increasing. Only the FIRST and LAST are used (every reported band); the median is
    always reported separately. (May become a two-value report_band later -- see the deck note.)"""

    quantiles = _constant(deck["run"]["report_quantiles"])
    if (not isinstance(quantiles, list) or len(quantiles) < 2 or not all(_is_number(q) and 0 < q < 1 for q in quantiles)
            or any(b <= a for a, b in zip(quantiles, quantiles[1:], strict=False))):
        raise ValueError(f"run.report_quantiles must be >= 2 strictly increasing probabilities in (0, 1), got {quantiles!r}")
    return [float(q) for q in quantiles]


def get_report_band(deck: dict[str, Any]) -> tuple[float, float]:
    """(first, last) of run.report_quantiles: the reported uncertainty band."""
    quantiles = get_report_quantiles(deck)
    return quantiles[0], quantiles[-1]


def get_outer_band(deck: dict[str, Any]) -> tuple[float, float]:
    """run.outer_band (lo, hi): the wide reference band on every plot and ΔW's outer band. Validated: both in
    (0, 1), lo below report_quantiles' first value, hi above its last."""

    band = deck["run"]["outer_band"]
    lo, hi = _constant(band["lo"]), _constant(band["hi"])
    report_lo, report_hi = get_report_band(deck)
    if not (_is_number(lo) and _is_number(hi) and 0 < lo < report_lo and report_hi < hi < 1):
        raise ValueError(
            f"run.outer_band must satisfy 0 < lo < {report_lo:g} (report_quantiles' first) and "
            f"{report_hi:g} (its last) < hi < 1, got lo={lo!r}, hi={hi!r}"
        )
    return float(lo), float(hi)


def format_band(lo: float, hi: float) -> str:
    """'1-99%' style label for a probability band (plot legends and titles)."""
    return f"{lo * 100:g}-{hi * 100:g}%"


def get_solver_settings(deck: dict[str, Any]) -> dict[str, Any]:
    """run.solver, validated. Returns {"exit_price_integration_points" (int >= 5), "delta_w_moment_grouping_months"
    (int >= 1), "cornish_fisher_z_range" (float > check_z), "cornish_fisher_grid_points" (int >= 101),
    "cornish_fisher_check_z" (float, 0 < check_z < z_range)}. See the deck's comments for what each does."""

    solver = deck["run"]["solver"]
    cf = solver["cornish_fisher"]
    points = _constant(solver["exit_price_integration_points"])
    grouping = _constant(solver["delta_w_moment_grouping_months"])
    z_range, grid, check_z = _constant(cf["z_range"]), _constant(cf["grid_points"]), _constant(cf["check_z"])
    if not (isinstance(points, int) and not isinstance(points, bool) and points >= 5):
        raise ValueError(f"run.solver.exit_price_integration_points must be a whole number >= 5, got {points!r}")
    if not (isinstance(grouping, int) and not isinstance(grouping, bool) and grouping >= 1):
        raise ValueError(f"run.solver.delta_w_moment_grouping_months must be a whole number >= 1, got {grouping!r}")
    if not (isinstance(grid, int) and not isinstance(grid, bool) and grid >= 101):
        raise ValueError(f"run.solver.cornish_fisher.grid_points must be a whole number >= 101, got {grid!r}")
    if not (_is_number(z_range) and _is_number(check_z) and 0 < check_z < z_range):
        raise ValueError(
            f"run.solver.cornish_fisher needs 0 < check_z < z_range, got check_z={check_z!r}, z_range={z_range!r}"
        )
    return {
        "exit_price_integration_points": points,
        "delta_w_moment_grouping_months": grouping,
        "cornish_fisher_z_range": float(z_range),
        "cornish_fisher_grid_points": grid,
        "cornish_fisher_check_z": float(check_z),
    }


def get_warning_thresholds(deck: dict[str, Any]) -> dict[str, float]:
    """run.warning_thresholds, validated: {"special_assessment_tail": probability in (0, 1),
    "forecast_band_coverage": tolerance in (0, 1) -- how far (in probability points) a forecast model's actual
    coverage of its report band may stray from the band's width before the run warns}."""

    thresholds = deck["run"]["warning_thresholds"]
    tail = _constant(thresholds["special_assessment_tail"])
    coverage = _constant(thresholds["forecast_band_coverage"])
    if not (_is_number(tail) and 0 < tail < 1):
        raise ValueError(f"run.warning_thresholds.special_assessment_tail must be a probability in (0, 1), got {tail!r}")
    if not (_is_number(coverage) and 0 < coverage < 1):
        raise ValueError(f"run.warning_thresholds.forecast_band_coverage must be in (0, 1), got {coverage!r}")
    return {"special_assessment_tail": float(tail), "forecast_band_coverage": float(coverage)}


def get_build_horizon_months(deck: dict[str, Any]) -> int:
    """How far (months) the every-run model builds must project: the longest scenario.horizon_months in the
    sweep, rounded UP to whole years (the yearly models project year by year)."""

    return 12 * -(-max(get_horizon_months(deck)) // 12)


def get_forecast_model_name(name: str, deck: dict[str, Any]) -> str:
    """Returns forecast_models.<name>.model_name (e.g. "fred_denver_homes_1987_1_2026_8" for
    "home_price") -- the raw string identifying which model this founding process resolves to, for
    a caller that needs to locate that model's raw historical data (workspace/data/raw/<model_name>.csv, see
    data_sources.raw_csv_path) rather than its fitted OU parameters (see get_fitted_forecast_model
    for that). name must be one of DERIVED_LATENT_COMPONENTS -- a derived_latents entry has no raw
    data of its own (it's a synthetic weighted combination, not fetched from anywhere)."""

    model_name = deck["forecast_models"][name]["model_name"]
    if not isinstance(model_name, str) or not model_name:
        raise ValueError(f"forecast_models.{name}.model_name: must name a fitted model, got {model_name!r}")
    return model_name


def get_derived_latents(deck: dict[str, Any]) -> dict[str, dict[str, float]]:
    """Returns derived_latents.*.weights for every entry (construction_cost, insurance,
    maintenance, adr, utilities), keyed by entry name -> {"market": a, "home_price": b, "general":
    c} (see DERIVED_LATENT_COMPONENTS). Checks a^2+b^2+c^2 <= 1 for each -- the shortfall is that
    entry's own idiosyncratic share (see the deck's derived_latents section comment and README.md's
    "Derived latents"); raises clearly if violated,
    since a violation would make the idiosyncratic weight imaginary.
    """

    result: dict[str, dict[str, float]] = {}
    for name, entry in deck["derived_latents"].items():
        if name in DERIVED_LATENT_COMPONENTS:
            raise ValueError(f"derived_latents.{name}: that name is a founding process (forecast_models)")
        weights = {key: _number(entry["weights"][key], f"derived_latents.{name}.weights.{key}", minimum=-1)
                   for key in DERIVED_LATENT_COMPONENTS}
        sum_sq = sum(w**2 for w in weights.values())
        if sum_sq > 1:
            raise ValueError(
                f"derived_latents.{name}.weights has a^2+b^2+c^2={sum_sq!r} > 1 -- "
                "idiosyncratic share would be negative."
            )
        result[name] = weights
    return result


# ---------------------------------------------------------------------------------------------------
# Validating a whole deck (every getter; every error, not just the first)
# ---------------------------------------------------------------------------------------------------

# (the section an error belongs to when its message doesn't start with a field path, the getter)
def _when(enabled: Callable[[dict[str, Any]], bool], getter: Callable[[dict[str, Any]], Any]) -> Callable[[dict[str, Any]], Any]:
    """A validator that runs `getter` only when `enabled(deck)`: the inputs of a switched-off part (renting out,
    the gift/loan, the lease under invest_only) are kept but not checked."""
    return lambda deck: getter(deck) if enabled(deck) else None


def _rents_a_place(deck: dict[str, Any]) -> bool:
    return get_comparison(deck) == "rent_and_invest"


DECK_VALIDATORS: tuple[tuple[str, Callable[[dict[str, Any]], Any]], ...] = (
    ("scenario", get_scenario_options), ("scenario", get_scenarios), ("scenario.closing_date", get_closing_dates),
    ("property", get_property_records), ("property", get_property_location),
    ("forecast_models", lambda d: [get_forecast_model_name(n, d) for n in DERIVED_LATENT_COMPONENTS]),
    ("derived_latents", get_derived_latents),
    ("acquisition", get_acquisition_inputs), ("financing", get_financing_inputs),
    ("property.mill_levy", get_property_tax_inputs),
    ("carrying_costs.property_tax.market_value", get_market_value_config),
    ("carrying_costs.hoa_dues_annual", get_hoa_dues_config), ("carrying_costs.insurance_annual", get_insurance_config),
    ("carrying_costs.maintenance_annual", get_maintenance_config),
    ("carrying_costs.special_assessment", get_special_assessment_config),
    ("carrying_costs.utilities", get_utilities_prior_config),
    ("rental_operations", _when(rental_enabled, get_rental_operations_inputs)),
    ("rental_operations.managers", _when(rental_enabled, get_rental_managers)),
    ("rental_operations.sources", _when(rental_enabled, get_rental_operations_sources)),
    ("personal_use.plans", get_personal_use_plans),
    ("personal_use", _when(_rents_a_place, get_personal_use_inputs)),
    ("taxes", get_taxes_inputs),
    ("rent_reference", _when(_rents_a_place, get_rent_reference_inputs)),
    ("capital_markets", get_capital_markets_inputs),
    ("exit", get_exit_inputs),
    ("run.report_quantiles", get_report_quantiles), ("run.outer_band", get_outer_band),
    ("run.solver", get_solver_settings), ("run.warning_thresholds", get_warning_thresholds),
    ("scenario.horizon_months", get_horizon_months),
)

def input_warnings(deck: dict[str, Any]) -> list[dict[str, str]]:
    """Things worth knowing BEFORE a run that don't stop it, as [{"path", "message"}] (the GUI shows them beside
    the fields and above Run): _residency_warnings, _main_home_warnings and _down_payment_warnings. Invalid inputs
    give no warnings (their errors come first)."""
    out: list[dict[str, str]] = []
    for check in (_residency_warnings, _main_home_warnings, _down_payment_warnings):
        try:
            out += check(deck)
        except Exception:  # noqa: BLE001 -- invalid inputs: their errors are reported by validate_deck
            pass
    return out


def _residency_warnings(deck: dict[str, Any]) -> list[dict[str, str]]:
    """The tax-residency check (user design 2026-12-07: warn, never change or skip anything). A personal-use plan
    whose nights in the property reach the property state's statutory-residency days (e.g. Colorado: 183) makes any
    OTHER tax home doubtful for that plan. The program only knows a lower bound on your days in the state (nights in
    the property; other days there count too, and domicile is a separate test), so it can't decide residency for
    you. Runs show the same combinations with a badge (taxes.py's flag)."""
    from condobuyuq2026.jurisdictions import load_tax_jurisdiction  # here: jurisdictions loads layers on demand

    location = get_property_location(deck)
    homes = [r for r in _sweep(deck["scenario"]["residency_state"]) if r != location["state"]]
    plans = _sweep(deck["scenario"]["personal_use_plan"])
    if not homes or not plans:
        return []
    layer = load_tax_jurisdiction(location, location["state"]).property_state
    limit = layer.statutory_residency_days
    if limit is None:
        return []
    out = []
    for plan in plans:
        days = get_annual_personal_days(deck, plan)
        if days >= limit:
            out.append({"path": "scenario.residency_state", "message": (
                f"Plan {plan}: {days:g} nights a year in {layer.name}, and {layer.name} counts {limit:g} or more "
                f"days as a resident, so {' and '.join(homes)} as your tax home is doubtful with this plan. "
                "Those results get a badge.")})
    return out


MAIN_HOME_MIN_DAYS = 183  # a main home is where you live most of the year


def _main_home_warnings(deck: dict[str, Any]) -> list[dict[str, str]]:
    """scenario.main_home with a personal-use plan of fewer than MAIN_HOME_MIN_DAYS nights a year: lenders (a main-
    home loan expects you to live there) and the home-sale exclusion (2 of the last 5 years lived in) both doubt it."""
    if not get_scenario_options(deck)["main_home"]:
        return []
    out = []
    for plan in _sweep(deck["scenario"]["personal_use_plan"]):
        days = get_annual_personal_days(deck, plan)
        if days < MAIN_HOME_MIN_DAYS:
            out.append({"path": "scenario.main_home", "message": (
                f"Plan {plan}: {days:g} nights a year there. A main home is where you live most of the year; with this "
                "plan a lender may not give a main-home loan, and the home-sale tax exclusion may not apply.")})
    return out


def loan_classes_and_products(deck: dict[str, Any]) -> list[tuple[str, str, str]]:
    """Every (tax home state, loan type, loan product) the comparisons can have -- the same rules as
    classification.get_loan_occupancy_class / get_loan_product, for checks before a run."""
    options = get_scenario_options(deck)
    financing = get_financing_inputs(deck)
    property_state = get_property_location(deck)["state"]
    managers = {m["name"]: m["managed_by"] for m in get_rental_managers(deck)} if options["rental_property"] else {}
    out = []
    for residency in _sweep(deck["scenario"]["residency_state"]):
        main_home = options["main_home"] and residency == property_state
        if main_home:
            classes = ["primary_residence"]
        elif not options["rental_property"]:
            classes = ["second_home"]
        else:
            classes = sorted({"investment" if managers[name] == "company" else financing["self_managed_rental_loan"]
                              for name in _sweep(deck["scenario"]["rental_manager"])})
        product = financing["loan_product"]
        if product == "dscr" and (main_home or not options["rental_property"]):
            product = "fixed"
        out += [(residency, loan_class, product) for loan_class in classes]
    return out


def _down_payment_warnings(deck: dict[str, Any]) -> list[dict[str, str]]:
    """A down payment (1 - loan / price) below the usual lender minimum for a loan the comparisons can have
    (financing.MIN_DOWN_PAYMENT), per price."""
    from condobuyuq2026.acquisition import loan_for_price
    from condobuyuq2026.financing import LOAN_PRODUCT_NAMES, LOAN_TYPE_NAMES, MIN_DOWN_PAYMENT

    acquisition = get_acquisition_inputs(deck)
    points = float(get_financing_inputs(deck)["points"])
    cash = acquisition["personal_cash_at_closing"] + acquisition["gift_or_loan"]
    out, seen = [], set()
    for _, loan_class, product in loan_classes_and_products(deck):
        minimum = MIN_DOWN_PAYMENT.get((product, loan_class))
        if minimum is None or (loan_class, product) in seen:
            continue
        seen.add((loan_class, product))
        short = []
        for price in _sweep(deck["scenario"]["purchase_price"]):
            closing = (acquisition["closing_costs_fixed_fees"] + (acquisition["closing_costs_percent_of_price"]
                       + acquisition["closing_costs_agent_fee_fraction"]) * price)
            down = 1 - loan_for_price(price, closing, cash, points) / price
            if down < minimum - 1e-9:
                short.append(f"${price:,.0f} ({down:.1%})")
        if short:
            out.append({"path": "acquisition.personal_cash_at_closing", "message": (
                f"Down payment below the usual {minimum:.0%} for a {LOAN_PRODUCT_NAMES[product]} "
                f"{LOAN_TYPE_NAMES[loan_class]} loan at {', '.join(short)}: a lender may not approve it. "
                "(Down payment = 1 − loan ÷ price; the closing costs and points are in the loan here.)")})
    return out


_FIELD_PATH = re.compile(r"([A-Za-z_]\w*(?:\.\w+|\[\d+\])+)")


def validate_deck(deck: dict[str, Any]) -> list[dict[str, str]]:
    """Every validation error in a deck, as [{"path", "message"}] (empty = valid): each getter in DECK_VALIDATORS
    run once. "path" is the field path the message starts with (names in parentheses dropped, e.g.
    "personal_use.plans[0].personal_use_days_by_month.feb"), else the getter's section. A missing field or a value of
    the wrong shape (any exception, not just ValueError) is reported the same way, never raised."""
    if not isinstance(deck, dict):
        return [{"path": "", "message": f"the inputs must be a mapping of sections, got {type(deck).__name__}"}]
    errors: list[dict[str, str]] = []
    seen: set[str] = set()
    for section, validator in DECK_VALIDATORS:
        try:
            validator(deck)
        except KeyError as error:
            message = f"{section}: missing field {error}"
        except (ValueError, TypeError) as error:
            message = str(error)
        except Exception as error:  # noqa: BLE001 -- a malformed value must become a message, never a crash
            message = f"{section}: malformed input ({type(error).__name__}: {error})"
        else:
            continue
        match = _FIELD_PATH.match(re.sub(r" \([^)]*\)", "", message))
        if message not in seen:
            seen.add(message)
            errors.append({"path": match.group(1) if match else section, "message": message})
    return errors
