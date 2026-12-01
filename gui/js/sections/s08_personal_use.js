// Section 8, personal use: owner-stay plans and alternate lodging.
// This file is the section's plug-in unit: its schema (`section08()`, rendered by pages/inputs.js), its own
// editors and its derived preview. sections/index.js lists the sections in order.

import { el, table, td } from "../core/dom.js";
import { DAYS, MONTHS, MONTH_KEYS, usd } from "../core/format.js";
import { deck } from "../core/state.js";
import { latentOptions, approxTaxClass, planNights, rentalMonthFit } from "../inputs/approx.js";
import { monthGrid, personalMonthMap, removeButton } from "../inputs/fields.js";
import { MANAGER_NAME } from "./s07_rental_operations.js";

export function section08() {
  return {
    n: 8, id: "personal_use", title: "Personal use",
    intro: "Your own use of the condo (buy branch): the nights you stay in it yourself, as named plans you can compare, and what you'd pay for lodging elsewhere while it's rented out. Both are your own estimates, used exactly as entered. Nothing here is fitted.",
    groups: [
      { title: "Your own nights in the unit", fields: [
        { path: "personal_use.plans", label: "Personal-use plans", kind: "constant", type: "custom", render: renderPlans, wide: true,
          hint: "Named plans you can compare (section 1's Personal-use plan sweep picks which ones run). Each is your nights in the unit per month: whole nights, the same every year (February = 28); unrented friends/family stays count too. Used three ways: nights left to rent = days − these (section 7); the tax use class (section 9) compares them with rented nights; utilities count them as occupied days (section 6). The first plan is used for deck-wide figures (section 7's fit and manager comparison)." }
      ]},
      { title: "Alternate lodging · charged in full every month, exactly as entered", fields: [
        { path: "personal_use.alternate_lodging_cost_by_month", label: "What you'll pay to stay elsewhere, per month", kind: "constant", type: "custom", wide: true,
          render: personalMonthMap("alternate_lodging_cost_by_month", { max: 100000, step: 50, what: "Lodging cost", total: (t) => usd.format(t) + " a year, before growth" }),
          hint: "Today's dollars. The model does NOT prorate this by your own nights or by bookings, so work out the real cost and enter that. A full-month lease while you still stay in the unit a night or two → the full lease price; about half the month → about half; a few nights at a time → nights × nightly rate; nowhere else → 0. A personal cost: not tax-deductible, not in the carrying-cost totals." },
        { path: "personal_use.alternate_lodging_growth_latent", label: "Growth driver", kind: "constant", type: "select", options: latentOptions(),
          hint: "Default adr: the same short-term-rental market as your own nightly rate. The amounts above are taken as known; the uncertainty comes from the driver's growth." }
      ]}
    ],
    preview: previewPersonal
  };
}

export function renderPlans(wrap, onChange, err) {
  const list = deck.personal_use.plans;
  const box = el("div", "sources");
  const paint = () => {
    box.textContent = "";
    list.forEach((plan, idx) => {
      const card = el("div", "source");
      const head = el("div", "source-head");
      const name = el("input", "source-name"); name.type = "text"; name.value = plan.name; name.spellcheck = false;
      name.setAttribute("aria-label", "Plan name");
      name.addEventListener("input", () => {
        const v = name.value.trim();
        if (!MANAGER_NAME.test(v)) { err.textContent = "Names: lowercase letters, digits and _ only (they're part of scenario names)."; return; }
        if (list.some((x) => x !== plan && x.name === v)) { err.textContent = "'" + v + "' is already a plan."; return; }
        err.textContent = "";
        const old = plan.name;
        plan.name = v;
        deck.scenario.personal_use_plan = deck.scenario.personal_use_plan.map((n) => n === old ? v : n);
        onChange();
      });
      const total = el("span", "pill neutral");
      const paintTotal = () => { total.textContent = planNights(plan) + " nights a year" + (idx === 0 ? " · first plan" : ""); };
      head.append(name, total, removeButton("Remove plan " + plan.name, () => {
        if (list.length === 1) { err.textContent = "Keep at least one plan."; return; }
        list.splice(idx, 1);
        const left = deck.scenario.personal_use_plan.filter((n) => n !== plan.name);
        deck.scenario.personal_use_plan = left.length ? left : [list[0].name];
        err.textContent = "";
        paint(); onChange();
      }));
      paintTotal();
      card.append(head, monthGrid(plan.personal_use_days_by_month, { maxFn: (i) => DAYS[i], step: 1, what: plan.name + " nights" },
        () => { paintTotal(); onChange(); }, err));
      box.append(card);
    });
  };
  const add = el("button", "btn ghost", "Add plan"); add.type = "button";
  add.addEventListener("click", () => {
    let k = list.length + 1; while (list.some((x) => x.name === "plan_" + k)) k++;
    list.push({ name: "plan_" + k, personal_use_days_by_month: { ...list[list.length - 1].personal_use_days_by_month } });
    paint(); onChange();
  });
  paint();
  wrap.append(box, add, el("p", "hint", "A new plan starts as a copy of the last one, and isn't in the run until you tick it under section 1's Personal-use plan sweep."));
}

