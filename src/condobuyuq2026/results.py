"""Per-case plot DATA: for each buy scenario and rent case, the data for its plots is saved to the run database
(plotting.registry.save_plot, owner "buy:<label>" / "rent:<label>"); nothing is drawn during a run (user,
2026-11-30: plots are drawn on demand; the draw functions are in plotting.result_plots). Also the case labels the
run database keys cases by (scenario_label / reference_label) and the run summary. Every saver reads its stage's
result from the case (the stage must have run).
"""

from __future__ import annotations

from typing import Any

import matplotlib
import pandas as pd

matplotlib.use("Agg")  # headless-safe: these scripts only ever save figures, never display them

from condobuyuq2026.context import RunContext
from condobuyuq2026.horizon import holding_text
from condobuyuq2026.carrying_costs import (
    compute_total_carrying_costs_schedule,
    utilities_scenario_periods,
    market_value_periods_to_tax_periods,
)
from condobuyuq2026.models.prior_store import load_carrying_cost_prior_fit, load_market_value_change_magnitude
from condobuyuq2026.input_deck import get_outer_band, get_report_quantiles
from condobuyuq2026.models.rental_priors import rentable_nights_by_month
from condobuyuq2026.plotting.registry import save_plot


def horizon_label(months: int) -> str:
    """A holding time in a label: 12 -> "1y", 18 -> "1y6m", 6 -> "6m"."""
    years, rest = divmod(int(months), 12)
    return (f"{years}y" if years else "") + (f"{rest}m" if rest or not years else "")


def scenario_label(scenario: dict[str, Any]) -> str:
    """buy_h<holding time>_c<closing date>_p<purchase_price>_<residency_state>[_loan_kept][_<rental_manager>]_<personal_use_plan>
    -- a readable name from the scenario's own SWEPT fields (the only ones that can distinguish two scenarios --
    everything else is a fixed constant), e.g. buy_h5y_c2026-10_p375000_FL_company_b_two_weeks. "_loan_kept" only
    when gift_or_loan_repaid_at_sale is false; no manager when the property isn't rented out. The scenario's key
    in the run database (store.RunHandle cases/stage results; plot owner "buy:<label>"). Runs before 2026-12-07
    (no horizon_months) used buy_h<years>y_p..._<manager>_<plan>; their fields still give their old labels."""
    if "horizon_months" not in scenario:  # an old run's case
        label = f"buy_h{scenario['horizon_years']}y_p{scenario['purchase_price']}_{scenario['residency_state']}"
        if not scenario.get("family_loan_repaid_at_sale", True):
            label += "_loan_kept"
        return label + f"_{scenario['rental_manager']}_{scenario['personal_use_plan']}"
    label = (f"buy_h{horizon_label(scenario['horizon_months'])}_c{scenario['closing_date']}"
             f"_p{scenario['purchase_price']}_{scenario['residency_state']}")
    if scenario.get("gift_or_loan_repaid_at_sale") is False:
        label += "_loan_kept"
    if scenario.get("rental_manager"):
        label += f"_{scenario['rental_manager']}"
    return label + f"_{scenario['personal_use_plan']}"


def reference_label(reference_id: int, reference_case: dict[str, Any]) -> str:
    """rent_ref<reference_id>_h<holding time>_c<closing date>_<residency_state> -- one per reference case (the other
    side of the comparison, scenarios.get_scenario_set; "rent" is the case kind's internal name even when the other
    side only invests), the counterpart of scenario_label (plot owner "rent:<label>"). The id is first-seen order,
    so it's stable across repeated runs of the same inputs only. Old runs: rent_ref<id>_h<years>y_<state>."""
    if "horizon_months" not in reference_case:
        return f"rent_ref{reference_id}_h{reference_case['horizon_years']}y_{reference_case['residency_state']}"
    return (f"rent_ref{reference_id}_h{horizon_label(reference_case['horizon_months'])}"
            f"_c{reference_case['closing_date']}_{reference_case['residency_state']}")


