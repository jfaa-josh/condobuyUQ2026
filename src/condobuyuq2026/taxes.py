"""Computes the incremental tax effects of the buy-vs-rent choice: ONLY taxes caused by the real-estate
decision itself (rental income, depreciation, mortgage interest / property tax deductions, the sale).

HOW: each year, the household's whole federal + state income tax is computed twice from
taxes.household_agi and the household's other deductions -- once WITHOUT the condo and once WITH it --
and the difference is the condo's effect (see _household_tax). So bracket jumps, capital-gain
stacking (0/15/20%), the 3.8% NIIT, itemizing vs. the standard deduction, and the SALT cap all come out
of the tables rather than a hand-set marginal rate.

THE LAW comes from the selected tax jurisdiction (jurisdictions.load_tax_jurisdiction: federal + the
property's state + county + municipality data files under src/condobuyuq2026/jurisdictions/data/, plus the residence
state). This module holds no statutory numbers of its own.

PER-YEAR PROPERTY ITEMS (compute_owner_tax_schedule), by tax_use_class (read from
scenario["classification"], never recomputed; held constant across years):
- r = rented / (rented + personal) days splits shared costs (vacant days don't count, IRS method).
- rental: depreciation r x full; net = rent - r x (interest + property tax + shared) - fees - depr.
  A loss is passive unless the federal passive rules say otherwise (average_guest_stay_nights,
  owner_materially_participates): suspended and carried to the sale, released in full then. The
  personal share of mortgage interest is NOT deductible (not a qualified residence); the personal share
  of property tax is (SALT).
- mixed_use (a residence under 280A): deductions capped at rent in the 280A order (interest/tax +
  fees, then operating costs, then depreciation), the excess carried forward and lost at sale. The
  personal shares of interest and property tax are itemized deductions.
- personal_use (rented <= 14 days): rent excluded; interest and property tax are itemized deductions.
"Interest" includes the loan points' deduction (financing.add_points_deduction: all in year 1 for your main home,
otherwise spread over the term with the rest at the sale). Mortgage insurance (PMI) is treated like interest: the
rental share is a rental expense; the personal share is an itemized deduction (2026 on, with the AGI phase-out in
federal.yaml's mortgage_insurance), when the personal share of interest is.
Depreciable basis = (purchase price + closing costs) x building_fraction (acquisition.percent_improved),
over the federal period for the average stay (39 yr if transient, else 27.5).

SALE (compute_owner_sale_tax / owner_sale_tax_function): taxed as an increment on top of the final
year's return, at the EXPECTED sale price (carrying_costs.project_sale_price's mean, since 2026-11-25; it
was the median) -- the same convention as every other tax here and as the portfolio's sale. exit.py
evaluates it at other prices too, for net equity's exact bands and mean.
  TWO PARTS (IRS Pub. 527: a unit used for both rental and personal purposes is treated as two
  properties), split by the rental share r (the same rented / (rented + personal) days split as the
  yearly schedule; personal_use class -> r = 0, the whole unit is a personal residence). The rental part
  carries all the depreciation taken:
    rental gain   = r x (net proceeds - cost basis) + depreciation taken
    personal gain = (1 - r) x (net proceeds - cost basis)
  GAINS. Held MORE than 12 months (federal.yaml property_sale): the rental part's gain up to the
  depreciation taken is recapture (unrecaptured 1250, ordinary rates capped at 25%); the rest of both
  parts' gains is long-term, less the section 121 exclusion (only if it's your main home --
  scenario.main_home, via classification -- AND held >= the federal minimum years; never the depreciation). Held 12 months or
  less (a 1-year horizon sells at exactly month 12): the WHOLE gain is short-term, at ordinary rates.
  LOSSES. The personal part's loss is NOT deductible (a personal loss). The rental part's loss is an
  ORDINARY loss in the sale year (IRS Pub. 544: real property used in a business and held more than a
  year is section 1231 property, and a net 1231 loss is ordinary; held a year or less, depreciable
  business property isn't a capital asset, so the loss is ordinary too). No $3,000 cap, and as a full
  disposition the passive rules don't hold it back. No section 1231 five-year lookback (the household is
  assumed to have no other 1231 activity). A loss can make the sale's tax effect NEGATIVE (a saving).
  Also: released suspended passive losses (an ordinary loss); 280A carryforwards are lost.
  Engine items: recapture -> unrecaptured_1250; long-term -> ltcg; short-term gain and the ordinary loss
  -> rental_income (ordinary, property-source, net investment income for NIIT).

CARRYING COSTS (property tax and the shared expenses): each year's EXPECTED (mean) amounts, the
carrying-cost schedule's "_mean" columns (since 2026-11-28; they were medians, 0-3% lower).

gross_rent: each year's EXPECTED (mean) gross rental revenue from scenario["rental_operations"],
before lodging tax (guest-paid) and fees. Taxes are POINT estimates on these means; propagating revenue
uncertainty through the nonlinear tax rules is a later (ΔW-stage) concern.

Tax year for scenario year n = closing_year + n - 1.

THE RENT BRANCH (compute_renter_taxes): renting itself has no tax effect (rent isn't deductible), but the
invested portfolio (capital_markets, section 11) does. investment_income_tax / investment_sale_tax tax its
interest (ordinary), qualified dividends and sale gain (long-term rates + NIIT) with the same
with-minus-without engine. Investment income is NOT property-source income: a nonresident of the property
state pays that state nothing on it; the residence state taxes it.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pandas as pd

from condobuyuq2026.context import RunContext
from condobuyuq2026.carrying_costs import project_sale_price
from condobuyuq2026.horizon import holding_years, year_end_month, year_fraction
from condobuyuq2026.input_deck import (
    get_acquisition_inputs,
    get_closing_date,
    get_exit_inputs,
    get_taxes_inputs,
)
from condobuyuq2026.jurisdictions import TaxJurisdiction, load_tax_jurisdiction

NO_PROPERTY: dict[str, float] = {
    "rental_income": 0.0,
    "itemized_interest": 0.0,
    "itemized_mortgage_insurance": 0.0,
    "personal_property_tax": 0.0,
    "ltcg": 0.0,
    "unrecaptured_1250": 0.0,
    # The rent branch's portfolio (section 11); never property-source income.
    "interest_income": 0.0,
    "qualified_dividends": 0.0,
    "investment_ltcg": 0.0,
}


# The portfolio items (rent branch: section 11; buy branch: the ΔW difference fund when it holds it).
INVESTMENT_ITEMS = ("interest_income", "qualified_dividends", "investment_ltcg")


def get_scenario_tax_jurisdiction(scenario: dict[str, Any], ctx: RunContext) -> TaxJurisdiction:
    """The composed tax layers for this scenario: the deck's taxes.jurisdiction + the scenario's
    residency_state as the residence state."""
    deck = ctx.deck
    return load_tax_jurisdiction(get_taxes_inputs(deck)["jurisdiction"], scenario["residency_state"])


def gross_rent_by_year(scenario: dict[str, Any], ctx: RunContext) -> pd.Series:
    """Expected (mean) gross rental revenue per scenario year, pre-lodging-tax, from
    scenario["rental_operations"] (must have run)."""
    rental_operations = scenario["rental_operations"]
    return rental_operations["annual"]["gross_mean"]


def estimate_sale_proceeds(sale_price: float, ctx: RunContext) -> dict[str, float]:
    """selling_costs_total = exit.selling_costs.fixed_fees + percent_of_price * sale_price (the deck's
    own composite-cost pattern); net_sale_proceeds = sale_price - selling_costs_total."""
    deck = ctx.deck
    exit_inputs = get_exit_inputs(deck)
    selling_costs_total = (
        exit_inputs["selling_costs_fixed_fees"] + exit_inputs["selling_costs_percent_of_price"] * sale_price
    )
    return {
        "sale_price": sale_price,
        "selling_costs_total": selling_costs_total,
        "net_sale_proceeds": sale_price - selling_costs_total,
    }


def _annual_schedule_total(scenario: dict[str, Any], horizon_months: int, columns: tuple[str, ...]) -> list[float]:
    """Resamples scenario["financing"]["amortization_schedule"] (monthly, h_months=0..horizon_months) into one total
    of `columns` per holding year -- year n covers h_months (n-1)*12+1 .. min(n*12, horizon_months) (h=0 is loan
    origination, nothing paid yet). A column an older run's schedule lacks counts as 0."""
    schedule = scenario["financing"]["amortization_schedule"]
    present = [c for c in columns if c in schedule.columns]
    total = schedule[present].sum(axis=1) if present else schedule["interest"] * 0.0
    return [float(total.loc[(year - 1) * 12 + 1 : year_end_month(year, horizon_months)].sum())
            for year in holding_years(horizon_months)]


