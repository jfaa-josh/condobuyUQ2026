// Section 12, exit: the sale at the horizon.
// This file is the section's plug-in unit: its schema (`section12()`, rendered by pages/inputs.js), its own
// editors and its derived preview. sections/index.js lists the sections in order.

import { el, table, td } from "../core/dom.js";
import { ratePct, usd } from "../core/format.js";
import { deck } from "../core/state.js";
import { acqFor, loanBalance, loanClassesFor } from "../inputs/approx.js";

export function section12() {
  return {
    n: 12, id: "exit", title: "Exit",
    intro: "The buy branch's money at the sale: sale price − selling costs − mortgage payoff − family loan (if repaid, section 1) − sale tax. The sale price is your purchase price grown by forecast_models.home_price, with its full uncertainty band; the sale tax (recapture, capital gain, NIIT, state) comes from the section 9 engine, worked out at every price across the band. The unit is split by its rental share into a rental part and a personal part (IRS Pub. 527): a gain is taxed as usual when held more than 12 months (recapture, then long-term) and at ordinary rates when held 12 months or less (a 1-year horizon); a loss is deductible only on the rental part, as an ordinary loss (section 1231, IRS Pub. 544), so a loss-making sale can save tax.",
    groups: [
      { title: "Selling costs · total = fixed fees + percent × sale price", fields: [
        { path: "exit.selling_costs.fixed_fees", label: "Fixed fees", kind: "constant", type: "money", step: 100, hint: "Seller-side title, escrow and similar costs that don't scale with price." },
        { path: "exit.selling_costs.percent_of_price", label: "Percent of price", kind: "constant", type: "percent", step: 0.25, max: 20,
          hint: "Commission plus other costs that scale with price. Colorado allows no new transfer taxes (TABOR), so Keystone and Summit County have none; the state documentary fee is 0.01%. A private covenant transfer fee can apply to a specific property: check its title documents and add it here." }
      ]}
    ],
    preview: previewExit
  };
}

export function previewExit(box) {
  const s = deck.scenario, sc = deck.exit.selling_costs, f = deck.financing, fam = deck.acquisition.family_loan;
  const rows = [];
  s.residency_state.forEach((res) => loanClassesFor(res).forEach((cls) => {
    const rate = f.mortgage_rate[cls] + f.non_warrantable_premium;
    s.purchase_price.forEach((p) => s.horizon_years.forEach((h) => s.family_loan_repaid_at_sale.forEach((lr) => {
      const loan = acqFor(p).loan, selling = sc.fixed_fees + sc.percent_of_price * p;
      const bal = loan > 0 ? loanBalance(loan, rate, f.loan_term_years, h * 12) : 0, famOut = lr ? fam : 0;
      const tr = el("tr");
      tr.append(td(res + " · " + cls.replace("_", " ")), td(usd.format(p), "num"), td(h + " yr", "num"), td(usd.format(selling), "num"),
        td(usd.format(bal), "num"), td(lr ? usd.format(famOut) : "not repaid", "num" + (lr ? "" : " dim")),
        td(usd.format(p - selling - bal - famOut), "num"));
      rows.push(tr);
    })));
  }));
  const stats = el("div", "stat-row");
  [[usd.format(sc.fixed_fees) + " + " + ratePct(sc.percent_of_price), "selling costs"], [usd.format(fam), "family loan"],
   [s.family_loan_repaid_at_sale.map((v) => v ? "repaid" : "not repaid").join(" & "), "family loan at the sale (section 1)"]]
    .forEach(([v, l]) => { const d = el("div", "stat"); d.append(el("b", null, v), el("small", null, l)); stats.append(d); });
  box.append(stats,
    table([["Residence · loan class"], ["Price", 1], ["Horizon", 1], ["Selling costs", 1], ["Loan balance", 1], ["Family loan", 1], ["Equity before tax", 1]], rows),
    el("p", "hint", "At TODAY's price (no appreciation) and before the sale tax, to show the known deductions. The run grows the price by forecast_models.home_price, "
      + "adds its uncertainty band, works out the sale tax at every price across it, and saves the sale_proceeds plot data."));
}