def save_carrying_cost_result_plots(scenario: dict[str, Any], ctx: RunContext) -> int:
    """Saves this scenario's carrying-cost plot data (owner "buy:<label>"), every number read DIRECTLY from each
    prior's saved model in the run (models.prior_store.load_carrying_cost_prior_fit) at its own FULL saved
    resolution -- never a separate re-projection -- so each plot shows exactly what the model holds:
      carrying_cost_projection  insurance, maintenance and utilities (utilities from THIS scenario's own periods,
                                carrying_costs.utilities_scenario_periods): the full monthly curve + a final-year
                                distribution (every plot shows a REAL distribution, not just a median -- the
                                user's catch, 2026-09-30);
      hoa_dues                  a monthly stair-step (flat 11 months, a jump in the once-a-year charge's month);
      property_tax              per-year distributions, grouped by market_value's saved period (rescaled to tax
                                dollars via carrying_costs.market_value_periods_to_tax_periods);
      special_assessment_cost   the exact discrete total-cost distribution over the horizon
                                (carrying_costs.compute_special_assessment), skipped when annual_rate is 0;
      total_carrying_costs      the combined MONTHLY total (carrying_costs.compute_total_carrying_costs_schedule),
                                EXCLUDING special assessments -- the scenario's headline carrying-cost number.
    No market_value plot of its own here: it's an internal input to property tax, not a cost paid (its plots are
    model plots, models.market_value.build_market_value_informed_model).

    Returns the number of plots saved.
    """
    deck = ctx.deck
    owner = f"buy:{scenario_label(scenario)}"
    horizon_months = int(scenario["horizon_months"])
    horizon_years = horizon_months / 12  # plot data in years (fractional for a short final year)
    report_quantiles = get_report_quantiles(deck)
    ci = (report_quantiles[0], report_quantiles[-1])
    outer_ci = get_outer_band(deck)

    count = 0
    for _result_name, prior_name, title, ylabel, aggregate_final_year in (
        ("insurance", "insurance_annual", "Insurance — Scenario Projection", "USD/year", False),
        ("maintenance", "maintenance_annual", "Maintenance — Scenario Projection", "USD/year", False),
        ("utilities", "utilities", "Utilities — Scenario Projection", "USD/month", True),
    ):
        periods = (utilities_scenario_periods(scenario, ctx) if prior_name == "utilities"
                   else load_carrying_cost_prior_fit(prior_name, ctx)["periods"])
        save_plot(ctx, "carrying_cost_projection", owner, periods, horizon_months, ci, outer_ci, title, ylabel,
                  aggregate_final_year=aggregate_final_year)
        count += 1

    hoa_fit = load_carrying_cost_prior_fit("hoa_dues_annual", ctx)
    save_plot(ctx, "hoa_dues", owner, hoa_fit["periods"], ci, outer_ci, horizon_months,
              title="HOA Dues (Monthly) — Scenario Projection\nJanuary payments include the annual association charge")
    count += 1

    change_magnitude = load_market_value_change_magnitude(ctx)
    tax_periods = market_value_periods_to_tax_periods(change_magnitude["periods"], ctx)
    save_plot(ctx, "property_tax", owner, tax_periods, horizon_years, ci, title="Property Tax — Distribution by Year")
    count += 1

    special_assessment = scenario["carrying_costs"]["special_assessment"]
    if special_assessment["enabled"]:  # annual_rate: 0 is the deck's off switch -- nothing to plot
        held_label = f"Held {holding_text(horizon_months)} (λ = {special_assessment['annual_rate']:g}/yr)"
        save_plot(ctx, "special_assessment_cost", owner, special_assessment["outcomes"], special_assessment["k_max"],
                  title=f"Special Assessments — Total Cost Distribution, {held_label}, "
                  f"timing: {special_assessment['timing']}")
        count += 1

    total_schedule = compute_total_carrying_costs_schedule(scenario, ctx, outer_ci)
    save_plot(ctx, "total_carrying_costs", owner, total_schedule, ci, outer_ci,
              title="Total Carrying Costs — Scenario Projection\n(excludes special assessments -- see their own "
              "tail-risk plots)")
    return count + 1


# ---------------------------------------------------------------------------------------------------
# rental_operations result plots (section 7 plan, build step 5)
# ---------------------------------------------------------------------------------------------------


def save_rental_operations_result_plots(scenario: dict[str, Any], ctx: RunContext) -> int:
    """Saves this scenario's rental plot data (section 7; owner "buy:<label>"): rented nights per month (with
    your cap), ADR per month (grown by the adr latent), gross per month + final-year total distribution
    ("monthly_projection" each), and net rental income per year (gross split into net + each deduction).
    All read scenario["rental_operations"] (rental_operations.compute_rental_operations). Returns the number of plots saved."""
    rental = scenario["rental_operations"]
    monthly, annual = rental["monthly"], rental["annual"]
    ci, outer_ci = rental["ci"], rental["outer_ci"]
    owner = f"buy:{scenario_label(scenario)}"
    rentable = rentable_nights_by_month(ctx, scenario["personal_use_plan"])
    final = annual.iloc[-1]

    save_plot(ctx, "monthly_projection", owner, monthly, "nights", ci, outer_ci,
              title="Nights Rented per Month — Scenario Projection\n(fitted occupancy × nights you leave available, capped)",
              ylabel="Nights", cap=[rentable[m] for m in monthly["calendar_month"]])
    save_plot(ctx, "monthly_projection", owner, monthly, "adr", ci, outer_ci,
              title="ADR per Month — Scenario Projection\n(fitted ADR, closing-date dollars, grown by the adr latent; "
              "blank = no bookings expected)",
              ylabel="USD per rented night")
    save_plot(ctx, "monthly_projection", owner, monthly, "gross", ci, outer_ci,
              title="Gross Rental Revenue per Month — Scenario Projection\n(nights × ADR, before lodging tax and fees)",
              ylabel="USD/month",
              final_year={"median": float(final["gross_median"]), "hi_outer": float(final["gross_hi_outer"]),
                          "year": int(annual.index[-1])})
    save_plot(ctx, "net_rental_income", owner, annual, rental["fees"], ci, outer_ci)
    return 4