export function previewPersonal(box) {
  const pu = deck.personal_use, cost = pu.alternate_lodging_cost_by_month, plans = pu.plans;
  const fit = rentalMonthFit();
  const swept = deck.scenario.personal_use_plan;
  let lodgingTot = 0;
  const rows = MONTH_KEYS.map((m, i) => {
    lodgingTot += cost[m];
    const tr = el("tr");
    tr.append(td(MONTHS[i]), td(String(DAYS[i]), "num dim"));
    plans.forEach((p) => tr.append(td(String(p.personal_use_days_by_month[m]), "num")));
    tr.append(td(usd.format(cost[m]), "num"));
    return tr;
  });
  const tot = el("tr");
  tot.append(td("Year"), td("365", "num dim"));
  plans.forEach((p) => tot.append(td(String(planNights(p)), "num")));
  tot.append(td(usd.format(lodgingTot), "num"));
  rows.push(tot);
  const planRows = plans.map((p) => {
    const days = p.personal_use_days_by_month, t = approxTaxClass(days);
    const avail = MONTH_KEYS.reduce((a, m, i) => a + DAYS[i] - days[m], 0);
    const tr = el("tr");
    tr.append(td(p.name), td(String(t.personal), "num"), td(String(avail), "num"), td(fit ? t.rented.toFixed(0) : "—", "num dim"),
      td(el("span", "pill " + (t.cls === "rental" ? "ok" : t.cls === "mixed_use" ? "warn" : "neutral"), t.cls)),
      td(t.headroom == null ? "—" : (t.headroom >= 0 ? "+" : "") + t.headroom.toFixed(1), "num" + (t.headroom != null && t.headroom < 0 ? " dim" : "")),
      td(swept.includes(p.name) ? "yes" : "no", swept.includes(p.name) ? "" : "dim"));
    return tr;
  });
  const stats = el("div", "stat-row");
  [[plans.length + (plans.length === 1 ? " plan" : " plans"), swept.length + " in the run"],
   [usd.format(lodgingTot), "alternate lodging, year 1 (before growth, every plan)"]]
    .forEach(([v, l]) => { const d = el("div", "stat"); d.append(el("b", null, v), el("small", null, l)); stats.append(d); });
  box.append(stats,
    el("p", "hint", "Each plan, year 1 (rented nights from section 7's approximate fit):"),
    table([["Plan"], ["Your nights", 1], ["Left to rent", 1], ["Rented (approx.)", 1], ["Tax class (approx.)"], ["Headroom", 1], ["In the run"]], planRows),
    el("p", "hint", "Headroom: personal nights you could add before the year counts as mixed_use (more than 14 nights or 10% of rented nights); negative = already over it. "
      + "The run classifies on median rented nights, so a borderline case can differ."),
    table([["Month"], ["Days", 1], ...plans.map((p) => [p.name, 1]), ["Alternate lodging", 1]], rows),
    el("p", "hint", "Alternate lodging is charged exactly as entered, every month, under every plan, whatever your own nights or bookings, then grown by "
      + pu.alternate_lodging_growth_latent + " in the run."));
}
