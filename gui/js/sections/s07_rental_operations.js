// Section 7, rental operations: managers (fee options) and rental data sources.
// This file is the section's plug-in unit: its schema (`section07()`, rendered by pages/inputs.js), its own
// editors and its derived preview. sections/index.js lists the sections in order.

import { el, row, table, td } from "../core/dom.js";
import { DAYS, MONTHS, MONTH_KEYS, pct, usd } from "../core/format.js";
import { deck } from "../core/state.js";
import { latentOptions, firstPlanDays, managerKeep, rentalMonthFit, sourceAnnual } from "../inputs/approx.js";
import { monthGrid, numInput, removeButton } from "../inputs/fields.js";

export function section07() {
  return {
    n: 7, id: "rental_operations", title: "Rental operations",
    intro: "Short-term-rental revenue. You enter your raw data as sources; the model fits each calendar month's occupancy and nightly rate (ADR) from them. Predictions apply that occupancy to the nights you leave available (section 8). Enter every number before lodging tax: guests pay it on top and the manager remits it, so it never reduces your income.",
    groups: [
      { title: "Managers · the fee options section 1 sweeps over", fields: [
        { path: "rental_operations.managers", label: "Managers", kind: "constant", type: "custom", render: renderManagers, wide: true,
          hint: "Commissions: Airbnb/VRBO/agent fees passed through to you, taken off gross first (0 if the fee covers them). Fee: the manager's share of what's left, covering cleaning and platform costs. managed_by sets the loan class in section 5 (company → investment, self → second home). Names go into the scenario names results are stored under. The run's manager_comparison plot shows what each source nets under each manager." }
      ]},
      { title: "Model settings", fields: [
        { path: "rental_operations.adr_growth_latent", label: "ADR growth driver", kind: "constant", type: "select", options: latentOptions(), hint: "ADR's level comes from the sources; this only grows it over the horizon." },
        { path: "rental_operations.occupancy_adr_correlation", label: "Occupancy–ADR correlation", kind: "constant", type: "number", min: -1, max: 1, step: 0.05, hint: "How a year's occupancy surprise moves with its ADR surprise (e.g. a big snow year raises both). 0 = independent." }
      ]},
      { title: "Sources · every piece of rental data you have", fields: [
        { path: "rental_operations.sources", label: "Sources", kind: "constant", type: "custom", render: renderSources, wide: true, hint: "Occupancy = nights rented ÷ nights available to rent (nights minus the owner's own). ADR = gross ÷ nights rented, before lodging tax and fees (a month with no bookings has no ADR). Enter each year of history once, monthly if you have it. Convert ranges to one value yourself." }
      ]}
    ],
    preview: previewRental
  };
}

// Section 7: the named fee options (rental_operations.managers). Renaming one renames it in the section 1 sweep and
// in the source tags; removing one removes it from both.
export const MANAGER_NAME = /^[a-z0-9_]+$/;

export function renderManagers(wrap, onChange, err) {
  const ro = deck.rental_operations, list = ro.managers;
  const box = el("div", "stack-sm");
  const paint = () => {
    box.textContent = "";
    const rows = list.map((m, idx) => {
      const tr = el("tr");
      const keep = el("span", "mono");
      const paintKeep = () => { keep.textContent = pct(managerKeep(m), 1); };
      const name = el("input"); name.type = "text"; name.value = m.name; name.spellcheck = false; name.setAttribute("aria-label", "Manager name");
      name.addEventListener("input", () => {
        const v = name.value.trim();
        if (!MANAGER_NAME.test(v)) { err.textContent = "Names: lowercase letters, digits and _ only (they're part of scenario names)."; return; }
        if (list.some((x) => x !== m && x.name === v)) { err.textContent = "'" + v + "' is already a manager."; return; }
        err.textContent = "";
        const old = m.name;
        m.name = v;
        deck.scenario.rental_manager = deck.scenario.rental_manager.map((n) => n === old ? v : n);
        ro.sources.forEach((src) => { if (src.manager === old) src.manager = v; });
        onChange();
      });
      const by = el("select"); by.setAttribute("aria-label", "Managed by");
      [["company", "company"], ["self", "self"]].forEach(([v, t]) => { const o = el("option", null, t); o.value = v; by.append(o); });
      by.value = m.managed_by; by.addEventListener("change", () => { m.managed_by = by.value; onChange(); });
      const comm = el("div", "affix");
      comm.append(numInput(m.channel_commission_fraction, { min: 0, max: 99, step: 0.1, pct: true, label: m.name + " channel commissions %" }, (v) => { m.channel_commission_fraction = v; paintKeep(); onChange(); }, err), el("span", null, "%"));
      const fee = el("div", "affix");
      fee.append(numInput(m.mgmt_fee_fraction, { min: 0, max: 99, step: 1, pct: true, label: m.name + " management fee %" }, (v) => { m.mgmt_fee_fraction = v; paintKeep(); onChange(); }, err), el("span", null, "%"));
      paintKeep();
      tr.append(td(name, "cell-in"), td(by, "cell-in"), td(comm, "num cell-in"), td(fee, "num cell-in"), td(keep, "num"),
        td(removeButton("Remove manager " + m.name, () => {
          if (list.length === 1) { err.textContent = "Keep at least one manager."; return; }
          list.splice(idx, 1);
          const left = deck.scenario.rental_manager.filter((n) => n !== m.name);
          deck.scenario.rental_manager = left.length ? left : [list[0].name];
          ro.sources.forEach((src) => { if (src.manager === m.name) src.manager = null; });
          paint(); onChange();
        })));
      return tr;
    });
    box.append(table([["Name"], ["Managed by"], ["Channel commissions", 1], ["Management fee", 1], ["You keep", 1], [""]], rows));
  };
  const add = el("button", "btn ghost", "Add manager"); add.type = "button";
  add.addEventListener("click", () => {
    let k = list.length + 1; while (list.some((x) => x.name === "manager_" + k)) k++;
    list.push({ name: "manager_" + k, managed_by: "company", channel_commission_fraction: 0.0, mgmt_fee_fraction: 0.25 });
    paint(); onChange();
  });
  paint();
  wrap.append(box, add, el("p", "hint", "A new manager isn't in the run until you tick it under section 1's Rental manager sweep."));
}

