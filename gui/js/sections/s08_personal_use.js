// Section 8, personal use: owner-stay plans and alternate lodging.
// This file is the section's plug-in unit: its schema (`section08()`, rendered by pages/inputs.js), its own
// editors and its derived preview. sections/index.js lists the sections in order.

import { el, table, td } from "../core/dom.js";
import { DAYS, MONTHS, MONTH_KEYS, usd } from "../core/format.js";
import { accept, note, reject } from "../core/invalid.js";
import { deck } from "../core/state.js";
import { latentLabel, latentOptions, approxTaxClass, planNights, rentalMonthFit, TAX_CLASSES } from "../inputs/approx.js";
import { monthGrid, personalMonthMap, removeButton } from "../inputs/fields.js";
import { MANAGER_NAME } from "./s07_rental_operations.js";

export function section08() {
  return {
    n: 8, id: "personal_use", title: "Using it yourself",
    intro: "If you buy: the nights you'd stay in the property, and what you'd pay to stay elsewhere the rest of the time.",
    groups: [
      { title: "Your own nights in the property", fields: [
        { path: "personal_use.plans", label: "Personal-use plans", kind: "constant", type: "custom", render: renderPlans, wide: true,
          hint: "Nights you'd stay each month. Add the plans to compare under What to compare.",
          more: "Whole nights, the same every year (February = 28). Friends and family staying free count too. The model uses them three ways: nights left to rent, how the property is taxed (your nights against rented nights), and utility use. The first plan is used for figures that don't belong to one comparison." }
      ]},
      { title: "Staying somewhere else", when: () => deck.scenario.comparison === "rent_and_invest", fields: [
        { path: "personal_use.alternate_lodging_cost_by_month", label: "What you'd pay for other lodging, per month", kind: "constant", type: "custom", wide: true,
          render: personalMonthMap("alternate_lodging_cost_by_month", { max: 100000, step: 50, what: "Lodging", total: (t) => usd.format(t) + " a year, before growth" }),
          hint: "Today's dollars, charged every month exactly as entered. 0 if you'd stay nowhere else.",
          more: "It isn't reduced by your own nights or by bookings, so enter the real cost: a full-month lease is its full price even if you spend a night or two in the property; a few nights at a time is nights × nightly price. A personal cost: not tax-deductible, and not in the ongoing-cost totals." },
        { path: "personal_use.alternate_lodging_growth_latent", label: "Grows with", kind: "constant", type: "select", options: latentOptions(),
          hint: "Normally the same as your own nightly rate." }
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
        if (!MANAGER_NAME.test(v)) { reject(name, err, "Names can use only small letters, digits and _ (no spaces)."); return; }
        if (list.some((x) => x !== plan && x.name === v)) { reject(name, err, "'" + v + "' is already a plan."); return; }
        accept(name, err);
        const old = plan.name;
        plan.name = v;
        deck.scenario.personal_use_plan = deck.scenario.personal_use_plan.map((n) => n === old ? v : n);
        onChange();
      });
      const total = el("span", "pill neutral");
      const paintTotal = () => { total.textContent = planNights(plan) + " nights a year" + (idx === 0 ? " · first plan" : ""); };
      head.append(name, total, removeButton("Remove plan " + plan.name, () => {
        if (list.length === 1) { note(err, "Keep at least one plan."); return; }
        list.splice(idx, 1);
        const left = deck.scenario.personal_use_plan.filter((n) => n !== plan.name);
        deck.scenario.personal_use_plan = left.length ? left : [list[0].name];
        note(err, "");
        paint(); onChange();
      }));
      paintTotal();
      card.append(head, monthGrid(plan.personal_use_days_by_month, { maxFn: (i) => DAYS[i], step: 1, what: plan.name + " nights" },
        () => { paintTotal(); onChange(); }, err));
      box.append(card);
    });
  };
  const add = el("button", "btn ghost", "Add a plan"); add.type = "button";
  add.addEventListener("click", () => {
    let k = list.length + 1; while (list.some((x) => x.name === "plan_" + k)) k++;
    list.push({ name: "plan_" + k, personal_use_days_by_month: { ...list[list.length - 1].personal_use_days_by_month } });
    paint(); onChange();
  });
  paint();
  wrap.append(box, add, el("p", "hint", "A new plan starts as a copy of the last one."));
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
      td(el("span", "pill " + (t.cls === "rental" ? "ok" : t.cls === "mixed_use" ? "warn" : "neutral"), TAX_CLASSES[t.cls] || t.cls)),
      td(t.headroom == null ? "—" : (t.headroom >= 0 ? "+" : "") + t.headroom.toFixed(1), "num" + (t.headroom != null && t.headroom < 0 ? " dim" : "")),
      td(swept.includes(p.name) ? "yes" : "no", swept.includes(p.name) ? "" : "dim"));
    return tr;
  });
  const stats = el("div", "stat-row");
  [[plans.length + (plans.length === 1 ? " plan" : " plans"), swept.length + " in the run"],
   [usd.format(lodgingTot), "other lodging, year 1 (every plan)"]]
    .forEach(([v, l]) => { const d = el("div", "stat"); d.append(el("b", null, v), el("small", null, l)); stats.append(d); });
  box.append(stats,
    el("p", "hint", "Each plan, year 1:"),
    table([["Plan"], ["Your nights", 1], ["Left to rent", 1], ["Rented (approx.)", 1], ["Taxed as (approx.)"], ["Nights to spare", 1], ["In the run"]], planRows),
    el("p", "hint", "Nights to spare: how many more nights you could stay before the property is taxed as part personal (more than 14 nights, or 10% of rented nights). Negative: already over. "
      + "The run uses its own rented nights, so a close call can differ."),
    table([["Month"], ["Days", 1], ...plans.map((p) => [p.name, 1]), ["Other lodging", 1]], rows),
    el("p", "hint", "Other lodging is the same under every plan, and grows with " + latentLabel(pu.alternate_lodging_growth_latent).toLowerCase() + " in the run."));
}
