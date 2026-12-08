// Section 12, exit: the sale at the horizon.
// This file is the section's plug-in unit: its schema (`section12()`, rendered by pages/inputs.js), its own
// editors and its derived preview. sections/index.js lists the sections in order.

import { el, table, td } from "../core/dom.js";
import { fmtHeld, ratePct, usd } from "../core/format.js";
import { deck } from "../core/state.js";
import { acqFor, ioMonths, loanBalance, loanCombos, loanRate, LOAN_CLASSES } from "../inputs/approx.js";

export function section12() {
  return {
    n: 12, id: "exit", title: "Selling the property",
    intro: "What's left after the sale: the price, minus selling costs, the mortgage, the gift or loan if you pay it back, and tax.",
    more: "The sale price is your purchase price grown with the home price forecast, with its full range of outcomes; the tax is worked out at every price in that range. The property is split into a rental part and a personal part by how you used it (IRS Pub. 527). A gain is taxed as usual when you held it over 12 months (recapture, then long-term rates), and at ordinary rates at 12 months or less, so a 1-year comparison. A loss is deductible only on the rental part, as an ordinary loss (section 1231, IRS Pub. 544), so selling at a loss can save tax.",
    groups: [
      { title: "Selling costs", fields: [
        { path: "exit.selling_costs.fixed_fees", label: "Fixed fees", kind: "constant", type: "money", hint: "Your share of title, escrow and similar." },
        { path: "exit.selling_costs.percent_of_price", label: "Plus a percent of the price", kind: "constant", type: "percent", step: 0.25, max: 20,
          hint: "Mostly the agents' commission.", more: "Colorado allows no new transfer taxes (TABOR), so Keystone and Summit County have none; the state documentary fee is 0.01%. A private transfer fee can apply to one property: check its title documents and add it here." }
      ]}
    ],
    preview: previewExit
  };
}

export function previewExit(box) {
  const s = deck.scenario, sc = deck.exit.selling_costs, f = deck.financing, gift = s.gift_or_loan, fam = gift ? deck.acquisition.gift_or_loan : 0;
  const repaidList = gift ? s.gift_or_loan_repaid_at_sale : [false];
  const rows = [];
  loanCombos().forEach(({ res, cls, product }) => {
    const rate = loanRate(cls, product), io = ioMonths(product);
    s.purchase_price.forEach((p) => s.horizon_months.forEach((h) => repaidList.forEach((lr) => {
      const loan = acqFor(p).loan, selling = sc.fixed_fees + sc.percent_of_price * p;
      const bal = loan > 0 ? loanBalance(loan, rate, f.loan_term_years, h, io) : 0, famOut = lr ? fam : 0;
      const tr = el("tr");
      tr.append(td(res + " · " + LOAN_CLASSES[cls] + " loan"), td(usd.format(p), "num"), td(fmtHeld(h), "num"), td(usd.format(selling), "num"),
        td(usd.format(bal), "num"));
      if (gift) tr.append(td(lr ? usd.format(famOut) : "not paid back", "num" + (lr ? "" : " dim")));
      tr.append(td(usd.format(p - selling - bal - famOut), "num"));
      rows.push(tr);
    })));
  });
  const stats = el("div", "stat-row");
  [[usd.format(sc.fixed_fees) + " + " + ratePct(sc.percent_of_price), "selling costs"],
   ...(gift ? [[usd.format(fam), "gift or 0% loan"], [repaidList.map((v) => v ? "paid back" : "not paid back").join(" & "), "gift or loan at the sale"]] : [])]
    .forEach(([v, l]) => { const d = el("div", "stat"); d.append(el("b", null, v), el("small", null, l)); stats.append(d); });
  box.append(stats,
    table([["Tax home state · loan"], ["Price", 1], ["Sold after", 1], ["Selling costs", 1], ["Loan balance", 1], ...(gift ? [["Gift or loan", 1]] : []), ["Left before tax", 1]], rows),
    el("p", "hint", "At today's price and before tax, to show the known costs. The run grows the price with the home price forecast and works out the tax."));
}
