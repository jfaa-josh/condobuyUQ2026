// Section 11, capital markets: the rent branch's portfolio.
// This file is the section's plug-in unit: its schema (`section11()`, rendered by pages/inputs.js), its own
// editors and its derived preview. sections/index.js lists the sections in order.

import { el, table, td } from "../core/dom.js";
import { marginalRate, ratePct, tableFor, usd } from "../core/format.js";
import { accept, reject } from "../core/invalid.js";
import { deck } from "../core/state.js";
import { firstClosing } from "../inputs/approx.js";
import { RESIDENCE_STATES, TAX_FEDERAL, householdTaxable } from "../inputs/tax.js";

export function section11() {
  return {
    n: 11, id: "capital_markets", title: "Investing the cash instead",
    intro: "If you don't buy, your cash is invested until the end: part in the stock market, part in a cash account.",
    more: "The split is set once, at closing, with no rebalancing. Interest and dividends are taxed every year and what's left is reinvested; the gain in the market account is taxed at the end. The same split and yields also apply to the difference fund: each month, whoever spends less (the buyer or the other side) invests the gap.",
    groups: [
      { title: "How it's invested", fields: [
        { path: "capital_markets.initial_investment", label: "Invested at closing", kind: "constant", type: "custom", render: investedAmount,
          hint: "Your own cash, from Purchase and cash." },
        { path: "capital_markets.allocation", label: "Share in the stock market", kind: "constant", type: "custom", render: allocationSplit,
          hint: "The rest goes to the cash account." }
      ]},
      { title: "Cash account", fields: [
        { path: "capital_markets.cash_yield", label: "Interest rate", kind: "constant", type: "percent", step: 0.05, max: 20,
          hint: "Per year, the same every year." }
      ]},
      { title: "Stock market account", fields: [
        { path: "capital_markets.dividends.paying_fraction", label: "Share that pays dividends", kind: "constant", type: "percent", step: 5, max: 100,
          hint: "100% for a broad index fund." },
        { path: "capital_markets.dividends.yield", label: "Dividend yield", kind: "constant", type: "percent", step: 0.05, max: 20,
          hint: "Per year. The S&P 500: about 1.2–1.5% lately.", more: "Of the holdings that pay. Taxed every year as qualified dividends (capital-gain rates, plus the 3.8% investment tax if it applies; ordinary rates in Colorado), then reinvested. Price growth comes from the stock market forecast." }
      ]}
    ],
    preview: previewCapitalMarkets
  };
}

// Read-only: the amount comes from acquisition.personal_cash_at_closing (repainted when section 4 changes).
export function investedAmount(wrap) {
  const box = el("div", "ids");
  const paint = () => { box.textContent = ""; box.append(el("span", "pill neutral mono", usd.format(deck.acquisition.personal_cash_at_closing) + "")); };
  paint(); wrap._repaint = paint;
  wrap.append(box);
}

// One input (market %), cash = 100% − market, so the two always add up to 1.
export function allocationSplit(wrap, onChange, err) {
  const a = deck.capital_markets.allocation;
  const i = el("input"); i.type = "number"; i.min = 0; i.max = 100; i.step = 5; i.inputMode = "decimal";
  i.value = +(a.market * 100).toFixed(4); i.setAttribute("aria-label", "Market share, percent");
  const box = el("div", "affix"); box.append(i, el("span", null, "%"));
  const cash = el("div", "ids");
  const paint = () => { cash.textContent = ""; cash.append(el("span", "pill neutral", "in cash: " + ratePct(a.cash))); };
  i.addEventListener("input", () => {
    const v = parseFloat(i.value);
    if (!Number.isFinite(v) || v < 0 || v > 100) { reject(i, err, "Must be between 0 and 100."); return; }
    accept(i, err);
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
    const stateRate = res && res.income_tax ? marginalRate(ti, tableFor(res.income_tax, firstClosing().year)) : 0;
    const ordinary = marginalRate(ti, fed.ordinary) + niit + stateRate, qualified = marginalRate(ti, fed.ltcg) + niit + stateRate;
    const tr = el("tr");
    tr.append(td(res ? res.name : r), td(ratePct(ordinary), "num"), td(ratePct(qualified), "num"),
      td(usd.format(interest * ordinary + dividends * qualified), "num"), td(ratePct(qualified) + "+", "num dim"));
    return tr;
  });
  const stats = el("div", "stat-row");
  [[usd.format(market) + " / " + usd.format(cash), "stock market / cash"], [ratePct(divYield), "dividend yield overall"],
   [usd.format(interest), "interest, year 1"], [usd.format(dividends), "dividends, year 1 (before growth)"]]
    .forEach(([v, l]) => { const d = el("div", "stat"); d.append(el("b", null, v), el("small", null, l)); stats.append(d); });
  box.append(stats,
    table([["Tax home state"], ["Tax on interest", 1], ["Tax on dividends", 1], ["Year-1 tax", 1], ["Tax on the gain", 1]], rows),
    el("p", "hint", "Approximate: rates at your current income (federal, the 3.8% investment tax if it applies, and your tax home state). "
      + "The run adds the market's growth and its uncertainty, works out each year's whole return with and without the investments, "
      + "and taxes the gain on top of the last year, which can reach a higher bracket."));
}