def save_personal_use_result_plots(scenario: dict[str, Any], ctx: RunContext) -> int:
    """Saves this scenario's personal_use plot data (section 8; owner "buy:<label>"): alternate lodging per month
    (charged as entered) + final-year total distribution ("monthly_projection"). Reads scenario["personal_use"]
    (personal_use.compute_personal_use). Returns 1."""
    personal_use = scenario["personal_use"]
    monthly, annual = personal_use["monthly"], personal_use["annual"]
    final = annual.iloc[-1]
    latent = personal_use["inputs"]["alternate_lodging_growth_latent"]
    final_year = None
    if final["lodging_median"] > 0:
        final_year = {"median": float(final["lodging_median"]), "hi_outer": float(final["lodging_hi_outer"]),
                      "year": int(annual.index[-1]), "what": "Total Alternate Lodging"}
    save_plot(ctx, "monthly_projection", f"buy:{scenario_label(scenario)}", monthly, "lodging", personal_use["ci"],
              personal_use["outer_ci"],
              title="Alternate Lodging Cost per Month — Scenario Projection (buy branch, personal cost)\n"
              f"(your entered amount, charged in full every month — no proration — grown by the {latent} latent)",
              ylabel="USD/month", final_year=final_year)
    return 1


def save_rent_reference_result_plots(
    reference_id: int, reference_case: dict[str, Any], rent_reference: dict[str, Any], ctx: RunContext
) -> int:
    """Saves this reference case's rent_reference plot data (section 10; owner "rent:<label>"): the rent branch's
    lease per month (charged as entered, stepped up once a year at each closing anniversary) + final-year total
    ("monthly_projection"). `rent_reference` is rent_reference.compute_rent_reference's result. Returns 1."""
    monthly, annual = rent_reference["monthly"], rent_reference["annual"]
    final = annual.iloc[-1]
    latent = rent_reference["inputs"]["lease_growth_latent"]
    final_year = None
    if final["lease_median"] > 0 and final["lease_hi_outer"] > final["lease_median"]:
        final_year = {"median": float(final["lease_median"]), "hi_outer": float(final["lease_hi_outer"]),
                      "year": int(annual.index[-1]), "what": "Total Lease Cost"}
    save_plot(ctx, "monthly_projection", f"rent:{reference_label(reference_id, reference_case)}", monthly, "lease",
              rent_reference["ci"], rent_reference["outer_ci"],
              title="Lease Cost per Month — Rent Branch (you don't buy)\n"
              f"(your entered all-in amount, charged in full every month; steps up once a year at each closing "
              f"anniversary, by the {latent} latent)",
              ylabel="USD/month", final_year=final_year)
    return 1


def save_capital_markets_result_plots(
    reference_id: int, reference_case: dict[str, Any], capital_markets: dict[str, Any], ctx: RunContext
) -> int:
    """Saves this reference case's capital_markets plot data (section 11; "portfolio", owner "rent:<label>").
    `capital_markets` is capital_markets.compute_capital_markets' result. Returns 1."""
    save_plot(ctx, "portfolio", f"rent:{reference_label(reference_id, reference_case)}",
              annual=capital_markets["annual"], sale=capital_markets["sale"], horizon=capital_markets["horizon"],
              ci=capital_markets["ci"], outer_ci=capital_markets["outer_ci"],
              allocation=capital_markets["inputs"]["allocation"])
    return 1


_EXIT_PLOT_KEYS = ("sale_price", "net_equity", "gift_or_loan_repaid_at_sale", "selling_costs", "mortgage_payoff",
                   "gift_or_loan_repaid", "sale_tax", "marginal_sale_tax_rate")


