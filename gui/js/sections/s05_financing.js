// Section 5, financing (the mortgage). The loan TYPE (main home, second home, investment) isn't picked here: each
// comparison gets one from What to compare (your main home, renting it out, the manager); the loan PRODUCT (fixed,
// interest-only, DSCR) is picked here. Only the rates the comparisons use are shown, and PMI is greyed out when no
// comparison would pay it (user, 2026-12-08).
// This file is the section's plug-in unit: its schema (`section05()`, rendered by pages/inputs.js), its own
// editors and its derived preview. sections/index.js lists the sections in order.

import { el, table, td } from "../core/dom.js";
import { pct, usd } from "../core/format.js";
import { deck } from "../core/state.js";
import { acqFor, ioMonths, LOAN_CLASSES, LOAN_PRODUCTS, loanCombos, loanRate, minDown, payment } from "../inputs/approx.js";
import { renting } from "./s01_scenario.js";

const product = () => deck.financing.loan_product || "fixed";
const SHORT = { fixed: "fixed rate", interest_only: "interest-only", dscr: "DSCR" };
const uses = (test) => loanCombos().some(test);
const usesRate = (cls) => () => uses((c) => c.cls === cls && c.product !== "dscr");
const selfManagedSwept = () => renting() && deck.scenario.rental_manager.some((n) => (deck.rental_operations.managers.find((m) => m.name === n) || {}).managed_by === "self")
  && deck.scenario.residency_state.some((r) => !(deck.scenario.main_home === true && r === deck.property.state));

export function section05() {
  return {
    n: 5, id: "financing", title: "Mortgage",
    intro: "The kind of loan and its terms. Each comparison's loan type follows from What to compare.",
    more: "Main home: switched on under What to compare, with the property's state as your tax home. Otherwise, a property you don't rent out gets a second-home loan, one a company manages gets an investment loan, and one you manage yourself gets the type you pick below.",
    groups: [
      { title: "The loan", fields: [
        { path: "financing.loan_product", label: "Kind of loan", kind: "constant", type: "select",
          options: Object.entries(LOAN_PRODUCTS).map(([k, v]) => [k, k === "arm" ? v + " · coming later" : v, k === "arm"]),
          hint: "DSCR loans are for a rental that isn't your main home; a main home keeps a fixed rate.",
          more: "Fixed rate: the same payment every month. Interest-only: you pay only the interest for the first years, then the loan is paid off over the rest of the term; lenders charge a little more. DSCR: an investor loan approved on the rental's income instead of yours (a debt service coverage ratio); usually 20% down or more. Neither interest-only nor DSCR loans have mortgage insurance." },
        { path: "financing.interest_only.years", label: "Interest-only for", kind: "constant", type: "number", unit: "years", min: 1, max: 49, step: 1,
          when: () => product() === "interest_only", hint: "Then paid off over the rest of the loan length." },
        { path: "financing.self_managed_rental_loan", label: "Loan type for a rental you manage yourself", kind: "constant", type: "select", when: selfManagedSwept,
          options: [["second_home", "Second-home loan"], ["investment", "Investment loan"]],
          hint: "Lenders differ: a busy rental calendar can make it an investment loan." }
      ]},
      { title: "Rates", fields: [
        { path: "financing.mortgage_rate.primary_residence", label: "Main-home loan", kind: "constant", type: "percent", step: 0.125, max: 20, when: usesRate("primary_residence") },
        { path: "financing.mortgage_rate.second_home", label: "Second-home loan", kind: "constant", type: "percent", step: 0.125, max: 20, when: usesRate("second_home") },
        { path: "financing.mortgage_rate.investment", label: "Investment loan", kind: "constant", type: "percent", step: 0.125, max: 20, when: usesRate("investment"), hint: "Usually 0.5–1 point above a second-home loan." },
        { path: "financing.interest_only.rate_premium", label: "Extra rate for interest-only", kind: "constant", type: "percent", step: 0.125, max: 10, when: () => product() === "interest_only",
          hint: "Added to the loan type's rate." },
        { path: "financing.dscr.rate", label: "DSCR loan", kind: "constant", type: "percent", step: 0.125, max: 20, when: () => uses((c) => c.product === "dscr") },
        { path: "financing.pmi_annual_rate", label: "Mortgage insurance (PMI) a year", kind: "constant", type: "percent", step: 0.05, max: 10,
          hint: "% of the loan, while the loan is over 80% of the price.", idle: pmiIdle, busy: pmiBusy,
          more: "It stops when the balance reaches 78% of the price. Often 0.3–1.5% a year, depending on your credit and down payment. Only fixed-rate loans have it. For taxes it counts like interest (from 2026, for incomes up to about $110,000)." }
      ]},
      { title: "DSCR loan", when: () => uses((c) => c.product === "dscr"), fields: [
        { path: "financing.dscr.interest_only_years", label: "Interest-only for", kind: "constant", type: "number", unit: "years", min: 0, max: 49, step: 1, hint: "0 for none." },
        { path: "financing.dscr.min_ratio", label: "Lender's minimum ratio", kind: "constant", type: "number", min: 0, max: 9.99, step: 0.05,
          hint: "Rent ÷ (payment, property tax, insurance, HOA); often 1.0–1.25.", more: "The run warns when the first year's expected rent doesn't reach it. Many lenders count only part of a short-term rental's income." }
      ]},
      { title: "Each comparison's loan", fields: [
        { path: "financing.loan_kinds", label: "Tax home state: loan type · kind of loan · rate", kind: "constant", type: "custom", wide: true, render: renderLoanKinds,
          hint: "The loan type follows from What to compare: a main-home loan if it's your main home, a second-home loan if you don't rent it out, an investment loan if a company manages the rental, and the type picked above if you manage it yourself." }
      ]},
      { title: "Loan terms", fields: [
        { path: "financing.loan_term_years", label: "Loan length", kind: "constant", type: "number", unit: "years", min: 1, max: 50, step: 1 },
        { path: "financing.points", label: "Points", kind: "constant", type: "percent", step: 0.125, max: 20,
          hint: "Paid to the lender for a lower rate, as a % of the loan.", more: "Paid at closing and included in the loan here. For taxes they count as interest: all in the first year for your main home, otherwise spread over the loan's life, with the rest when you sell." },
        { path: "financing.non_warrantable_premium", label: "Extra rate for this building", kind: "constant", type: "percent", step: 0.125, max: 5, hint: "0 unless it's a condo in a project that isn't “warrantable”.", more: "Lenders charge more when a condo project doesn't meet the usual rules (non-warrantable). Added to every rate above." }
      ]},
      { title: "Coming later", muted: true, fields: [
        { path: "financing.arm", label: "Adjustable rate (ARM)", kind: "constant", type: "plain", text: "Needs a forecast of future rates. Not modeled yet." },
        { path: "financing.refinance", label: "Refinancing", kind: "constant", type: "plain", text: "Not modeled yet: the loan keeps its terms until you sell." }
      ]}
    ],
    preview: previewFinancing
  };
}

