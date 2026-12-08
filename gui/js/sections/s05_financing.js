// Section 5, financing.
// This file is the section's plug-in unit: its schema (`section05()`, rendered by pages/inputs.js), its own
// editors and its derived preview. sections/index.js lists the sections in order.

import { el, table, td } from "../core/dom.js";
import { pct, usd } from "../core/format.js";
import { deck } from "../core/state.js";
import { acqFor, loanClassesFor, LOAN_CLASSES, payment } from "../inputs/approx.js";

export function section05() {
  return {
    n: 5, id: "financing", title: "Mortgage",
    intro: "One interest rate for each type of loan. The program picks the type for each comparison.",
    more: "Main home: your tax home state is the property's state. Otherwise, a property a company manages gets an investment loan, and one you manage yourself, or don't rent out, gets a second-home loan (see Managed by under Renting it out).",
    groups: [
      { title: "Interest rate by type of loan", fields: [
        { path: "financing.mortgage_rate.primary_residence", label: "Main home", kind: "constant", type: "percent", step: 0.125, max: 20 },
        { path: "financing.mortgage_rate.second_home", label: "Second home", kind: "constant", type: "percent", step: 0.125, max: 20 },
        { path: "financing.mortgage_rate.investment", label: "Investment", kind: "constant", type: "percent", step: 0.125, max: 20, hint: "Usually 0.5–1 point above a second home." }
      ]},
      { title: "Loan terms", fields: [
        { path: "financing.non_warrantable_premium", label: "Extra rate for this building", kind: "constant", type: "percent", step: 0.125, max: 5, hint: "0 unless it's a condo in a project that isn't “warrantable”.", more: "Lenders charge more when a condo project doesn't meet the usual rules (non-warrantable). Added to the rate above." },
        { path: "financing.loan_term_years", label: "Loan length", kind: "constant", type: "number", unit: "years", min: 1, max: 40, step: 1 }
      ]}
    ],
    preview: previewFinancing
  };
}

export function previewFinancing(box) {
  const f = deck.financing, s = deck.scenario;
  const classes = [["primary_residence", "Main home"], ["second_home", "Second home"], ["investment", "Investment"]];
  const reachable = Object.fromEntries(classes.map(([c]) => [c, s.residency_state.some((r) => loanClassesFor(r).includes(c))]));
  const pills = el("div", "ids key");
  s.residency_state.forEach((r) => {
    pills.append(el("span", "pill neutral",
      "Tax home state " + r + ": " + loanClassesFor(r).map((c) => LOAN_CLASSES[c]).join(" or ") + " loan"));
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
    el("p", "hint", "Monthly payment over " + f.loan_term_years + " years, extra rate included. Grayed-out columns can't happen with the tax home states you're comparing."));
}
