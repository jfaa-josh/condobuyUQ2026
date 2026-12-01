// Section 11, capital markets: the rent branch's portfolio.
// This file is the section's plug-in unit: its schema (`section11()`, rendered by pages/inputs.js), its own
// editors and its derived preview. sections/index.js lists the sections in order.

import { el, table, td } from "../core/dom.js";
import { marginalRate, ratePct, tableFor, usd } from "../core/format.js";
import { deck } from "../core/state.js";
import { RESIDENCE_STATES, TAX_FEDERAL, householdTaxable } from "../inputs/tax.js";

export function section11() {
  return {
    n: 11, id: "capital_markets", title: "Capital markets",
    intro: "The rent branch keeps your own cash instead of buying, and invests it: split at closing between a market account and a cash account, held to the horizon with no rebalancing, then sold. Interest and dividends are taxed every year and reinvested after tax; the market account's gain is taxed at the sale. Taxes use your residence state and the section 9 household facts. The same split, cash yield and dividends also hold the buy-vs-rent difference fund: each month, whichever household spends less invests the gap.",
    groups: [
      { title: "What's invested and how it's split", fields: [
        { path: "capital_markets.initial_investment", label: "Invested at closing", kind: "constant", type: "custom", render: investedAmount,
          hint: "Your personal cash at closing (section 4), never the family loan: it wouldn't exist to invest if you rented." },
        { path: "capital_markets.allocation", label: "Market / cash split", kind: "constant", type: "custom", render: allocationSplit,
          hint: "Fractions of the amount above, adding up to 100%. Each account then grows on its own (no rebalancing)." }
      ]},
      { title: "Cash account", fields: [
        { path: "capital_markets.cash_yield", label: "Cash interest rate", kind: "constant", type: "percent", step: 0.05, max: 20,
          hint: "Annual rate, held constant. Taxed every year as ordinary income; the rest stays in cash." }
      ]},
      { title: "Market account · price growth from forecast_models.market, plus dividends", fields: [
        { path: "capital_markets.dividends.paying_fraction", label: "Share that pays dividends", kind: "constant", type: "percent", step: 5, max: 100,
          hint: "Of the market account. 100% = everything pays at the yield below." },
        { path: "capital_markets.dividends.yield", label: "Dividend yield", kind: "constant", type: "percent", step: 0.05, max: 20,
          hint: "Annual yield of the holdings that pay. The S&P 500's has been roughly 1.2–1.5% recently. Taxed every year as qualified dividends (capital-gain rates + 3.8% NIIT; ordinary rates in Colorado), then reinvested." }
      ]}
    ],
    preview: previewCapitalMarkets
  };
}

// Read-only: the amount comes from acquisition.personal_cash_at_closing (repainted when section 4 changes).
export function investedAmount(wrap) {
  const box = el("div", "ids");
  const paint = () => { box.textContent = ""; box.append(el("span", "pill neutral mono", usd.format(deck.acquisition.personal_cash_at_closing) + " · from section 4")); };
  paint(); wrap._repaint = paint;
  wrap.append(box);
}

// One input (market %), cash = 100% − market, so the two always add up to 1.
export function allocationSplit(wrap, onChange, err) {
  const a = deck.capital_markets.allocation;
  const i = el("input"); i.type = "number"; i.min = 0; i.max = 100; i.step = 5; i.inputMode = "decimal";
  i.value = +(a.market * 100).toFixed(4); i.setAttribute("aria-label", "Market share, percent");
  const box = el("div", "affix"); box.append(el("span", null, "market"), i, el("span", null, "%"));
  const cash = el("div", "ids");
  const paint = () => { cash.textContent = ""; cash.append(el("span", "pill neutral", "cash " + ratePct(a.cash))); };
  i.addEventListener("input", () => {
    const v = parseFloat(i.value);
    if (!Number.isFinite(v) || v < 0 || v > 100) { err.textContent = "Must be between 0 and 100."; return; }
    err.textContent = "";
    a.market = v / 100; a.cash = +(1 - v / 100).toFixed(10);
    paint(); onChange();
  });
  paint();
  wrap.append(box, cash);
}

export function previewCapitalMarkets(box) {
  const cm = deck.capital_markets, s = deck.scenario, fed = TAX_FEDERAL, t = deck.taxes;
  const invested = deck.acquisition.personal_cash_at_closing;
  const market = invested * cm.allocation.market, cash = invested * cm.allocation.cash;
  const divYield = cm.dividends.paying_fraction * cm.dividends.yield;
  const interest = cash * (Math.pow(1 + cm.cash_yield / 12, 12) - 1), dividends = market * divYield;
  const { ti } = householdTaxable();
  const niit = t.household_agi > fed.niit.magi_threshold ? fed.niit.rate : 0;
  const rows = s.residency_state.map((r) => {
    const res = RESIDENCE_STATES[r];
    const stateRate = res && res.income_tax ? marginalRate(ti, tableFor(res.income_tax, s.closing_year)) : 0;
    const ordinary = marginalRate(ti, fed.ordinary) + niit + stateRate, qualified = marginalRate(ti, fed.ltcg) + niit + stateRate;
    const tr = el("tr");
    tr.append(td(res ? res.name : r), td(ratePct(ordinary), "num"), td(ratePct(qualified), "num"),
      td(usd.format(interest * ordinary + dividends * qualified), "num"), td(ratePct(qualified) + "+", "num dim"));
    return tr;
  });
  const stats = el("div", "stat-row");
  [[usd.format(market) + " / " + usd.format(cash), "market / cash at closing"], [ratePct(divYield), "effective dividend yield"],
   [usd.format(interest), "interest, year 1"], [usd.format(dividends), "dividends, year 1 (before growth)"]]
    .forEach(([v, l]) => { const d = el("div", "stat"); d.append(el("b", null, v), el("small", null, l)); stats.append(d); });
  box.append(stats,
    table([["Residence"], ["Interest rate", 1], ["Dividend rate", 1], ["Year-1 tax", 1], ["Sale-gain rate", 1]], rows),
    el("p", "hint", "Approximate: marginal rates at your current income (federal + 3.8% NIIT if it applies + your residence state; investment income isn't Colorado-source for a nonresident). "
      + "The run adds the market's price growth and its uncertainty (forecast_models.market), taxes each year's whole return with and without the portfolio, "
      + "taxes the sale's gain on top of the final year (which can reach the 20% bracket), and saves the portfolio plot data."));
}