// PMI applies only to a fixed-rate loan over 80% of the price: the largest such loan ÷ price, or null if none.
function pmiShare() {
  const fixed = loanCombos().some((c) => c.product === "fixed");
  if (!fixed) return null;
  return Math.max(...deck.scenario.purchase_price.map((price) => acqFor(price).loan / price));
}
// The PMI field is greyed out, saying why, when no comparison would pay it.
function pmiIdle() {
  if (!loanCombos().some((c) => c.product === "fixed")) return "Not charged: interest-only and DSCR loans don't have it.";
  const share = pmiShare();
  return share > 0.8 ? null : "Not charged: your loan is " + pct(share, 0) + " of the price or less (PMI starts above 80%).";
}
function pmiBusy() {
  return "% of the loan, while the loan is over 80% of the price (yours: up to " + pct(pmiShare(), 0) + ").";
}

// What each tax home state's comparisons get: loan type, kind and rate.
function renderLoanKinds(wrap) {
  const box = el("div", "ids");
  const paint = () => {
    box.textContent = "";
    const seen = new Set();
    loanCombos().forEach(({ res, cls, product: p }) => {
      const key = res + cls + p;
      if (seen.has(key)) return;
      seen.add(key);
      const fell = (deck.financing.loan_product === "dscr" && p !== "dscr") ? " (DSCR isn't for a main home)" : "";
      box.append(el("span", "pill neutral", res + ": " + LOAN_CLASSES[cls] + " loan · " + SHORT[p] + " · " + pct(loanRate(cls, p)) + fell));
    });
  };
  paint(); wrap._repaint = paint;
  wrap.append(box);
}

// Shown open, not folded under "Show the details": the table IS the check here (.always).
export function previewFinancing(host) {
  const f = deck.financing, s = deck.scenario, box = el("div", "always stack-sm");
  host.append(box);
  const seen = new Set(), rows = [];
  let low = false;
  const anyIo = loanCombos().some((c) => ioMonths(c.product) > 0), anyFixed = loanCombos().some((c) => c.product === "fixed");
  loanCombos().forEach(({ res, cls, product: p }) => {
    const key = cls + p;
    if (seen.has(key)) return;
    seen.add(key);
    s.purchase_price.forEach((price) => {
      const loan = acqFor(price).loan, rate = loanRate(cls, p), io = ioMonths(p), down = 1 - loan / price;
      const first = io ? loan * rate / 12 : payment(loan, rate, f.loan_term_years);
      const later = io ? payment(loan, rate, f.loan_term_years - io / 12) : null;
      const pmi = p === "fixed" && loan > 0.8 * price ? f.pmi_annual_rate * loan / 12 : 0;
      const short = down < minDown(p, cls) - 1e-9;
      low = low || short;
      const tr = el("tr");
      const downCell = short ? el("span", "pill warn", pct(down, 1) + " · under " + pct(minDown(p, cls), 0)) : pct(down, 1);
      tr.append(td(LOAN_CLASSES[cls] + " loan · " + SHORT[p]), td(usd.format(price), "num"), td(loan < 0 ? "—" : usd.format(loan), "num"),
        td(downCell, "num"), td(pct(rate), "num"), td(loan < 0 || !Number.isFinite(first) ? "—" : usd.format(first), "num"));
      if (anyIo) tr.append(td(later == null ? "—" : usd.format(later), "num" + (later == null ? " dim" : "")));
      if (anyFixed) tr.append(td(pmi ? usd.format(pmi) : "—", "num" + (pmi ? "" : " dim")));
      rows.push(tr);
    });
  });
  const io = Math.max(...loanCombos().map((c) => ioMonths(c.product)));
  box.append(table([["Loan"], ["Price", 1], ["Amount", 1], ["Down payment", 1], ["Rate", 1], ["Monthly payment", 1],
    ...(anyIo ? [["After " + io / 12 + " years", 1]] : []), ...(anyFixed ? [["PMI a month", 1]] : [])], rows));
  if (low) box.append(el("p", "f-warn", "A down payment under the usual minimum for that loan: a lender may not approve it. The run still works it out."));
  box.append(el("p", "hint", "Down payment = 1 − loan ÷ price (the closing costs and points are in the loan here). Payments over " + f.loan_term_years + " years, extra rate included."));
}