def _annual_mortgage_interest(scenario: dict[str, Any], horizon_months: int) -> list[float]:
    """The deductible interest per holding year: the interest paid plus the loan points' deduction."""
    return _annual_schedule_total(scenario, horizon_months, ("interest", "points_deduction"))


def _household_tax(
    jurisdiction: TaxJurisdiction, taxes_inputs: dict[str, Any], tax_year: int, items: dict[str, float]
) -> dict[str, float]:
    """The household's whole-return income tax for one year with the given property items (NO_PROPERTY
    for the baseline). items: rental_income (ordinary, in AGI; negative only for an allowed loss),
    itemized_interest (deductible mortgage interest), personal_property_tax (SALT-eligible),
    ltcg (long-term gain), unrecaptured_1250 (recaptured depreciation); and the portfolio's
    interest_income (ordinary), qualified_dividends and investment_ltcg (both at long-term rates), which
    are investment income for NIIT but NOT property-source income for the state apportionment. Returns
    {"federal", "property_state", "residence_state", "total", "itemizes", "taxable_income", "agi"}."""
    federal = jurisdiction.federal
    property_income = items["rental_income"] + items["ltcg"] + items["unrecaptured_1250"]
    dividends_and_gains = items.get("qualified_dividends", 0.0) + items.get("investment_ltcg", 0.0)
    investment_income = items.get("interest_income", 0.0) + dividends_and_gains
    agi = taxes_inputs["household_agi"] + property_income + investment_income
    salt = min(federal.salt_cap(tax_year, agi), taxes_inputs["other_salt_paid"] + items["personal_property_tax"])
    mortgage_insurance = items.get("itemized_mortgage_insurance", 0.0)
    if mortgage_insurance:
        mortgage_insurance *= federal.mortgage_insurance_deductible_fraction(tax_year, agi)
    itemized = taxes_inputs["other_itemized_deductions"] + items["itemized_interest"] + mortgage_insurance + salt
    deduction = max(federal.standard_deduction, itemized)
    taxable_income = max(0.0, agi - deduction)
    federal_tax = federal.income_tax(
        taxable_income, items["ltcg"] + dividends_and_gains, items["unrecaptured_1250"]
    ) + federal.niit(max(0.0, property_income) + max(0.0, investment_income), agi)
    state = jurisdiction.state_income_taxes(taxable_income, agi, property_income, tax_year)
    return {
        "federal": federal_tax,
        "property_state": state["property_state"],
        "residence_state": state["residence_state"],
        "total": federal_tax + state["property_state"] + state["residence_state"],
        "itemizes": float(itemized > federal.standard_deduction),
        "taxable_income": taxable_income,
        "agi": agi,
    }


