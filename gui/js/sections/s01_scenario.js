// Section 1, scenario: what buying is compared with, the two switches (rental property, gift or 0% loan), and every
// sweep; the run is their cross product. Every sweep uses the one add/remove control (inputs/fields.js sweepList).
// This file is the section's plug-in unit: its schema (`section01()`, rendered by pages/inputs.js), its own
// editors and its derived preview. sections/index.js lists the sections in order.

import { COMPARISONS } from "../core/brand.js";
import { el } from "../core/dom.js";
import { pct, scenarioName } from "../core/format.js";
import { deck } from "../core/state.js";
import { managerKeep, planNights } from "../inputs/approx.js";
import { RESIDENCE_STATES } from "../inputs/tax.js";

export const renting = () => deck.scenario.rental_property !== false;
export const hasGift = () => deck.scenario.gift_or_loan === true;
export const rentsAPlace = () => deck.scenario.comparison === "rent_and_invest";

export function section01() {
  return {
    n: 1, id: "scenario", title: "What to compare",
    intro: "Pick what buying is up against, then the values to compare. Every combination is worked out side by side.",
    more: "Each combination is one way of buying, and each takes about the same time to run, so the total grows quickly as you add values. Each is compared with the other side for the same closing date, holding time and tax home state.",
    groups: [
      { title: "Buying, compared with", fields: [
        { path: "scenario.comparison", label: "The other side", kind: "constant", type: "custom", render: renderComparison, wide: true }
      ]},
      // Each switch sits just above the inputs it hides, so a toggle shows what goes and comes back (user, 2026-12-07).
      { title: "Values to compare", fields: [
        { path: "scenario.purchase_price", label: "Purchase price", kind: "sweep", type: "sweep", editor: "money", min: 1 },
        { path: "scenario.horizon_months", label: "Time until you sell", kind: "sweep", type: "sweep", editor: "held", min: 1, max: 600,
          hint: "Years and months from closing to the sale.", more: "At the sale both sides cash out and pay their taxes: the property is sold, and so are the other side's investments. A time that isn't whole years ends with a short final year." },
        { path: "scenario.closing_date", label: "Closing date", kind: "sweep", type: "sweep", editor: "month", aliases: ["scenario.closing_month", "scenario.closing_year"],
          hint: "When you'd buy. Everything counts from here.", more: "Seasons, tax years, reassessments and HOA charges, and yearly lease increases all count from the closing month and year." },
        { path: "scenario.residency_state", label: "Tax home state", kind: "sweep", type: "sweep", editor: "choice", options: () => Object.entries(RESIDENCE_STATES).map(([k, v]) => [k, v.name]),
          hint: "Where you're a resident for income tax, on both sides.", more: "Staying in the property more than the property state's limit (183 days in Colorado) can make you a resident there. The check warns you when a plan does that; it never changes your choice." },
        { path: "scenario.main_home", label: "Your main home", kind: "constant", type: "custom", wide: true, render: switchField("main_home", "You'd live there most of the year"),
          hint: "Only where your tax home state is the property's state.",
          more: "It sets the loan type (a main-home loan) and lets the home-sale tax exclusion apply (up to $500,000 of gain, after living there 2 of the last 5 years). Off: a second home or a rental, wherever your tax home is." },
        { path: "scenario.personal_use_plan", label: "Your own use", kind: "sweep", type: "sweep", editor: "choice", wide: true,
          options: () => deck.personal_use.plans.map((p) => [p.name, p.name + " · " + planNights(p) + " nights"]),
          hint: "Add plans under Using it yourself.", more: "A plan sets your own nights in the property: how many are left to rent, how it's taxed, and the utility bills." },
        { path: "scenario.gift_or_loan", label: "Gift or 0% loan", kind: "constant", type: "custom", wide: true, render: switchField("gift_or_loan", "Money toward the purchase at no interest"),
          hint: "From family, say. Its amount is under Purchase and cash." },
        { path: "scenario.gift_or_loan_repaid_at_sale", label: "Gift or 0% loan at the sale", kind: "sweep", type: "sweep", editor: "choice", when: hasGift,
          options: [[true, "paid back"], [false, "not paid back"]],
          more: "Paid back: the whole amount (no interest) comes out of the sale money. Not paid back: it's a gift, forgiven, or repaid later from other money." },
        { path: "scenario.rental_property", label: "Rental property", kind: "constant", type: "custom", wide: true, render: switchField("rental_property", "Rent it out when you're not using it"),
          hint: "Off: you only use it yourself, and the rental pages are hidden." },
        { path: "scenario.rental_manager", label: "Who manages the rental", kind: "sweep", type: "sweep", editor: "choice", when: renting, wide: true,
          options: () => deck.rental_operations.managers.map((m) => [m.name, (m.name === "self" ? "Manage it yourself" : m.name) + " · you keep " + pct(managerKeep(m), 1)]),
          hint: "Add managers under Renting it out.", more: "Only the fees and the type of loan change with the manager. How often the property rents, and for how much, comes from your rental data either way." }
      ]}
    ],
    preview: previewScenario
  };
}