def save_exit_result_plots(scenario: dict[str, Any], ctx: RunContext) -> int:
    """Saves this scenario's exit plot data (section 12; "sale_proceeds", owner "buy:<label>"). Reads
    scenario["exit"] (exit.compute_exit). Returns 1."""
    ex = scenario["exit"]
    save_plot(ctx, "sale_proceeds", f"buy:{scenario_label(scenario)}",
              ex={key: ex[key] for key in _EXIT_PLOT_KEYS}, horizon_years=scenario["horizon_months"] / 12)
    return 1


def save_tax_result_plots(scenario: dict[str, Any], ctx: RunContext) -> int:
    """Saves this scenario's taxes plot data (section 9; "tax_effects_by_year", owner "buy:<label>"): the condo's
    tax effect each year + at the sale, split federal / property state / residence state. Reads scenario["taxes"]
    (taxes.compute_owner_taxes). Returns 1."""
    taxes = scenario["taxes"]
    schedule, sale, jurisdiction, rules = taxes["annual_schedule"], taxes["sale"], taxes["jurisdiction"], taxes["rules"]
    lines = [
        ("federal", "Federal", "C0"),
        ("property_state", jurisdiction.property_state.name, "C2"),
        ("residence_state", f"{jurisdiction.residence_state.name} (residence)", "C4"),
    ]
    lines = [
        line
        for line in lines
        if line[0] != "residence_state"
        or jurisdiction.residence_state.has_income_tax
        and not jurisdiction.resident_of_property_state
    ]
    save_plot(ctx, "tax_effects_by_year", f"buy:{scenario_label(scenario)}",
              schedule=schedule, sale={key: sale[key] for key in (*(k for k, _, _ in lines), "tax")}, lines=lines,
              jurisdiction_label=jurisdiction.label, residence_name=jurisdiction.residence_state.name,
              total_tax=taxes["total_tax"],
              rules={key: rules[key] for key in ("passive_status", "tax_use_class", "depreciation_years")})
    return 1


_DELTA_W_DISTRIBUTION_KEYS = ("bands", "mean", "sd", "skewness", "excess_kurtosis", "p_buy_beats_rent", "ci", "solver")


def save_delta_w_result_plots(scenario: dict[str, Any], ctx: RunContext) -> int:
    """Saves this scenario's ΔW plot data (the ΔW stage, delta_w.compute_delta_w; owner "buy:<label>"):
      delta_w_distribution        ΔW = W_buy - W_rent: density and P(ΔW <= x), Cornish-Fisher, with P(buy beats
                                  rent) at 0; dashed = with the special-assessment overlay.
      delta_w_variance_breakdown  share of Var(ΔW) by source (first-order shares, scaled to the exact variance).
      delta_w_components          expected W_buy (net equity + buy-held fund) vs W_rent (portfolio + rent-held fund).
      delta_w_difference_fund     the expected spending gap by source over the horizon (top) and the difference
                                  fund's expected balance by year, signed by holder, with its yearly taxes.
    Reads scenario["delta_w"]. Returns 4."""
    dw = scenario["delta_w"]
    owner = f"buy:{scenario_label(scenario)}"
    horizon = scenario["horizon_months"] / 12
    overlay = dw["overlay"]
    overlay_plot = {"enabled": False}
    if overlay["enabled"]:
        overlay_plot = {"enabled": True, "p_buy_beats_rent": overlay["p_buy_beats_rent"],
                        "outcomes": overlay["outcomes"][["probability", "at_horizon_usd"]]}
    save_plot(ctx, "delta_w_distribution", owner, dw={**{k: dw[k] for k in _DELTA_W_DISTRIBUTION_KEYS},
                                                     "overlay": overlay_plot}, horizon_years=horizon)
    save_plot(ctx, "delta_w_variance_breakdown", owner, variance_breakdown=dw["variance_breakdown"], sd=dw["sd"],
              horizon_years=horizon)
    save_plot(ctx, "delta_w_components", owner, components=dw["components"], horizon_years=horizon)
    save_plot(ctx, "delta_w_difference_fund", owner, flows_by_source=dw["flows_by_source"],
              fund_annual=dw["fund"]["annual"], horizon_years=horizon)
    return 4


def save_run_summary(table: pd.DataFrame, ctx: RunContext) -> int:
    """Saves the cross-scenario summary (deck section 13, pipeline.outputs.summary_table) to the run database: the table
    itself (stage result "summary" of case run:run -- one row per buy scenario, see pipeline.outputs.summary_table for
    the columns) and its plot data ("run_summary", owner "run"). Returns 1 (plots saved)."""
    ctx.require_run().save_stage_result("run", "run", "summary", table)
    save_plot(ctx, "run_summary", "run", table)
    return 1