def _tax_effect(
    jurisdiction: TaxJurisdiction,
    taxes_inputs: dict[str, Any],
    tax_year: int,
    with_items: dict[str, float],
    without_items: dict[str, float] = NO_PROPERTY,
) -> dict[str, float]:
    """with - without, per tax line; plus whether the household itemizes in the WITH case."""
    with_tax = _household_tax(jurisdiction, taxes_inputs, tax_year, with_items)
    without_tax = _household_tax(jurisdiction, taxes_inputs, tax_year, without_items)
    effect = {
        line: with_tax[line] - without_tax[line] for line in ("federal", "property_state", "residence_state", "total")
    }
    effect["itemizes"] = with_tax["itemizes"]
    return effect


def tax_effect(
    jurisdiction: TaxJurisdiction,
    taxes_inputs: dict[str, Any],
    tax_year: int,
    with_items: dict[str, float],
    without_items: dict[str, float] = NO_PROPERTY,
) -> dict[str, float]:
    """Public: the household's tax with `with_items` minus with `without_items` (federal, property_state,
    residence_state, total, itemizes) -- for stages that stack their own items on another stage's (delta_w's
    difference fund on top of the section 11 portfolio)."""
    return _tax_effect(jurisdiction, taxes_inputs, tax_year, with_items, without_items)