export function sourceCard(src, idx, repaint, onChangeOuter) {
  const card = el("div", "source" + (src.include ? "" : " off"));
  const err = el("div", "f-err");
  const summary = el("p", "hint");
  const paintSummary = () => {
    const a = sourceAnnual(src);
    summary.textContent = "Year: occupancy " + pct(a.occupancy, 1) + (a.adr != null ? " · ADR " + usd.format(a.adr) : " · no bookings") +
      (src.kind === "history" && src.resolution === "monthly" && src.owner_nights_by_month ? " (nights available net of owner nights)" : "");
  };
  const onChange = () => { paintSummary(); onChangeOuter(); };
  const head = el("div", "source-head");
  const name = el("input"); name.type = "text"; name.value = src.label; name.className = "source-name"; name.setAttribute("aria-label", "Source label");
  name.addEventListener("input", () => { src.label = name.value; onChange(); });
  const inc = el("label", "toggle");
  const cb = el("input"); cb.type = "checkbox"; cb.checked = src.include;
  cb.addEventListener("change", () => { src.include = cb.checked; card.classList.toggle("off", !cb.checked); onChange(); });
  inc.append(cb, el("span", null, "Include in fit"));
  head.append(name, inc, removeButton("Remove source " + src.label, () => {
    if (deck.rental_operations.sources.length === 1) { err.textContent = "Keep at least one source."; return; }
    deck.rental_operations.sources.splice(idx, 1); repaint(); onChange();
  }));

  const row = el("div", "fields compact");
  const mk = (label, node, hint) => { const f = el("div", "field"); const l = el("span", "lbl", label); f.append(l, node); if (hint) f.append(el("p", "hint", hint)); return f; };
  const kind = el("select"); [["history", "history (actual year)"], ["estimate", "estimate"]].forEach(([v, t]) => { const o = el("option", null, t); o.value = v; kind.append(o); });
  kind.value = src.kind; kind.setAttribute("aria-label", "Kind");
  kind.addEventListener("change", () => { src.kind = kind.value; if (src.kind !== "history") src.owner_nights_by_month = null; repaint(); onChange(); });
  const year = numInput(src.year, { min: 1990, max: 2100, step: 1, label: "Year" }, (v) => { src.year = Math.round(v); onChange(); }, err);
  const res = el("select"); [["annual", "annual · one value each"], ["monthly", "monthly · all 12 months"]].forEach(([v, t]) => { const o = el("option", null, t); o.value = v; res.append(o); });
  res.value = src.resolution; res.setAttribute("aria-label", "Resolution");
  res.addEventListener("change", () => {
    if (res.value === "monthly") {
      src.months = Object.fromEntries(MONTH_KEYS.map((m) => [m, { occupancy: src.occupancy, adr: src.occupancy > 0 ? src.adr : null }]));
      delete src.occupancy; delete src.adr;
    } else {
      const a = sourceAnnual(src); src.occupancy = +a.occupancy.toFixed(3); src.adr = a.adr != null ? +a.adr.toFixed(2) : 200; delete src.months;
    }
    src.resolution = res.value; repaint(); onChange();
  });
  const mgr = el("select"); mgr.setAttribute("aria-label", "Manager this source reflects");
  [["", "— none"]].concat(deck.rental_operations.managers.map((m) => [m.name, m.name])).forEach(([v, t]) => { const o = el("option", null, t); o.value = v; mgr.append(o); });
  mgr.value = src.manager || ""; mgr.addEventListener("change", () => { src.manager = mgr.value || null; onChange(); });
  row.append(mk("Kind", kind, "history = this unit's actual results; estimate = a projection or market figure."), mk("Year the numbers are from", year, "ADR is restated to closing-date dollars with CPI."), mk("Resolution", res),
    mk("Manager (optional)", mgr, "Whose statement or projection this is. Only marks it on the manager comparison plot."));
  card.append(head, row);

  if (src.resolution === "annual") {
    const vals = el("div", "fields compact");
    const occ = el("div", "affix"); occ.append(numInput(src.occupancy, { min: 0, max: 100, step: 1, pct: true, label: "Annual occupancy" }, (v) => { src.occupancy = v; onChange(); }, err), el("span", null, "%"));
    const adr = el("div", "affix"); adr.append(el("span", null, "$"), numInput(src.adr, { min: 0.01, step: 5, label: "Annual ADR" }, (v) => { src.adr = v; onChange(); }, err), el("span", null, "/night"));
    vals.append(mk("Occupancy (whole year)", occ), mk("ADR (whole year)", adr, "Spread over the months with the monthly sources' seasonal pattern."));
    card.append(vals);
  } else {
    const rows = MONTH_KEYS.map((m, i) => {
      const v = src.months[m];
      const tr = el("tr");
      const adrIn = numInput(v.adr, { min: 0.01, step: 5, allowEmpty: true, label: MONTHS[i] + " ADR" }, (x) => { v.adr = x; onChange(); }, err);
      const syncAdr = () => { adrIn.disabled = v.occupancy === 0; if (v.occupancy === 0) { adrIn.value = ""; v.adr = null; } adrIn.placeholder = v.occupancy === 0 ? "no bookings" : "required"; };
      const occIn = numInput(v.occupancy, { min: 0, max: 100, step: 1, pct: true, label: MONTHS[i] + " occupancy %" }, (x) => { v.occupancy = x; syncAdr(); onChange(); }, err);
      syncAdr();
      tr.append(td(MONTHS[i]), td(occIn, "num cell-in"), td(adrIn, "num cell-in"));
      return tr;
    });
    card.append(table([["Month"], ["Occupancy %", 1], ["ADR $/night", 1]], rows));
  }

  if (src.kind === "history") {
    const ownerBox = el("div", "stack-sm");
    const has = el("label", "toggle");
    const hcb = el("input"); hcb.type = "checkbox"; hcb.checked = !!src.owner_nights_by_month;
    hcb.addEventListener("change", () => { src.owner_nights_by_month = hcb.checked ? Object.fromEntries(MONTH_KEYS.map((m) => [m, 0])) : null; repaint(); onChange(); });
    has.append(hcb, el("span", null, "Owner nights by month known (used only to calibrate utilities)"));
    ownerBox.append(has);
    if (src.owner_nights_by_month) ownerBox.append(monthGrid(src.owner_nights_by_month, { maxFn: (i) => DAYS[i], what: "Owner nights" }, onChange, err));
    card.append(ownerBox);
  }

  paintSummary();
  card.append(summary, err);
  return card;
}

