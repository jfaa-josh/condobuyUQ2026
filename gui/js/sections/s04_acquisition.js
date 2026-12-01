// Section 4, acquisition.
// This file is the section's plug-in unit: its schema (`section04()`, rendered by pages/inputs.js), its own
// editors and its derived preview. sections/index.js lists the sections in order.

import { el, table, td } from "../core/dom.js";
import { pct, usd } from "../core/format.js";
import { deck } from "../core/state.js";
import { acqFor } from "../inputs/approx.js";

export function section04() {
  return {
    n: 4, id: "acquisition", title: "Acquisition",
    intro: "Purchase closing costs and the cash put in at closing. The loan amount is derived from these, not entered.",
    groups: [
      { title: "Price", fields: [
        { path: "scenario.purchase_price", label: "Purchase price", kind: "sweep", type: "stub", hint: "Stub only. Set it in section 1.", wide: true }
      ]},
      { title: "Purchase closing costs · total = fixed_fees + percent_of_price × price", fields: [
        { path: "acquisition.purchase_closing_costs.fixed_fees", label: "Fixed fees", kind: "constant", type: "money", step: 100, hint: "Title, escrow, recording, attorney. These don't scale with price." },
        { path: "acquisition.purchase_closing_costs.percent_of_price", label: "Percent of price", kind: "constant", type: "percent", step: 0.05, max: 10, hint: "Origination points, transfer tax. These scale with price." }
      ]},
      { title: "Cash at closing", fields: [
        { path: "acquisition.personal_cash_at_closing", label: "Personal cash at closing", kind: "constant", type: "money", step: 1000, hint: "Your own money. This is also the rent branch's invested capital." },
        { path: "acquisition.family_loan", label: "Family loan", kind: "constant", type: "money", step: 1000, hint: "0% interest. Not invested in the rent branch, because it wouldn't exist there. Whether it's repaid from the sale is a section 1 sweep." },
        { path: "acquisition.initial_furnishing", label: "Initial furnishing", kind: "constant", type: "money", step: 500, hint: "One-time STR setup cost. Kept separate from total cash outlay and not depreciated." }
      ]},
      { title: "Tax basis", fields: [
        { path: "acquisition.percent_improved", label: "% Improved", kind: "constant", type: "number", unit: "%", step: 1, max: 100, hint: "From the property/listing sheet: the building's share of the value. Only the building is depreciated (section 9). A condo sheet typically shows 100; if it gives land and improvement values instead, enter improvement ÷ (land + improvement) × 100." }
      ]}
    ],
    preview: previewAcquisition
  };
}

export function previewAcquisition(box) {
  const a = deck.acquisition;
  const rows = deck.scenario.purchase_price.map((p) => {
    const r = acqFor(p); const tr = el("tr");
    const loanCell = r.loan < 0 ? (() => { const s = el("span", "pill bad", usd.format(r.loan) + " · invalid"); return s; })() : usd.format(r.loan);
    tr.append(td(usd.format(p), "num"), td(usd.format(r.closing), "num"), td(usd.format(r.outlay), "num"), td(loanCell, "num"),
      td(pct(r.loan / p, 1), "num dim"), td(usd.format((p + r.closing) * a.percent_improved / 100), "num dim"));
    return tr;
  });
  box.append(table([["Price", 1], ["Closing costs", 1], ["Cash outlay", 1], ["Loan amount", 1], ["LTV", 1], ["Building basis", 1]], rows));
  const bad = deck.scenario.purchase_price.some((p) => acqFor(p).loan < 0);
  if (bad) box.append(el("p", "hint", "A negative loan amount means the cash outlay exceeds price plus closing costs. compute_acquisition_costs raises ValueError on this."));
  box.append(el("p", "hint", "Cash outlay = personal cash + family loan. Initial furnishing (" + usd.format(a.initial_furnishing) + ") is a separate line item, not part of it."));
}