def tax_rules_applied(scenario: dict[str, Any], ctx: RunContext) -> dict[str, Any]:
    """The derived rules this scenario's taxes use (for the schedule and the report): use class,
    depreciation period, passive status, and the shares/basis they act on."""
    deck = ctx.deck
    taxes_inputs = get_taxes_inputs(deck)
    federal = get_scenario_tax_jurisdiction(scenario, ctx).federal
    classification = scenario["classification"]
    rented, personal = classification["annual_rented_days"], classification["annual_personal_days"]
    used = rented + personal
    tax_use_class = classification["tax_use_class"]
    stay = taxes_inputs["average_guest_stay_nights"]
    cost_basis = scenario["acquisition"]["purchase_price"] + scenario["acquisition"]["closing_costs_total"]
    depreciation_years = federal.depreciation_years(stay)
    building_fraction = get_acquisition_inputs(deck)["building_fraction"]
    return {
        "tax_use_class": tax_use_class,
        "rental_share": rented / used if used else 0.0,
        "average_guest_stay_nights": stay,
        "depreciation_years": depreciation_years,
        "annual_depreciation_full": cost_basis * building_fraction / depreciation_years,
        "building_fraction": building_fraction,
        "cost_basis": cost_basis,
        "passive_status": (
            federal.passive_status(stay, taxes_inputs["owner_materially_participates"])
            if tax_use_class == "rental"
            else "n/a"
        ),
        "personal_interest_deductible": tax_use_class in federal.qualified_residence_interest_classes,
    }


