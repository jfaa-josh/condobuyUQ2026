// Section 1, scenario: every sweep; the run is their cross product.
// This file is the section's plug-in unit: its schema (`section01()`, rendered by pages/inputs.js), its own
// editors and its derived preview. sections/index.js lists the sections in order.

import { el } from "../core/dom.js";
import { MONTHS, pct, scenarioName } from "../core/format.js";
import { note } from "../core/invalid.js";
import { deck } from "../core/state.js";
import { managerKeep, planNights } from "../inputs/approx.js";
import { propertyStateSelect, RESIDENCE_STATES } from "../inputs/tax.js";
import { repaints } from "../pages/inputs.js";

export function section01() {
  return {
    n: 1, id: "scenario", title: "What to compare",
    intro: "Give any of these more than one value and every combination is worked out, side by side.",
    more: "Each combination is one buy scenario, and they all take about the same time to run, so the total grows quickly as you add values. Each one is compared with renting for the same number of years and the same home state.",
    groups: [
      { title: "Values to compare", fields: [
        { path: "scenario.horizon_years", label: "Years until you sell", kind: "sweep", type: "sweep-num", unit: "years", min: 1, max: 30, step: 1,
          hint: "How long you keep the condo, or the investments.", more: "At the end both sides cash out, and both are taxed: the buyer sells the condo, the renter sells the investments." },
        { path: "scenario.purchase_price", label: "Purchase price", kind: "sweep", type: "sweep-num", money: true, min: 1, step: 5000 },
        { path: "scenario.residency_state", label: "Your home state", kind: "sweep", type: "sweep-cat", options: Object.keys(RESIDENCE_STATES), hint: "Where you pay state income tax, whether you buy or rent." },
        { path: "scenario.family_loan_repaid_at_sale", label: "Family loan paid back at the sale?", kind: "sweep", type: "sweep-cat", options: [true, false], labels: { true: "paid back", false: "not paid back" },
          hint: "The loan amount is under Purchase and cash.", more: "Paid back: the whole loan (no interest) comes out of the sale money. Not paid back: it's forgiven, or repaid later from other money." },
        { path: "scenario.rental_manager", label: "Rental manager", kind: "sweep", type: "custom", render: renderManagerSweep, wide: true,
          hint: "Who runs the rental. Add managers under Renting it out.", more: "Only the fees and the type of loan change with the manager. How often the condo rents, and for how much, comes from your rental data either way." },
        { path: "scenario.personal_use_plan", label: "Personal-use plan", kind: "sweep", type: "custom", render: renderPlanSweep, wide: true,
          hint: "How much you use the condo yourself. Add plans under Using it yourself.", more: "A plan changes how many nights are left to rent, how the condo is taxed, and the utility bills." }
      ]},
      { title: "The same for every comparison", fields: [
        { path: "scenario.property_state", label: "Where the condo is", kind: "constant", type: "custom", render: propertyStateSelect, aliases: ["taxes.jurisdiction", "taxes.jurisdiction.state"],
          hint: "Pick the county and town under Taxes.", more: "Only states with property-tax data in the program are listed (Colorado today)." },
        { path: "scenario.closing_month", label: "Closing month", kind: "constant", type: "month", hint: "When you'd buy. Everything counts from here.",
          more: "Seasons, tax years, January reassessments and HOA charges, and yearly lease increases all count from the closing month and year." },
        { path: "scenario.closing_year", label: "Closing year", kind: "constant", type: "number", min: 2000, max: 2100, step: 1 },
        { path: "scenario.alternatives", label: "The comparison", kind: "constant", type: "plain", text: "Buying the condo, against renting a place and investing the cash.", aliases: ["scenario.reference"], wide: true }
      ]}
    ],
    preview: previewScenario
  };
}

export function previewScenario(box) {
  const s = deck.scenario;
  const n = s.alternatives.length * s.horizon_years.length * s.residency_state.length * s.purchase_price.length * s.family_loan_repaid_at_sale.length * s.rental_manager.length * s.personal_use_plan.length;
  const stats = el("div", "stat-row");
  [[n, n === 1 ? "buy scenario to run" : "buy scenarios to run"], [MONTHS[s.closing_month - 1] + " " + s.closing_year, "closing date"]]
    .forEach(([v, l]) => { const d = el("div", "stat"); d.append(el("b", null, String(v)), el("small", null, l)); stats.append(d); });
  const ids = el("div", "ids");
  s.horizon_years.forEach((h) => s.purchase_price.forEach((p) => s.residency_state.forEach((r) => s.family_loan_repaid_at_sale.forEach((lr) => s.rental_manager.forEach((mg) => s.personal_use_plan.forEach((pl) => {
    ids.append(el("span", "pill neutral", scenarioName({ horizon_years: h, purchase_price: p, residency_state: r, family_loan_repaid_at_sale: lr, rental_manager: mg, personal_use_plan: pl })));
  }))))));
  box.append(stats, el("p", "hint", "The buy scenarios:"), ids);
}

// The chips of a sweep over named things defined in another section (managers, plans), repainted when those change.
function namedSweep(wrap, onChange, err, key, items, text, label) {
  const box = el("div", "chips"); box.setAttribute("role", "group"); box.setAttribute("aria-label", label);
  const paint = () => {
    box.textContent = "";
    const sc = deck.scenario;
    items().forEach((m) => {
      const c = el("label", "chip");
      const i = el("input"); i.type = "checkbox"; i.checked = sc[key].includes(m.name);
      i.addEventListener("change", () => {
        const next = items().map((x) => x.name).filter((n) => n === m.name ? i.checked : sc[key].includes(n));
        if (!next.length) { i.checked = true; note(err, "Keep at least one value."); return; }
        note(err, ""); sc[key] = next; onChange();
      });
      c.append(i, el("span", null, text(m)));
      box.append(c);
    });
  };
  paint(); repaints.push(paint);
  wrap.append(box);
}

export function renderManagerSweep(wrap, onChange, err) {
  namedSweep(wrap, onChange, err, "rental_manager", () => deck.rental_operations.managers, (m) => m.name + " · you keep " + pct(managerKeep(m), 1), "Rental managers to compare");
}

export function renderPlanSweep(wrap, onChange, err) {
  namedSweep(wrap, onChange, err, "personal_use_plan", () => deck.personal_use.plans, (p) => p.name + " · " + planNights(p) + " nights", "Personal-use plans to compare");
}
