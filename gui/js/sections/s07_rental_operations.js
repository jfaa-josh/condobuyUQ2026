// Section 7, rental operations: managers (fee options) and rental data sources.
// This file is the section's plug-in unit: its schema (`section07()`, rendered by pages/inputs.js), its own
// editors and its derived preview. sections/index.js lists the sections in order.

import { el, row, table, td } from "../core/dom.js";
import { DAYS, MONTHS, MONTH_KEYS, pct, usd } from "../core/format.js";
import { accept, note, reject } from "../core/invalid.js";
import { deck } from "../core/state.js";
import { firstClosing, latentOptions, firstPlanDays, managerKeep, rentalMonthFit, sourceAnnual } from "../inputs/approx.js";
import { monthGrid, numInput, removeButton } from "../inputs/fields.js";

export function section07() {
  return {
    n: 7, id: "rental_operations", title: "Renting it out", when: () => deck.scenario.rental_property !== false,
    offText: "Rental property is off, so nothing here is used. To rent it out, turn it on under ",
    intro: "Who manages the rental, and every piece of rental data you have. Enter amounts before lodging tax.",
    more: "From your data the model works out how full the property is and what it rents for (the average nightly rate, or ADR) in each calendar month. It applies that to the nights you leave free under Using it yourself. Guests pay lodging tax on top and the manager passes it on, so it never reduces your income.",
    groups: [
      { title: "Managers to choose from", fields: [
        { path: "rental_operations.managers", label: "Managers", kind: "constant", type: "custom", render: renderManagers, wide: true,
          hint: "Managing it yourself is always there, with no manager's fee. A new manager isn't in the run until you add it under What to compare.",
          more: "Booking-site fees: Airbnb, VRBO or agent fees passed on to you, taken off the rent first (0 if the manager's fee covers them). Manager's fee: their share of what's left, covering cleaning and platform costs. Managed by sets the type of loan: a company means an investment loan, yourself a second-home loan. The plot “What you keep under each manager” on Results shows each data source under each manager." }
      ]},
      { title: "How rents move", fields: [
        { path: "rental_operations.adr_growth_latent", label: "Nightly rate grows with", kind: "constant", type: "select", options: latentOptions() },
        { path: "rental_operations.occupancy_adr_correlation", label: "Do busy years also have higher rates?", kind: "constant", type: "number", min: -1, max: 1, step: 0.05, hint: "0 = unrelated, 1 = always together.", more: "The correlation between a year's surprise in occupancy and its surprise in nightly rate. A big snow year can raise both." }
      ]},
      { title: "Your rental data", fields: [
        { path: "rental_operations.sources", label: "Data sources", kind: "constant", type: "custom", render: renderSources, wide: true, hint: "Occupancy = nights rented ÷ nights available to rent. Nightly rate = rent ÷ nights rented.",
          more: "Real results are this property's own; an estimate is a projection or a market figure. Rates from other years are restated to closing-date dollars with inflation. The manager only labels the source on a plot. Nights available leaves out the owner's own nights. A month with no bookings has no nightly rate. Enter each past year once, month by month if you can. If you have a range, enter one value from it." }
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
      if (m.name === SELF) return selfRow(m, err, onChange);
      const tr = el("tr");
      const keep = el("span", "mono");
      const paintKeep = () => { keep.textContent = pct(managerKeep(m), 1); };
      const name = el("input"); name.type = "text"; name.value = m.name; name.spellcheck = false; name.setAttribute("aria-label", "Manager name");
      name.addEventListener("input", () => {
        const v = name.value.trim();
        if (!MANAGER_NAME.test(v)) { reject(name, err, "Names can use only small letters, digits and _ (no spaces)."); return; }
        if (list.some((x) => x !== m && x.name === v)) { reject(name, err, "'" + v + "' is already a manager."); return; }
        accept(name, err);
        const old = m.name;
        m.name = v;
        deck.scenario.rental_manager = deck.scenario.rental_manager.map((n) => n === old ? v : n);
        ro.sources.forEach((src) => { if (src.manager === old) src.manager = v; });
        onChange();
      });
      const by = el("select"); by.setAttribute("aria-label", "Managed by");
      [["company", "a company"], ["self", "yourself"]].forEach(([v, t]) => { const o = el("option", null, t); o.value = v; by.append(o); });
      by.value = m.managed_by; by.addEventListener("change", () => { m.managed_by = by.value; onChange(); });
      const comm = el("div", "affix");
      comm.append(numInput(m.channel_commission_fraction, { min: 0, max: 99, step: 0.1, pct: true, label: m.name + " booking-site fees %" }, (v) => { m.channel_commission_fraction = v; paintKeep(); onChange(); }, err), el("span", null, "%"));
      const fee = el("div", "affix");
      fee.append(numInput(m.mgmt_fee_fraction, { min: 0, max: 99, step: 1, pct: true, label: m.name + " manager fee %" }, (v) => { m.mgmt_fee_fraction = v; paintKeep(); onChange(); }, err), el("span", null, "%"));
      paintKeep();
      tr.append(td(name, "cell-in"), td(by, "cell-in"), td(comm, "num cell-in"), td(fee, "num cell-in"), td(keep, "num"),
        td(removeButton("Remove manager " + m.name, () => {
          if (list.length === 1) { note(err, "Keep at least one manager."); return; }
          list.splice(idx, 1);
          const left = deck.scenario.rental_manager.filter((n) => n !== m.name);
          deck.scenario.rental_manager = left.length ? left : [list[0].name];
          ro.sources.forEach((src) => { if (src.manager === m.name) src.manager = null; });
          paint(); onChange();
        })));
      return tr;
    });
    box.append(table([["Name"], ["Managed by"], ["Booking-site fees", 1], ["Manager's fee", 1], ["You keep", 1], [""]], rows));
  };
  const add = el("button", "btn ghost", "Add a management company"); add.type = "button";
  add.addEventListener("click", () => {
    let k = list.length + 1; while (list.some((x) => x.name === "manager_" + k)) k++;
    list.push({ name: "manager_" + k, managed_by: "company", channel_commission_fraction: 0.0, mgmt_fee_fraction: 0.25 });
    paint(); onChange();
  });
  paint();
  wrap.append(box, add);
}

// The built-in "manage it yourself" row (sessions.SELF_MANAGER): its name, who manages it and its manager's fee (none)
// are fixed; only the booking-site fees are yours to set. It can't be removed.
export const SELF = "self";
function selfRow(m, err, onChange) {
  const tr = el("tr", "self-row"), keep = el("span", "mono");
  const paintKeep = () => { keep.textContent = pct(managerKeep(m), 1); };
  const comm = el("div", "affix");
  comm.append(numInput(m.channel_commission_fraction, { min: 0, max: 99, step: 0.1, pct: true, label: "Booking-site fees when you manage it %" }, (v) => { m.channel_commission_fraction = v; paintKeep(); onChange(); }, err), el("span", null, "%"));
  paintKeep();
  tr.append(td(el("b", null, "Manage it yourself")), td("yourself", "dim"), td(comm, "num cell-in"), td("none", "num dim"), td(keep, "num"), td(""));
  return tr;
}

export function sourceCard(src, idx, repaint, onChangeOuter) {
  const card = el("div", "source" + (src.include ? "" : " off"));
  const err = el("div", "f-err");
  const summary = el("p", "hint");
  const paintSummary = () => {
    const a = sourceAnnual(src);
    summary.textContent = "Whole year: occupancy " + pct(a.occupancy, 1) + (a.adr != null ? " · " + usd.format(a.adr) + " a night" : " · no bookings") +
      (src.kind === "history" && src.resolution === "monthly" && src.owner_nights_by_month ? " (not counting the owner's nights)" : "");
  };
  const onChange = () => { paintSummary(); onChangeOuter(); };
  const head = el("div", "source-head");
  const name = el("input"); name.type = "text"; name.value = src.label; name.className = "source-name"; name.setAttribute("aria-label", "Source label");
  name.addEventListener("input", () => { src.label = name.value; onChange(); });
  const inc = el("label", "toggle");
  const cb = el("input"); cb.type = "checkbox"; cb.checked = src.include;
  cb.addEventListener("change", () => { src.include = cb.checked; card.classList.toggle("off", !cb.checked); onChange(); });
  inc.append(cb, el("span", null, "Use it"));
  head.append(name, inc, removeButton("Remove source " + src.label, () => {
    if (deck.rental_operations.sources.length === 1) { note(err, "Keep at least one source."); return; }
    deck.rental_operations.sources.splice(idx, 1); repaint(); onChange();
  }));

  const row = el("div", "fields compact");
  const mk = (label, node, hint) => { const f = el("div", "field"); const l = el("span", "lbl", label); f.append(l, node); if (hint) f.append(el("p", "hint", hint)); return f; };
  const kind = el("select"); [["history", "real results"], ["estimate", "an estimate"]].forEach(([v, t]) => { const o = el("option", null, t); o.value = v; kind.append(o); });
  kind.value = src.kind; kind.setAttribute("aria-label", "Kind");
  kind.addEventListener("change", () => { src.kind = kind.value; if (src.kind !== "history") src.owner_nights_by_month = null; repaint(); onChange(); });
  const year = numInput(src.year, { min: 1990, max: 2100, step: 1, label: "Year" }, (v) => { src.year = Math.round(v); onChange(); }, err);
  const res = el("select"); [["annual", "whole year"], ["monthly", "by month"]].forEach(([v, t]) => { const o = el("option", null, t); o.value = v; res.append(o); });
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
  row.append(mk("What it is", kind), mk("Year", year), mk("Detail", res), mk("Manager (optional)", mgr));
  card.append(head, row);

  if (src.resolution === "annual") {
    const vals = el("div", "fields compact");
    const occ = el("div", "affix"); occ.append(numInput(src.occupancy, { min: 0, max: 100, step: 1, pct: true, label: "Occupancy" }, (v) => { src.occupancy = v; onChange(); }, err), el("span", null, "%"));
    const adr = el("div", "affix"); adr.append(el("span", null, "$"), numInput(src.adr, { min: 0.01, money: true, label: "Nightly rate" }, (v) => { src.adr = v; onChange(); }, err), el("span", null, "/night"));
    vals.append(mk("Occupancy, whole year", occ), mk("Nightly rate, whole year", adr, "Spread over the months like your monthly sources."));
    card.append(vals);
  } else {
    const occGrid = el("div", "month-grid"), adrGrid = el("div", "month-grid");
    MONTH_KEYS.forEach((m, i) => {
      const v = src.months[m];
      const adrIn = numInput(v.adr, { min: 0.01, money: true, allowEmpty: true, label: MONTHS[i] + " nightly rate" }, (x) => { v.adr = x; onChange(); }, err);
      const syncAdr = () => {
        adrIn.disabled = v.occupancy === 0;
        if (v.occupancy === 0) { adrIn.value = ""; v.adr = null; accept(adrIn, err); }
        adrIn.placeholder = v.occupancy === 0 ? "none" : "needed";
      };
      const occIn = numInput(v.occupancy, { min: 0, max: 100, step: 1, pct: true, label: MONTHS[i] + " occupancy" }, (x) => { v.occupancy = x; syncAdr(); onChange(); }, err);
      syncAdr();
      [[occGrid, occIn], [adrGrid, adrIn]].forEach(([g, input]) => { const c = el("label", "mcell"); c.append(el("span", null, MONTHS[i]), input); g.append(c); });
    });
    card.append(mk("Occupancy, %", occGrid), mk("Nightly rate, $ (blank in months with no bookings)", adrGrid));
  }

  if (src.kind === "history") {
    const ownerBox = el("div", "stack-sm");
    const has = el("label", "toggle");
    const hcb = el("input"); hcb.type = "checkbox"; hcb.checked = !!src.owner_nights_by_month;
    hcb.addEventListener("change", () => { src.owner_nights_by_month = hcb.checked ? Object.fromEntries(MONTH_KEYS.map((m) => [m, 0])) : null; repaint(); onChange(); });
    has.append(hcb, el("span", null, "I know the owner's nights each month (used only for the utility bills)"));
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
  [["Add a whole-year source", "annual"], ["Add a monthly source", "monthly"]].forEach(([t, r]) => {
    const b = el("button", "btn ghost", t); b.type = "button";
    b.addEventListener("click", () => {
      const base = { label: "New source", include: true, kind: "estimate", year: firstClosing().year, resolution: r, owner_nights_by_month: null, manager: null };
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
  if (!fit) { box.append(el("span", "pill bad", "No data source is ticked. A run needs at least one.")); return; }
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
  [[inc.length + " / " + ro.sources.length, "sources used"], [Math.round(nightsTot) + " nights", "rented in year 1"],
   [usd.format(grossTot), "rent before fees, year 1"]]
    .forEach(([v, l]) => { const d = el("div", "stat"); d.append(el("b", null, v), el("small", null, l)); stats.append(d); });
  // Net under each manager's fees (the same gross for all: the model has one occupancy/ADR fit).
  const swept = deck.scenario.rental_manager;
  const mgrRows = ro.managers.map((m) => {
    const tr = el("tr"), k = managerKeep(m);
    tr.append(td(m.name), td(m.managed_by === "self" ? "yourself" : "a company", "dim"), td(pct(k, 1), "num"), td(usd.format(grossTot * k), "num"), td(swept.includes(m.name) ? "yes" : "no", swept.includes(m.name) ? "" : "dim"));
    return tr;
  });
  const sorted = ro.managers.slice().sort((a, b) => managerKeep(a) - managerKeep(b));
  const breakEven = sorted.slice(1).map((b, k) => b.name + " beats " + sorted[k].name + " if it brings in at least " + pct(managerKeep(sorted[k]) / managerKeep(b), 0) + " of " + sorted[k].name + "'s rent");
  const perSource = ro.sources.map((s) => {
    const a = sourceAnnual(s); const tr = el("tr");
    tr.append(td(s.label + (s.manager ? " [" + s.manager + "]" : "")), td(s.include ? "yes" : "no", s.include ? "" : "dim"), td(s.kind === "history" ? "real" : "estimate"), td(String(s.year), "num"), td(s.resolution === "annual" ? "whole year" : "by month"),
      td(pct(a.occupancy, 1), "num"), td(a.adr != null ? usd.format(a.adr) : "—", "num"));
    return tr;
  });
  box.append(stats,
    el("p", "hint", "What you keep in year 1 under each manager:"),
    table([["Manager"], ["Managed by"], ["You keep", 1], ["Net, year 1", 1], ["In the run"]], mgrRows),
    el("p", "hint", breakEven.length ? "Break-even: " + breakEven.join("; ") + "." : ""),
    el("p", "hint", "Each data source, whole year:"),
    table([["Source"], ["Used"], ["What"], ["Year", 1], ["Detail"], ["Occupancy", 1], ["Nightly rate", 1]], perSource),
    el("p", "hint", "The fit, by calendar month (average of the sources used; rates from booked months only), applied to the nights you leave free:"),
    table([["Month"], ["Data points", 1], ["Occupancy", 1], ["Spread ÷ mean", 1], ["Nightly rate", 1], ["Free", 1], ["Rented", 1], ["Rent", 1]], rows),
    el("p", "hint", "Approximate: no inflation restatement, no growth, no adjustment for months that could fill up. The run's own fit (on Results, under Rental income) is the real one. Nights left free come from your first plan (" + deck.personal_use.plans[0].name + "); each scenario uses its own."));
}