def compute_owner_tax_schedule(
    scenario: dict[str, Any],
    ctx: RunContext,
    investment_income_by_year: dict[int, dict[str, float]] | None = None,
) -> pd.DataFrame:
    """Per-holding-year OWN-tenure tax effects over scenario["horizon_months"] (a short final year counts only its
    months: its rent, costs and interest are already partial, and its depreciation is prorated; see the module
    docstring for the
    rules by use class). Threads depreciation taken, suspended passive losses, and 280A carryforwards
    through the loop as CUMULATIVE columns, so the last row is the ending state
    compute_owner_sale_tax needs.

    investment_income_by_year (ΔW stage, delta_w.py): {year: {"interest_income", "qualified_dividends",
    "investment_ltcg"}} -- portfolio income the BUY household holds that year (the difference fund, when the
    buy branch is ahead). It goes on the same return as the condo (brackets, NIIT, SALT phase-down all see
    both), and into the MAGI the rental special allowance phases out on (household_agi + that income).
    Each row's tax is then the condo AND that income vs neither; delta_w subtracts the plain schedule to get
    the fund's own share. Default None = no portfolio on the owner's return (every other caller).

    Returns a DataFrame indexed by holding year with columns: tax_year, use_class,
    mortgage_interest (interest + the points deduction), mortgage_insurance, property_tax, gross_rent, shared_expenses, direct_rental_expenses,
    depr_this_year, taxable_rental (the rental income that lands in AGI; negative = an allowed loss),
    itemized_interest, personal_property_tax, itemizes (0/1, with the condo), federal, property_state,
    residence_state, tax (their sum = the condo's effect that year), cumulative_depr_taken,
    suspended_passive_balance, carry_280a_balance, carry_280a_depr_balance.
    """
    deck = ctx.deck
    taxes_inputs = get_taxes_inputs(deck)
    jurisdiction = get_scenario_tax_jurisdiction(scenario, ctx)
    federal = jurisdiction.federal
    rules = tax_rules_applied(scenario, ctx)
    closing_year = get_closing_date(deck)["closing_year"]

    horizon_months = int(scenario["horizon_months"])
    tax_use_class = rules["tax_use_class"]
    r = rules["rental_share"]
    annual_depr_full = rules["annual_depreciation_full"]

    # The carrying_costs stage's schedule (it runs before taxes: see pipeline.stages).
    carrying_costs_schedule = scenario["carrying_costs"]["annual_schedule"]
    # EXPECTED (mean) costs, like gross rent (2026-11-28; the schedule's plain columns are medians).
    property_tax_by_year = carrying_costs_schedule["property_tax_mean"]
    # Special assessments are deliberately NOT here (2026-11-22): they're excluded from every
    # carrying-cost total and applied as a tail-risk overlay on ΔW, using PRE-TAX amounts.
    # OPEN QUESTION, to revisit: the IRS generally ADDS an assessment for improvements (roof, siding) to
    # the property's cost basis (reducing the taxable gain at sale) rather than deducting it as a yearly
    # expense; a repair-type assessment may be deductible on a rental. See README.md, "Known limitations".
    shared_expenses_by_year = carrying_costs_schedule[
        ["hoa_dues_mean", "insurance_mean", "maintenance_mean", "utilities_mean"]
    ].sum(axis=1)

    mortgage_interest_by_year = _annual_mortgage_interest(scenario, horizon_months)
    pmi_by_year = _annual_schedule_total(scenario, horizon_months, ("pmi",))
    gross_rent_schedule = gross_rent_by_year(scenario, ctx)
    total_fee_fraction = 1 - scenario["rental_operations"]["fees"]["keep_fraction"]

    depr_taken, suspended_passive, carry_280a, carry_280a_depr = 0.0, 0.0, 0.0, 0.0
    rows = []
    for year in holding_years(horizon_months):
        tax_year = closing_year + year - 1
        share = year_fraction(year, horizon_months)  # 1, or less in a short final year
        investment = {key: float((investment_income_by_year or {}).get(year, {}).get(key, 0.0)) for key in INVESTMENT_ITEMS}
        magi = taxes_inputs["household_agi"] + sum(investment.values())
        mortgage_interest = mortgage_interest_by_year[year - 1]
        pmi = pmi_by_year[year - 1]
        property_tax = float(property_tax_by_year.loc[year])
        shared_expenses = float(shared_expenses_by_year.loc[year])
        gross_rent = float(gross_rent_schedule.loc[year])
        direct_rental_expenses = total_fee_fraction * gross_rent  # channel commissions + management fee
        interest_tax = mortgage_interest + pmi + property_tax
        rental_income, depr_this_year = 0.0, 0.0
        personal_share = 1.0 if tax_use_class == "personal_use" else 1 - r

        if tax_use_class == "rental":
            depr_this_year = annual_depr_full * r * share
            depr_taken += depr_this_year
            net = gross_rent - (r * (interest_tax + shared_expenses) + direct_rental_expenses + depr_this_year)
            if net >= 0:
                used_suspended = min(net, suspended_passive)
                suspended_passive -= used_suspended
                rental_income = net - used_suspended
            else:
                loss = -net
                status = rules["passive_status"]
                if status == "nonpassive":
                    allowed = loss
                elif status == "passive_rental_activity":
                    allowed = min(loss, federal.rental_special_allowance(magi))
                else:
                    allowed = 0.0
                suspended_passive += loss - allowed
                rental_income = -allowed

        elif tax_use_class == "mixed_use":
            # Section 280A ordering: interest/tax + direct costs, then operating costs, then depreciation.
            tier1 = r * interest_tax + direct_rental_expenses
            room = max(0.0, gross_rent - tier1)
            tier2 = r * shared_expenses + carry_280a
            tier2_deducted = min(tier2, room)
            room -= tier2_deducted
            depr_available = annual_depr_full * r * share + carry_280a_depr
            depr_this_year = min(depr_available, room)
            carry_280a = tier2 - tier2_deducted
            carry_280a_depr = depr_available - depr_this_year
            depr_taken += depr_this_year
            rental_income = max(0.0, gross_rent - tier1 - tier2_deducted - depr_this_year)

        # "personal_use": rent excluded, nothing deducted against it -- only the itemized items below.

        items = {
            **NO_PROPERTY,
            **investment,
            "rental_income": rental_income,
            "itemized_interest": personal_share * mortgage_interest if rules["personal_interest_deductible"] else 0.0,
            "itemized_mortgage_insurance": personal_share * pmi if rules["personal_interest_deductible"] else 0.0,
            "personal_property_tax": personal_share * property_tax,
        }
        effect = _tax_effect(jurisdiction, taxes_inputs, tax_year, items)
        rows.append(
            {
                "tax_year": tax_year,
                "use_class": tax_use_class,
                "mortgage_interest": mortgage_interest,
                "mortgage_insurance": pmi,
                "property_tax": property_tax,
                "gross_rent": gross_rent,
                "shared_expenses": shared_expenses,
                "direct_rental_expenses": direct_rental_expenses,
                "depr_this_year": depr_this_year,
                "taxable_rental": rental_income,
                "itemized_interest": items["itemized_interest"],
                "itemized_mortgage_insurance": items["itemized_mortgage_insurance"],
                "personal_property_tax": items["personal_property_tax"],
                **investment,
                "itemizes": effect["itemizes"],
                "federal": effect["federal"],
                "property_state": effect["property_state"],
                "residence_state": effect["residence_state"],
                "tax": effect["total"],
                "cumulative_depr_taken": depr_taken,
                "suspended_passive_balance": suspended_passive,
                "carry_280a_balance": carry_280a,
                "carry_280a_depr_balance": carry_280a_depr,
            }
        )

    return pd.DataFrame(rows, index=pd.Index(holding_years(horizon_months), name="year"))


