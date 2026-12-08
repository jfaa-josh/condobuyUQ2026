// Section 4, acquisition.
// This file is the section's plug-in unit: its schema (`section04()`, rendered by pages/inputs.js), its own
// editors and its derived preview. sections/index.js lists the sections in order.

import { el, table, td } from "../core/dom.js";
import { pct, usd } from "../core/format.js";
import { deck } from "../core/state.js";
import { acqFor } from "../inputs/approx.js";
import { hasGift } from "./s01_scenario.js";

export function section04() {
  return {
    n: 4, id: "acquisition", title: "Purchase and cash",
    intro: "What it costs to buy, and the cash you put in. The loan amount is worked out from these.",
    groups: [
      { title: "Price", fields: [
        { path: "acquisition.purchase_price", label: "Purchase price", kind: "constant", type: "custom", render: pricesSet, hint: "Set under What to compare.", wide: true }
      ]},
      { title: "Closing costs when you buy", fields: [
        { path: "acquisition.purchase_closing_costs.fixed_fees", label: "Fixed fees", kind: "constant", type: "money", hint: "Title, escrow, recording, attorney." },
        { path: "acquisition.purchase_closing_costs.percent_of_price", label: "Plus a percent of the price", kind: "constant", type: "percent", step: 0.05, max: 10, hint: "Transfer tax and other costs that scale with the price. Loan points are under Mortgage." },
        { path: "acquisition.purchase_closing_costs.agent_fee_percent_of_price", label: "Your agent's fee", kind: "constant", type: "percent", step: 0.25, max: 10,
          hint: "A percent of the price, if you pay your agent. 0 if the seller pays.",
          more: "Since 2024 buyers often agree their agent's pay directly; the seller may still cover it. Like the other closing costs it's part of the loan math and is added to the property's tax basis (lowering the taxable gain when you sell)." }
      ]},
      { title: "Cash at closing", fields: [
        { path: "acquisition.personal_cash_at_closing", label: "Your own cash", kind: "constant", type: "money", hint: "If you rent instead, this is what you invest." },
        { path: "acquisition.gift_or_loan", label: "Gift or 0% loan", kind: "constant", type: "money", when: hasGift, aliases: ["acquisition.family_loan"],
          hint: "Toward the purchase, at no interest. Not there to invest if you don't buy.", more: "Whether it's paid back from the sale is a choice under What to compare." },
        { path: "acquisition.initial_furnishing", label: "Furnishing", kind: "constant", type: "money", hint: "One-time cost to furnish it.", more: "Paid on top of the cash above, and not depreciated for taxes." }
      ]}
    ],
    preview: previewAcquisition
  };
}

// The prices being compared (set in section 1), shown only.
function pricesSet(wrap) {
  const box = el("div", "vals");
  const paint = () => { box.textContent = ""; deck.scenario.purchase_price.forEach((v) => box.append(el("span", "pill neutral mono", usd.format(v)))); };
  paint(); wrap._repaint = paint;
  wrap.append(box);
}

export function previewAcquisition(box) {
  const a = deck.acquisition;
  const stats = el("div", "stat-row");
  deck.scenario.purchase_price.slice(0, 4).forEach((p) => { const d = el("div", "stat"); d.append(el("b", null, usd.format(acqFor(p).loan)), el("small", null, "loan at " + usd.format(p))); stats.append(d); });
  box.append(stats);
  const rows = deck.scenario.purchase_price.map((p) => {
    const r = acqFor(p); const tr = el("tr");
    const loanCell = r.loan < 0 ? (() => { const s = el("span", "pill bad", usd.format(r.loan) + " · invalid"); return s; })() : usd.format(r.loan);
    tr.append(td(usd.format(p), "num"), td(usd.format(r.closing), "num"), td(usd.format(r.outlay), "num"), td(loanCell, "num"),
      td(pct(r.loan / p, 1), "num dim"), td(usd.format((p + r.closing) * deck.property.percent_improved / 100), "num dim"));
    return tr;
  });
  box.append(table([["Price", 1], ["Closing costs", 1], ["Cash in", 1], ["Loan", 1], ["Loan ÷ price", 1], ["Building value for taxes", 1]], rows));
  const bad = deck.scenario.purchase_price.some((p) => acqFor(p).loan < 0);
  if (bad) box.append(el("p", "f-err key", "Your cash is more than the price plus closing costs, so there would be no loan. Lower the cash: a run stops on this."));
  box.append(el("p", "hint", "Cash in = your own cash" + (hasGift() ? " + the gift or loan" : "") + ". Furnishing (" + usd.format(a.initial_furnishing) + ") is on top."));
}
