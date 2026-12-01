// Section 5, financing.
// This file is the section's plug-in unit: its schema (`section05()`, rendered by pages/inputs.js), its own
// editors and its derived preview. sections/index.js lists the sections in order.

import { el, table, td } from "../core/dom.js";
import { pct, usd } from "../core/format.js";
import { deck } from "../core/state.js";
import { acqFor, loanClassesFor, payment } from "../inputs/approx.js";

export function section05() {
  return {
    n: 5, id: "financing", title: "Financing",
    intro: "One mortgage rate per loan occupancy class. The class is derived: primary residence only when residency state equals property state. Otherwise it's second home or investment, depending on the scenario's rental manager (section 7: managed_by self → second home, company → investment).",
    groups: [
      { title: "Mortgage rate by loan occupancy class", fields: [
        { path: "financing.mortgage_rate.primary_residence", label: "Primary residence", kind: "constant", type: "percent", step: 0.125, max: 20 },
        { path: "financing.mortgage_rate.second_home", label: "Second home", kind: "constant", type: "percent", step: 0.125, max: 20 },
        { path: "financing.mortgage_rate.investment", label: "Investment", kind: "constant", type: "percent", step: 0.125, max: 20, hint: "Typically 0.5–1 point over second home for a managed STR." }
      ]},
      { title: "Loan terms", fields: [
        { path: "financing.non_warrantable_premium", label: "Non-warrantable premium", kind: "constant", type: "percent", step: 0.125, max: 5, hint: "Added on top of the applicable rate. Use 0 if the project is warrantable." },
        { path: "financing.loan_term_years", label: "Loan term", kind: "constant", type: "number", unit: "yr", min: 1, max: 40, step: 1 }
      ]}
    ],
    preview: previewFinancing
  };
}

export function previewFinancing(box) {
  const f = deck.financing, s = deck.scenario;
  const classes = [["primary_residence", "Primary"], ["second_home", "Second home"], ["investment", "Investment"]];
  const reachable = {
    primary_residence: s.residency_state.includes(s.property_state),
    second_home: s.residency_state.some((r) => r !== s.property_state),
    investment: s.residency_state.some((r) => r !== s.property_state)
  };
  const pills = el("div", "ids");
  s.residency_state.forEach((r) => {
    pills.append(el("span", "pill " + (r === s.property_state ? "ok" : "warn"),
      r + " resident → " + loanClassesFor(r).join(" / ") + (r === s.property_state ? "" : " (§7 managers' managed_by)")));
  });
  const rows = s.purchase_price.map((p) => {
    const loan = acqFor(p).loan; const tr = el("tr");
    tr.append(td(usd.format(p), "num"), td(usd.format(loan), "num"));
    classes.forEach(([k]) => {
      const rate = f.mortgage_rate[k] + f.non_warrantable_premium;
      const pm = payment(loan, rate, f.loan_term_years);
      tr.append(td(loan < 0 || !Number.isFinite(pm) ? "—" : usd.format(pm), "num" + (reachable[k] ? "" : " dim")));
    });
    return tr;
  });
  box.append(pills,
    table([["Price", 1], ["Loan", 1]].concat(classes.map(([k, l]) => [l + " · " + pct(f.mortgage_rate[k] + f.non_warrantable_premium), 1])), rows),
    el("p", "hint", "Monthly principal and interest over a " + f.loan_term_years + "-year term, with the non-warrantable premium included. Grayed-out columns can't occur with the current residency sweep."));
}