def owner_sale_tax_function(
    scenario: dict[str, Any], annual_schedule: pd.DataFrame, ctx: RunContext
) -> Callable[[float], dict[str, float]]:
    """The sale's tax effect as a function of the sale price (see the module docstring, SALE): loads the
    jurisdiction and the ending state off annual_schedule's LAST row once, so exit.py can evaluate it at
    many prices. Each call returns compute_owner_sale_tax's dict."""
    deck = ctx.deck
    taxes_inputs = get_taxes_inputs(deck)
    jurisdiction = get_scenario_tax_jurisdiction(scenario, ctx)
    federal = jurisdiction.federal
    section_121 = federal.section_121
    rules = tax_rules_applied(scenario, ctx)
    r = 0.0 if rules["tax_use_class"] == "personal_use" else rules["rental_share"]
    held_months = int(scenario["horizon_months"])
    long_term = held_months > federal.long_term_holding_months

    cost_basis = rules["cost_basis"]
    ending = annual_schedule.iloc[-1]
    depr_taken = float(ending["cumulative_depr_taken"])
    released_passive = float(ending["suspended_passive_balance"])
    classification = scenario["classification"]
    # Your main home (scenario.main_home); a run from before 2026-12-08 has only the loan class, which implied it.
    is_primary_residence = bool(classification.get("main_home", classification["loan_occupancy_class"] == "primary_residence"))
    held_long_enough = held_months / 12 >= section_121["min_ownership_and_use_years"]
    tax_year = int(ending["tax_year"])
    final_year_items = {
        **NO_PROPERTY,
        **{key: float(ending.get(key, 0.0)) for key in INVESTMENT_ITEMS},
        "rental_income": float(ending["taxable_rental"]),
        "itemized_interest": float(ending["itemized_interest"]),
        "itemized_mortgage_insurance": float(ending.get("itemized_mortgage_insurance", 0.0)),
        "personal_property_tax": float(ending["personal_property_tax"]),
    }

    def sale_tax(sale_price: float) -> dict[str, float]:
        proceeds = estimate_sale_proceeds(sale_price, ctx)
        over_cost = proceeds["net_sale_proceeds"] - cost_basis
        rental_gain = r * over_cost + depr_taken
        personal_gain = (1 - r) * over_cost
        depreciation_gain = min(max(0.0, rental_gain), depr_taken)
        other_gain = max(0.0, rental_gain) - depreciation_gain + max(0.0, personal_gain)
        excluded_121 = min(other_gain, section_121["exclusion"]) if (is_primary_residence and held_long_enough) else 0.0
        if long_term:
            recapture, ltcg, short_term = depreciation_gain, other_gain - excluded_121, 0.0
        else:
            recapture, ltcg, short_term = 0.0, 0.0, depreciation_gain + other_gain - excluded_121
        ordinary_loss = max(0.0, -rental_gain)
        with_sale_items = {
            **final_year_items,
            "rental_income": final_year_items["rental_income"] - released_passive + short_term - ordinary_loss,
            "ltcg": ltcg,
            "unrecaptured_1250": recapture,
        }
        effect = _tax_effect(jurisdiction, taxes_inputs, tax_year, with_sale_items, final_year_items)
        return {
            "sale_price": proceeds["sale_price"],
            "selling_costs_total": proceeds["selling_costs_total"],
            "net_sale_proceeds": proceeds["net_sale_proceeds"],
            "gain": proceeds["net_sale_proceeds"] - (cost_basis - depr_taken),
            "rental_share": r,
            "held_months": float(held_months),
            "long_term": float(long_term),
            "rental_gain": rental_gain,
            "personal_gain": personal_gain,
            "recapture": recapture,
            "excluded_121": excluded_121,
            "ltcg": ltcg,
            "short_term_gain": short_term,
            "ordinary_loss": ordinary_loss,
            "nondeductible_personal_loss": max(0.0, -personal_gain),
            "released_passive": released_passive,
            "lost_280a_carry": float(ending["carry_280a_balance"] + ending["carry_280a_depr_balance"]),
            "federal": effect["federal"],
            "property_state": effect["property_state"],
            "residence_state": effect["residence_state"],
            "tax": effect["total"],
        }

    return sale_tax