// The other side of the comparison: one card each; "Another property" is shown, greyed, as coming later.
function renderComparison(wrap, onChange) {
  const box = el("div", "choice-cards"); box.setAttribute("role", "radiogroup"); box.setAttribute("aria-label", "Buying, compared with");
  const paint = () => {
    box.textContent = "";
    Object.entries(COMPARISONS).forEach(([key, c]) => {
      const card = el("label", "choice-card" + (c.planned ? " planned" : "")), i = el("input");
      i.type = "radio"; i.name = "comparison"; i.value = key; i.checked = deck.scenario.comparison === key; i.disabled = !!c.planned;
      i.addEventListener("change", () => { deck.scenario.comparison = key; onChange(); });
      const body = el("span", "choice-body");
      body.append(el("b", null, c.label + (c.planned ? " (coming later)" : "")), el("small", null, c.text));
      card.append(i, body); box.append(card);
    });
  };
  paint(); wrap._repaint = paint;
  wrap.append(box);
}

// An on/off switch for scenario[key].
function switchField(key, text) {
  return (wrap, onChange) => {
    const lab = el("label", "switch"), i = el("input");
    i.type = "checkbox"; i.setAttribute("role", "switch");
    i.addEventListener("change", () => { deck.scenario[key] = i.checked; onChange(); });
    lab.append(i, el("span", "switch-track"), el("span", null, text));
    const paint = () => { i.checked = deck.scenario[key] === true; };
    paint(); wrap._repaint = paint;
    wrap.append(lab);
  };
}

// The sweeps that count: the gift's when it's on, the managers' when renting it out.
export function sweptLists() {
  const s = deck.scenario;
  return { closing_date: s.closing_date, horizon_months: s.horizon_months, purchase_price: s.purchase_price, residency_state: s.residency_state,
    gift_or_loan_repaid_at_sale: hasGift() ? s.gift_or_loan_repaid_at_sale : [null], rental_manager: renting() ? s.rental_manager : [null],
    personal_use_plan: s.personal_use_plan };
}

export function previewScenario(box) {
  const lists = sweptLists(), keys = Object.keys(lists);
  const n = keys.reduce((a, k) => a * lists[k].length, 1);
  const stats = el("div", "stat-row");
  const d = el("div", "stat"); d.append(el("b", null, String(n)), el("small", null, n === 1 ? "way of buying to run" : "ways of buying to run")); stats.append(d);
  const varies = keys.filter((k) => lists[k].length > 1);
  const ids = el("div", "ids");
  let combos = [{}];
  keys.forEach((k) => { combos = combos.flatMap((c) => lists[k].map((v) => ({ ...c, [k]: v }))); });
  combos.slice(0, 200).forEach((c) => ids.append(el("span", "pill neutral", scenarioName(c, varies.length ? varies : ["purchase_price"]))));
  if (combos.length > 200) ids.append(el("span", "hint", "… and " + (combos.length - 200) + " more"));
  box.append(stats, el("p", "hint", "The ways of buying:"), ids);
}
