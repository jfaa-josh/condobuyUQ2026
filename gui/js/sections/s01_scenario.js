// Section 1, scenario: every sweep; the run is their cross product.
// This file is the section's plug-in unit: its schema (`section01()`, rendered by pages/inputs.js), its own
// editors and its derived preview. sections/index.js lists the sections in order.

import { el } from "../core/dom.js";
import { MONTHS, pct } from "../core/format.js";
import { deck } from "../core/state.js";
import { managerKeep, planNights } from "../inputs/approx.js";
import { RESIDENCE_STATES, TAX_JURISDICTIONS } from "../inputs/tax.js";
import { repaints } from "../pages/inputs.js";

export function section01() {
  return {
    n: 1, id: "scenario", title: "Scenario",
    intro: "Every sweep in the deck lives here. The full run is alternatives × horizon_years × residency_state × purchase_price × family_loan_repaid_at_sale × rental_manager × personal_use_plan, so the count grows quickly as you add values. Each buy scenario takes about the same run time; the Run page shows the total before you run.",
    groups: [
      { title: "Sweeps", fields: [
        { path: "scenario.alternatives", label: "Alternatives", kind: "sweep", type: "sweep-cat", options: ["buy"], hint: "Compared against the reference below." },
        { path: "scenario.residency_state", label: "Residency state", kind: "sweep", type: "sweep-cat", options: Object.keys(RESIDENCE_STATES), hint: "Tax domicile. Applies to both branches symmetrically." },
        { path: "scenario.horizon_years", label: "Horizon", kind: "sweep", type: "sweep-num", unit: "yr", min: 1, max: 30, step: 1, hint: "Years held. Both branches always sell or liquidate at the horizon, and both are taxed." },
        { path: "scenario.purchase_price", label: "Purchase price", kind: "sweep", type: "sweep-num", money: true, min: 1, step: 5000, wide: true, hint: "This is the real input. acquisition.purchase_price is only a stub that points here." },
        { path: "scenario.family_loan_repaid_at_sale", label: "Family loan repaid at the sale", kind: "sweep", type: "sweep-cat", options: [true, false], labels: { true: "repaid", false: "not repaid" },
          hint: "Whether acquisition.family_loan comes out of the sale proceeds (section 12). Buy branch only: checking both doubles the buy scenarios, not the rent cases." },
        { path: "scenario.rental_manager", label: "Rental manager", kind: "sweep", type: "custom", render: renderManagerSweep, wide: true,
          hint: "Who runs the rental: the fee options from section 7. Each one ticked is its own set of buy scenarios (not rent cases). Only the fees and the loan class change with the manager; occupancy and ADR come from all included sources either way." },
        { path: "scenario.personal_use_plan", label: "Personal-use plan", kind: "sweep", type: "custom", render: renderPlanSweep, wide: true,
          hint: "How much you use the condo yourself: the plans from section 8. Each one ticked is its own set of buy scenarios (not rent cases). A plan changes your rented nights, the tax use class (the 14-day / 10% line) and utilities; alternate lodging is the same for every plan." }
      ]},
      { title: "Fixed", fields: [
        { path: "scenario.reference", label: "Reference", kind: "constant", type: "fixed", hint: "The baseline being compared against. Fixed to rent." },
        { path: "scenario.property_state", label: "Property state", kind: "constant", type: "select", options: Object.keys(TAX_JURISDICTIONS).filter((k) => TAX_JURISDICTIONS[k].property_tax), hint: "Where the condo, or the rent branch's comparable place, is located. Needs property-tax data (Colorado today) and must match the tax jurisdiction's state (section 9)." },
        { path: "scenario.closing_month", label: "Closing month", kind: "constant", type: "month", hint: "With closing year, this is month 0 of every projection: calendar months (seasonality), tax years, January reassessments and HOA charges, and the lease's anniversaries all count from it." },
        { path: "scenario.closing_year", label: "Closing year", kind: "constant", type: "number", min: 2000, max: 2100, step: 1 }
      ]}
    ],
    preview: previewScenario
  };
}

export function previewScenario(box) {
  const s = deck.scenario;
  const n = s.alternatives.length * s.horizon_years.length * s.residency_state.length * s.purchase_price.length * s.family_loan_repaid_at_sale.length * s.rental_manager.length * s.personal_use_plan.length;
  const stats = el("div", "stat-row");
  [[n, "scenarios in the run"], [s.horizon_years.length + " × " + s.purchase_price.length + " × " + s.residency_state.length, "horizons × prices × states"], [MONTHS[s.closing_month - 1] + " " + s.closing_year, "timestep 0"]]
    .forEach(([v, l]) => { const d = el("div", "stat"); d.append(el("b", null, String(v)), el("small", null, l)); stats.append(d); });
  const ids = el("div", "ids");
  s.alternatives.forEach((a) => s.horizon_years.forEach((h) => s.purchase_price.forEach((p) => s.residency_state.forEach((r) => s.family_loan_repaid_at_sale.forEach((lr) => s.rental_manager.forEach((mg) => s.personal_use_plan.forEach((pl) => {
    ids.append(el("span", "pill neutral mono", a + "_h" + h + "y_p" + p + "_" + r + (lr ? "" : "_loan_kept") + "_" + mg + "_" + pl));
  })))))));
  box.append(stats, el("p", "hint", "Scenario IDs (the names results are stored under):"), ids);
}

// Section 1: the rental_manager sweep's chips, one per section 7 manager (repainted when managers change).
export function renderManagerSweep(wrap, onChange, err) {
  const box = el("div", "chips"); box.setAttribute("role", "group"); box.setAttribute("aria-label", "Rental managers in the run");
  const paint = () => {
    box.textContent = "";
    const sc = deck.scenario;
    deck.rental_operations.managers.forEach((m) => {
      const c = el("label", "chip");
      const i = el("input"); i.type = "checkbox"; i.checked = sc.rental_manager.includes(m.name);
      i.addEventListener("change", () => {
        const names = deck.rental_operations.managers.map((x) => x.name);
        const next = names.filter((n) => n === m.name ? i.checked : sc.rental_manager.includes(n));
        if (!next.length) { i.checked = true; err.textContent = "A sweep needs at least one value."; return; }
        err.textContent = ""; sc.rental_manager = next; onChange();
      });
      c.append(i, el("span", null, m.name + " · keeps " + pct(managerKeep(m), 1)));
      box.append(c);
    });
  };
  paint(); repaints.push(paint);
  wrap.append(box);
}

// Section 1: the personal_use_plan sweep's chips, one per section 8 plan (repainted when plans change).
export function renderPlanSweep(wrap, onChange, err) {
  const box = el("div", "chips"); box.setAttribute("role", "group"); box.setAttribute("aria-label", "Personal-use plans in the run");
  const paint = () => {
    box.textContent = "";
    const sc = deck.scenario;
    deck.personal_use.plans.forEach((p) => {
      const c = el("label", "chip");
      const i = el("input"); i.type = "checkbox"; i.checked = sc.personal_use_plan.includes(p.name);
      i.addEventListener("change", () => {
        const names = deck.personal_use.plans.map((x) => x.name);
        const next = names.filter((n) => n === p.name ? i.checked : sc.personal_use_plan.includes(n));
        if (!next.length) { i.checked = true; err.textContent = "A sweep needs at least one value."; return; }
        err.textContent = ""; sc.personal_use_plan = next; onChange();
      });
      c.append(i, el("span", null, p.name + " · " + planNights(p) + " nights"));
      box.append(c);
    });
  };
  paint(); repaints.push(paint);
  wrap.append(box);
}