def compute_owner_sale_tax(
    scenario: dict[str, Any],
    annual_schedule: pd.DataFrame,
    ctx: RunContext,
    sale_price: float | None = None,
) -> dict[str, float]:
    """The sale's tax effect at one price (see the module docstring, SALE): sale_price, selling_costs_total,
    net_sale_proceeds, gain (whole property, over the adjusted basis), rental_share, held_months, long_term
    (0/1), rental_gain, personal_gain, recapture, excluded_121, ltcg, short_term_gain, ordinary_loss (the
    rental part's deducted loss), nondeductible_personal_loss, released_passive, lost_280a_carry, federal,
    property_state, residence_state, tax (negative = the sale saves tax). sale_price defaults to the
    EXPECTED sale price (carrying_costs.project_sale_price's mean)."""
    if sale_price is None:
        sale_price = project_sale_price(scenario, ctx)["mean"]
    return owner_sale_tax_function(scenario, annual_schedule, ctx)(sale_price)


def compute_owner_taxes(scenario: dict[str, Any], ctx: RunContext) -> dict[str, Any]:
    """Top-level entry point for a BUY scenario (tenure=OWN). Requires scenario["acquisition"],
    scenario["classification"], scenario["financing"] to already be set (see pipeline.run.run_cases'
    ordering). Returns {"annual_schedule" (see compute_owner_tax_schedule), "sale" (see
    compute_owner_sale_tax), "total_tax" (annual "tax" summed + the sale's), "rules" (see
    tax_rules_applied), "jurisdiction" (the composed TaxJurisdiction), "flags" (e.g. the property
    state's statutory-residency warning; informational, doesn't change any number), "residency_at_risk" (that
    warning as a bool: the results show it as a badge)}."""
    annual_schedule = compute_owner_tax_schedule(scenario, ctx)
    sale = compute_owner_sale_tax(scenario, annual_schedule, ctx)
    jurisdiction = get_scenario_tax_jurisdiction(scenario, ctx)

    flags = []
    residency_days = jurisdiction.property_state.statutory_residency_days
    personal_days = scenario["classification"]["annual_personal_days"]
    if not jurisdiction.resident_of_property_state and residency_days is not None and personal_days >= residency_days:
        flags.append(
            f"WARNING: annual_personal_days={personal_days:g} >= {residency_days:g} -- "
            f"{scenario['residency_state']} residency claim at risk ({jurisdiction.property_state.name} statutory-resident test)."
        )

    return {
        "annual_schedule": annual_schedule,
        "sale": sale,
        "total_tax": annual_schedule["tax"].sum() + sale["tax"],
        "rules": tax_rules_applied(scenario, ctx),
        "jurisdiction": jurisdiction,
        "flags": flags,
        "residency_at_risk": bool(flags),
    }