export function renderSources(wrap, onChange) {
  const list = el("div", "sources");
  const paint = () => {
    list.textContent = "";
    deck.rental_operations.sources.forEach((src, idx) => list.append(sourceCard(src, idx, paint, onChange)));
  };
  const add = el("div", "inline-row");
  [["Add annual source", "annual"], ["Add monthly source", "monthly"]].forEach(([t, r]) => {
    const b = el("button", "btn ghost", t); b.type = "button";
    b.addEventListener("click", () => {
      const base = { label: "New source", include: true, kind: "estimate", year: deck.scenario.closing_year, resolution: r, owner_nights_by_month: null, manager: null };
      deck.rental_operations.sources.push(r === "annual" ? Object.assign(base, { occupancy: 0.3, adr: 200 })
        : Object.assign(base, { months: Object.fromEntries(MONTH_KEYS.map((m) => [m, { occupancy: 0.3, adr: 200 }])) }));
      paint(); onChange();
    });
    add.append(b);
  });
  paint();
  wrap.append(list, add);
}

export function previewRental(box) {
  const ro = deck.rental_operations;
  const inc = ro.sources.filter((s) => s.include);
  const fit = rentalMonthFit();
  if (!fit) { box.append(el("span", "pill bad", "No source is included. The run needs at least one.")); return; }
  const personal = firstPlanDays();
  let nightsTot = 0, availTot = 0, grossTot = 0;
  const rows = MONTH_KEYS.map((m, i) => {
    const { n, occ: mo, sd, adr } = fit[i];
    const avail = DAYS[i] - personal[m], nights = Math.min(mo * avail, avail), gross = adr != null ? nights * adr : 0;
    nightsTot += nights; availTot += avail; grossTot += gross;
    const tr = el("tr");
    tr.append(td(MONTHS[i]), td(String(n), "num dim"), td(pct(mo, 1), "num"), td(sd != null && mo > 0 ? (sd / mo).toFixed(2) : "pooled", "num dim"),
      td(adr != null ? usd.format(adr) : "—", "num"), td(String(avail), "num dim"), td(nights.toFixed(1), "num"), td(usd.format(gross), "num"));
    return tr;
  });
  const tot = el("tr");
  tot.append(td("Year"), td(""), td(pct(availTot ? nightsTot / availTot : 0, 1), "num"), td(""), td(nightsTot ? usd.format(grossTot / nightsTot) : "—", "num"), td(String(availTot), "num dim"), td(nightsTot.toFixed(0), "num"), td(usd.format(grossTot), "num"));
  rows.push(tot);
  const stats = el("div", "stat-row");
  [[inc.length + " / " + ro.sources.length, "sources included"], [Math.round(nightsTot) + " nights", "rented in year 1"],
   [usd.format(grossTot), "gross, year 1"]]
    .forEach(([v, l]) => { const d = el("div", "stat"); d.append(el("b", null, v), el("small", null, l)); stats.append(d); });
  // Net under each manager's fees (the same gross for all: the model has one occupancy/ADR fit).
  const swept = deck.scenario.rental_manager;
  const mgrRows = ro.managers.map((m) => {
    const tr = el("tr"), k = managerKeep(m);
    tr.append(td(m.name), td(m.managed_by, "dim"), td(pct(k, 1), "num"), td(usd.format(grossTot * k), "num"), td(swept.includes(m.name) ? "yes" : "no", swept.includes(m.name) ? "" : "dim"));
    return tr;
  });
  const sorted = ro.managers.slice().sort((a, b) => managerKeep(a) - managerKeep(b));
  const breakEven = sorted.slice(1).map((b, k) => b.name + " beats " + sorted[k].name + " if it brings in ≥ " + pct(managerKeep(sorted[k]) / managerKeep(b), 0) + " of " + sorted[k].name + "'s gross");
  const perSource = ro.sources.map((s) => {
    const a = sourceAnnual(s); const tr = el("tr");
    tr.append(td(s.label + (s.manager ? " [" + s.manager + "]" : "")), td(s.include ? "yes" : "no", s.include ? "" : "dim"), td(s.kind), td(String(s.year), "num"), td(s.resolution),
      td(pct(a.occupancy, 1), "num"), td(a.adr != null ? usd.format(a.adr) : "—", "num"));
    return tr;
  });
  box.append(stats,
    el("p", "hint", "Net rent you keep, year 1, by manager:"),
    table([["Manager"], ["Managed by"], ["You keep", 1], ["Net, year 1", 1], ["In the run"]], mgrRows),
    el("p", "hint", (breakEven.length ? "Break-even: " + breakEven.join("; ") + ". " : "") + "Each source on its own under each manager's fees: the run's manager_comparison plot."),
    el("p", "hint", "Each source's year:"),
    table([["Source"], ["Included"], ["Kind"], ["Year", 1], ["Resolution"], ["Occupancy", 1], ["ADR", 1]], perSource),
    el("p", "hint", "Fitted by calendar month (plain mean and spread across the included sources, zeros included; ADR from booked months only), applied to the nights you leave available:"),
    table([["Month"], ["Obs", 1], ["Occupancy", 1], ["cv", 1], ["ADR", 1], ["Available", 1], ["Nights", 1], ["Gross", 1]], rows),
    el("p", "hint", "Approximate: no CPI restatement, no growth, and no lognormal/cap adjustment of the mean. The run's fit (the rental_prior plots) and projection are the real numbers. Nights you leave available come from section 8's first plan (" + deck.personal_use.plans[0].name + "); each scenario uses its own plan."));
}