def investment_income_tax(
    jurisdiction: TaxJurisdiction, taxes_inputs: dict[str, Any], tax_year: int, interest: float, dividends: float
) -> dict[str, float]:
    """One year's tax on the portfolio's income (with minus without): interest_tax (the interest alone,
    ordinary), dividend_tax (what the qualified dividends add on top), plus the federal / property_state /
    residence_state / total split of the two together."""
    interest_items = {**NO_PROPERTY, "interest_income": interest}
    interest_only = _tax_effect(jurisdiction, taxes_inputs, tax_year, interest_items)
    both = _tax_effect(jurisdiction, taxes_inputs, tax_year, {**interest_items, "qualified_dividends": dividends})
    return {
        "interest_tax": interest_only["total"],
        "dividend_tax": both["total"] - interest_only["total"],
        **{line: both[line] for line in ("federal", "property_state", "residence_state", "total")},
    }


def investment_sale_tax(
    jurisdiction: TaxJurisdiction,
    taxes_inputs: dict[str, Any],
    tax_year: int,
    gain: float,
    final_interest: float,
    final_dividends: float,
) -> dict[str, float]:
    """The portfolio sale's tax, as an increment on top of the final year's return (which already holds
    that year's interest and dividends): a long-term gain. A loss (gain <= 0) is taxed $0 here; its
    $3,000/yr deduction and carryforward aren't modeled."""
    base = {**NO_PROPERTY, "interest_income": final_interest, "qualified_dividends": final_dividends}
    effect = _tax_effect(jurisdiction, taxes_inputs, tax_year, {**base, "investment_ltcg": max(0.0, gain)}, base)
    return {line: effect[line] for line in ("federal", "property_state", "residence_state", "total")}


def compute_renter_taxes(capital_markets: dict[str, Any]) -> dict[str, Any]:
    """Top-level entry point for a reference case (tenure=RENT). Renting itself has no tax effect (rent
    isn't deductible); the taxes are the portfolio's, already computed by
    capital_markets.compute_capital_markets with investment_income_tax / investment_sale_tax. This
    repackages them in compute_owner_taxes' shape: annual_schedule (tax_year, interest_tax, dividend_tax,
    federal, property_state, residence_state, tax), sale, total_tax."""
    annual = capital_markets["annual"]
    columns = ["tax_year", "interest_tax", "dividend_tax", "federal", "property_state", "residence_state", "tax"]
    sale = capital_markets["sale"]
    return {
        "annual_schedule": annual[columns],
        "sale": sale,
        "total_tax": float(annual["tax"].sum()) + sale["tax"],
        "flags": [],
        "use_class": "TENANT",
    }
