// Section 6, carrying costs: HOA, special assessments, property tax, insurance, maintenance, utilities.
// This file is the section's plug-in unit: its schema (`section06()`, rendered by pages/inputs.js), its own
// editors and its derived preview. sections/index.js lists the sections in order.

import { el, row, table, td } from "../core/dom.js";
import { DAYS, MONTH_KEYS, mean, pct, usd } from "../core/format.js";
import { accept, note, reject } from "../core/invalid.js";
import { deck } from "../core/state.js";
import { latentOptions } from "../inputs/approx.js";
import { monthGrid, numInput, removeButton, sumPill } from "../inputs/fields.js";
import { propertyTaxFor } from "../inputs/tax.js";
import { repaints } from "../pages/inputs.js";

export function section06() {
  const driver = (path, label, extra) => ({ path, label: label || "Grows with", kind: "constant", type: "select", options: latentOptions().concat(extra || []) });
  return {
    n: 6, id: "carrying_costs", title: "Ongoing costs",
    intro: "What it costs to own the condo. Each cost starts at today's amount and grows with the forecast you pick.",
    more: "Property tax follows Colorado's reassessment cycle. Special assessments are worked out on their own and left out of every total; results show the chance of buying winning with and without them.",
    groups: [
      { title: "Property tax: the assessor's value", fields: [
        { path: "carrying_costs.property_tax.market_value.initial_price", label: "Assessor's value at closing", kind: "constant", type: "money", hint: "The county's value, not the sale price." },
        { path: "carrying_costs.property_tax.market_value.first_reassessment_year", label: "First reassessment", kind: "constant", type: "number", unit: "years", min: 1, max: 10, step: 1, hint: "1 = the January after the closing year.", more: "Point to the next cycle, not the one already in effect." },
        { path: "carrying_costs.property_tax.market_value.reassessment_frequency_years", label: "Then every", kind: "constant", type: "number", unit: "years", min: 1, max: 10, step: 1, hint: "Colorado: every 2 years." },
        driver("carrying_costs.property_tax.market_value.latent"),
        { path: "carrying_costs.property_tax.market_value.validation_data_source", label: "Past reassessments file", kind: "constant", type: "file", optional: true, wide: true, hint: "Optional: past values of this property make the forecast fit it better.",
          more: "A CSV file with columns effective_year, window_start, window_end (as YYYY-MM) and assessed_value, one row per past cycle, never the current one. Left blank, the forecast starts from the assessor's value alone." }
      ]},
      { title: "Property tax: this property's rates, from its tax bill", fields: [
        { path: "carrying_costs.property_tax.mill_levy.local", label: "All local rates except schools", kind: "constant", type: "mills", step: 0.001, max: 1000, hint: "In mills, as on the bill, e.g. 38.219.", more: "Add up every levy except the school district's. Rates are set per tax area, so they can differ within one town. The Town of Keystone itself levies 0." },
        { path: "carrying_costs.property_tax.mill_levy.school", label: "School rate", kind: "constant", type: "mills", step: 0.001, max: 1000, hint: "The school district's levy, in mills." }
      ]},
      { title: "HOA dues", fields: [
        { path: "carrying_costs.hoa_dues_annual.initial_annual_dues", label: "Dues per year", kind: "constant", type: "money", hint: "The monthly dues × 12." },
        { path: "carrying_costs.hoa_dues_annual.initial_annual_association_dues", label: "Once-a-year charge", kind: "constant", type: "money", hint: "Billed in January. 0 if there isn't one." },
        driver("carrying_costs.hoa_dues_annual.growth.latent")
      ]},
      { title: "Special assessments (left out of the totals)", fields: [
        { path: "carrying_costs.special_assessment.annual_rate", label: "How many per year", kind: "constant", type: "number", step: 0.01, max: 2, unit: "a year", hint: "0.05 is about one every 20 years; 0 turns them off.", more: "The HOA's reserve study is the best source." },
        { path: "carrying_costs.special_assessment.k_max", label: "Most to count", kind: "constant", type: "number", min: 1, max: 20, step: 1, hint: "More than this is counted as this many.", more: "A run warns you if the chance of going over is above the threshold on the Settings page (1% by default)." },
        { path: "carrying_costs.special_assessment.timing", label: "When they're paid", kind: "constant", type: "select", options: [["uniform", "any month, equally likely"], ["worst_case_year1", "all at closing (worst case)"]] },
        driver("carrying_costs.special_assessment.growth.latent", "Size grows with", [["none", "nothing (today's dollars)"]]),
        { path: "carrying_costs.special_assessment.size_scenarios", label: "How big one is", kind: "constant", type: "custom", render: renderSizeScenarios, wide: true, hint: "Today's dollars. The chances must add up to 100%." }
      ]},
      { title: "Insurance and maintenance: your best guesses", fields: [
        { path: "carrying_costs.insurance_annual.initial_guess_premium", label: "Insurance per year", kind: "constant", type: "money", hint: "A policy that covers short-term rental." },
        driver("carrying_costs.insurance_annual.growth.latent", "Insurance grows with"),
        { path: "carrying_costs.maintenance_annual.initial_guess_mean", label: "Maintenance per year", kind: "constant", type: "money", hint: "A common rule of thumb: 1% of the price." },
        driver("carrying_costs.maintenance_annual.growth.latent", "Maintenance grows with")
      ]},
      { title: "Utilities: the bills", fields: [
        { path: "carrying_costs.utilities.bills", label: "Bills and estimates", kind: "constant", type: "custom", render: renderBills, wide: true, hint: "A year of real bills per row, an estimate, or both. The ticked ones are averaged.", more: "Each is first restated from its own year to closing-date dollars with inflation. The model reproduces exactly that average for the occupancy below." },
        { path: "carrying_costs.utilities.calibration_occupied_days_by_month", label: "How much the condo was used when those bills were paid", kind: "constant", type: "custom", render: renderCalibration, wide: true },
        { path: "carrying_costs.utilities.components", label: "What the bill is made of", kind: "constant", type: "custom", render: renderComponents, wide: true, hint: "Share of bill: 0 if the HOA pays it. Depends on use: the part that rises with occupied days.", more: "Depends on use is the part of each utility's non-heating cost that scales with occupied days; the rest is the same every day." },
        { path: "carrying_costs.utilities.additional_flat_monthly", label: "New monthly costs", kind: "constant", type: "custom", render: renderAddOns, wide: true, hint: "Costs the previous owner didn't pay, such as guest internet." },
        driver("carrying_costs.utilities.growth.latent")
      ]},
      { title: "Utilities: heating", fields: [
        { path: "carrying_costs.utilities.heating_type", label: "Heating type", kind: "constant", type: "select", numeric: true, options: [[0, "included in the HOA"], [1, "electric resistance"], [2, "cold-climate heat pump"], [3, "heat pump with electric backup"], [4, "gas (not supported yet)"]],
          more: "Efficiency used (COP): electric resistance 1.0, cold-climate heat pump 2.0, heat pump with backup 1.5." },
        { path: "carrying_costs.utilities.heating_share", label: "Heating's share of that bill", kind: "constant", type: "percent", step: 1, max: 99, hint: "About 55% for electric heat at 9,000 ft.", more: "The share of the heating fuel's bill, stated as if the heat were electric resistance (heat pumps scale it by their efficiency). Rough check: 1 − (a summer month's electric bill with no heating ÷ the year's average monthly electric bill)." },
        { path: "carrying_costs.utilities.occupied_setpoint_f", label: "Thermostat, occupied", kind: "constant", type: "number", unit: "°F", min: 32, max: 90, step: 1 },
        { path: "carrying_costs.utilities.vacant_setpoint_f", label: "Thermostat, empty", kind: "constant", type: "number", unit: "°F", min: 32, max: 90, step: 1, hint: "Not above the occupied setting." },
        { path: "carrying_costs.utilities.daily_temperature_std_f", label: "Daily temperature swing", kind: "constant", type: "number", unit: "°F", min: 0.5, max: 30, step: 0.5, hint: "An estimate; only matters in spring and fall.", more: "The standard deviation of daily temperatures around the month's average." },
        { path: "carrying_costs.utilities.seasonal_data_source", label: "Monthly temperatures file", kind: "constant", type: "file", wide: true, hint: "Required: the average temperature of each month at the property.",
          more: "A CSV file with columns month and avg_temp_f, and exactly 12 rows, jan to dec." }
      ]}
    ],
    preview: previewCarrying
  };
}

export function renderSizeScenarios(wrap, onChange, err) {
  const sa = deck.carrying_costs.special_assessment;
  const box = el("div", "stack-sm");
  const pillBox = el("div");
  const paintSum = () => { pillBox.textContent = ""; pillBox.append(sumPill(sa.size_scenarios.reduce((a, s) => a + s.probability, 0), 1, "Chances")); };
  const paint = () => {
    box.textContent = "";
    const rows = sa.size_scenarios.map((s, idx) => {
      const tr = el("tr");
      const name = el("input"); name.type = "text"; name.value = s.label; name.setAttribute("aria-label", "Scenario label");
      name.addEventListener("input", () => {
        const dup = sa.size_scenarios.some((o, j) => j !== idx && o.label === name.value.trim());
        if (!name.value.trim() || dup) { reject(name, err, dup ? "Two sizes have the same name." : "A name can't be empty."); return; }
        accept(name, err); s.label = name.value.trim(); onChange();
      });
      const amount = numInput(s.amount_today_usd, { min: 0, money: true, label: "Amount" }, (v) => { s.amount_today_usd = v; onChange(); }, err);
      const prob = numInput(s.probability, { min: 0, max: 100, step: 5, pct: true, label: "Chance" }, (v) => { s.probability = v; paintSum(); onChange(); }, err);
      const rm = removeButton("Remove " + s.label, () => {
        if (sa.size_scenarios.length === 1) { note(err, "Keep at least one size."); return; }
        sa.size_scenarios.splice(idx, 1); paint(); onChange();
      });
      tr.append(td(name, "cell-in"), td(amount, "num cell-in"), td(prob, "num cell-in"), td(rm));
      return tr;
    });
    box.append(table([["Name"], ["Amount, today's $", 1], ["Chance %", 1], [""]], rows));
    paintSum();
  };
  const add = el("button", "btn ghost", "Add a size"); add.type = "button";
  add.addEventListener("click", () => { sa.size_scenarios.push({ label: "size " + (sa.size_scenarios.length + 1), amount_today_usd: 10000, probability: 0 }); paint(); onChange(); });
  paint();
  wrap.append(box, pillBox, add);
}

export function renderCalibration(wrap, onChange, err) {
  const u = deck.carrying_costs.utilities;
  const s = el("select"); s.setAttribute("aria-label", "Calibration occupancy");
  [["history", "the previous owner's real nights (from Renting it out)"],
   ["plan", "the same as you'll use it (your first personal-use plan)"],
   ["map", "I'll enter the occupied days"]].forEach(([v, t]) => { const o = el("option", null, t); o.value = v; s.append(o); });
  s.value = typeof u.calibration_occupied_days_by_month === "string" ? u.calibration_occupied_days_by_month : "map";
  const gridBox = el("div");
  const note = el("p", "hint");
  const paintGrid = () => {
    gridBox.textContent = "";
    const c = u.calibration_occupied_days_by_month;
    if (typeof c === "object") gridBox.append(monthGrid(c, { maxFn: (i) => DAYS[i], what: "Occupied days" }, onChange, err));
  };
  const paintNote = () => {
    const c = u.calibration_occupied_days_by_month;
    const hist = deck.rental_operations.sources.filter((x) => x.include && x.kind === "history" && x.owner_nights_by_month);
    const billYears = [...new Set(deck.carrying_costs.utilities.bills.filter((b) => b.include && b.kind === "history").map((b) => b.year))].sort();
    const histYears = [...new Set(hist.map((x) => x.year))].sort();
    const mismatch = billYears.length && billYears.join() !== histYears.join();
    note.textContent = c === "history"
      ? (hist.length ? "Uses: " + hist.map((x) => x.label).join("; ") + "." + (mismatch ? " Check the years: the bills are from " + billYears.join(", ") + ", the nights from " + histYears.join(", ") + "." : "")
        : "No rental history has the owner's nights yet (Renting it out). A run needs one.")
      : c === "plan" ? "Your predicted rented nights plus your own nights under your first plan." : "Occupied days (rented + owner) in each calendar month.";
  };
  s.addEventListener("change", () => {
    u.calibration_occupied_days_by_month = s.value === "map" ? Object.fromEntries(MONTH_KEYS.map((m) => [m, 10])) : s.value;
    paintGrid(); onChange();
  });
  paintGrid(); paintNote(); repaints.push(paintNote);
  wrap.append(s, note, gridBox);
}

export function renderComponents(wrap, onChange, err) {
  const comps = deck.carrying_costs.utilities.components;
  const pillBox = el("div");
  const paintSum = () => { pillBox.textContent = ""; pillBox.append(sumPill(Object.values(comps).reduce((a, c) => a + c.weight, 0), 1, "Shares of the bill")); };
  const rows = Object.keys(comps).map((name) => {
    const tr = el("tr");
    tr.append(td(name),
      td(numInput(comps[name].weight, { min: 0, max: 100, step: 1, pct: true, label: name + " share of bill %" }, (v) => { comps[name].weight = v; paintSum(); onChange(); }, err), "num cell-in"),
      td(numInput(comps[name].occupancy_fraction, { min: 0, max: 100, step: 5, pct: true, label: name + " depends on use %" }, (v) => { comps[name].occupancy_fraction = v; onChange(); }, err), "num cell-in"));
    return tr;
  });
  wrap.append(table([["Utility"], ["Share of bill %", 1], ["Depends on use %", 1]], rows), pillBox);
  paintSum();
}

export function renderAddOns(wrap, onChange, err) {
  const list = deck.carrying_costs.utilities.additional_flat_monthly;
  const box = el("div", "stack-sm");
  const paint = () => {
    box.textContent = "";
    if (!list.length) box.append(el("p", "hint", "None."));
    list.forEach((a, idx) => {
      const row = el("div", "inline-row");
      const name = el("input"); name.type = "text"; name.value = a.label; name.setAttribute("aria-label", "Cost label");
      name.addEventListener("input", () => { a.label = name.value; onChange(); });
      const amt = el("div", "affix");
      amt.append(el("span", null, "$"), numInput(a.amount_usd, { min: 0, money: true, label: "Monthly amount" }, (v) => { a.amount_usd = v; onChange(); }, err), el("span", null, "/mo"));
      row.append(name, amt, removeButton("Remove " + a.label, () => { list.splice(idx, 1); paint(); onChange(); }));
      box.append(row);
    });
  };
  const add = el("button", "btn ghost", "Add a monthly cost"); add.type = "button";
  add.addEventListener("click", () => { list.push({ label: "new_cost", amount_usd: 0 }); paint(); onChange(); });
  paint();
  wrap.append(box, add);
}

// Section 6: utilities bills and estimates (carrying_costs.utilities.bills).
export function renderBills(wrap, onChange, err) {
  const list = deck.carrying_costs.utilities.bills;
  const box = el("div", "stack-sm");
  const paint = () => {
    box.textContent = "";
    const rows = list.map((b, idx) => {
      const tr = el("tr");
      const name = el("input"); name.type = "text"; name.value = b.label; name.setAttribute("aria-label", "Bill entry label");
      name.addEventListener("input", () => { b.label = name.value; onChange(); });
      const inc = el("input"); inc.type = "checkbox"; inc.checked = b.include; inc.setAttribute("aria-label", "Include " + b.label);
      inc.addEventListener("change", () => { b.include = inc.checked; onChange(); });
      const kind = el("select"); kind.setAttribute("aria-label", "Kind");
      [["history", "real bills"], ["estimate", "estimate"]].forEach(([v, t]) => { const o = el("option", null, t); o.value = v; kind.append(o); });
      kind.value = b.kind; kind.addEventListener("change", () => { b.kind = kind.value; onChange(); });
      const amt = el("div", "affix");
      amt.append(el("span", null, "$"), numInput(b.average_monthly_cost, { min: 0.01, money: true, label: "Average monthly cost" }, (v) => { b.average_monthly_cost = v; onChange(); }, err), el("span", null, "/mo"));
      tr.append(td(name, "cell-in"), td(inc), td(kind, "cell-in"),
        td(numInput(b.year, { min: 1990, max: 2100, step: 1, label: "Year" }, (v) => { b.year = Math.round(v); onChange(); }, err), "num cell-in"),
        td(amt, "num cell-in"),
        td(removeButton("Remove " + b.label, () => {
          if (list.length === 1) { note(err, "Keep at least one row (an estimate if you have no bills)."); return; }
          list.splice(idx, 1); paint(); onChange();
        })));
      return tr;
    });
    box.append(table([["Name"], ["Use it"], ["Kind"], ["Year", 1], ["Average bill (that year's $)", 1], [""]], rows));
  };
  const add = el("button", "btn ghost", "Add bills or an estimate"); add.type = "button";
  add.addEventListener("click", () => {
    list.push({ label: "New entry", include: true, kind: "estimate", year: deck.scenario.closing_year, average_monthly_cost: 120 });
    paint(); onChange();
  });
  paint();
  wrap.append(box, add);
}

export function previewCarrying(box) {
  const c = deck.carrying_costs, pt = c.property_tax, u = c.utilities, sa = c.special_assessment;
  const tax = propertyTaxFor(pt.market_value.initial_price, deck.scenario.closing_year);
  const hoa = c.hoa_dues_annual.initial_annual_dues + c.hoa_dues_annual.initial_annual_association_dues;
  const addOns = u.additional_flat_monthly.reduce((a, x) => a + (x.amount_usd || 0), 0) * 12;
  const bills = u.bills.filter((b) => b.include);
  const billAvg = bills.length ? mean(bills.map((b) => b.average_monthly_cost)) : 0;
  const util = billAvg * 12 + addOns;
  const items = [["Property tax", tax, "assessor's value × state rates × this property's rates"], ["HOA dues", hoa, "dues + association charge"],
    ["Insurance", c.insurance_annual.initial_guess_premium, "guess"], ["Maintenance", c.maintenance_annual.initial_guess_mean, "guess"],
    ["Utilities", util, "average of " + bills.length + " bill entr" + (bills.length === 1 ? "y" : "ies") + " × 12" + (addOns ? " + new costs" : "") + " (the run restates each by CPI first)"]];
  const total = items.reduce((a, [, v]) => a + v, 0);
  const rows = items.map(([l, v, n]) => { const tr = el("tr"); tr.append(td(l), td(usd.format(v), "num"), td(usd.format(v / 12), "num"), td(n, "dim")); return tr; });
  const tot = el("tr"); tot.append(td("Total (without special assessments)"), td(usd.format(total), "num"), td(usd.format(total / 12), "num"), td("", "dim")); rows.push(tot);
  const expectedSize = sa.size_scenarios.reduce((a, s) => a + s.amount_today_usd * s.probability, 0);
  const stats = el("div", "stat-row");
  [[usd.format(total), "year 1, before growth"], [usd.format(sa.annual_rate * expectedSize), "special assessments a year, on average (left out)"],
   [sa.annual_rate > 0 ? Math.round(1 / sa.annual_rate) + " yr" : "off", "average gap between assessments"]]
    .forEach(([v, l]) => { const d = el("div", "stat"); d.append(el("b", null, v), el("small", null, l)); stats.append(d); });
  box.append(stats, table([["Item"], ["Per year", 1], ["Per month", 1], ["How"]], rows));
  const checks = el("div", "ids key");
  const wsum = Object.values(u.components).reduce((a, x) => a + x.weight, 0);
  const psum = sa.size_scenarios.reduce((a, s) => a + s.probability, 0);
  checks.append(el("span", "pill " + (bills.length ? "ok" : "bad"), bills.length ? bills.length + " utility bill" + (bills.length === 1 ? "" : "s") + " used" : "no utility bill ticked"),
    el("span", "pill " + (Math.abs(wsum - 1) < 1e-6 ? "ok" : "bad"), "utility shares " + pct(wsum, 1)),
    el("span", "pill " + (Math.abs(psum - 1) < 1e-6 ? "ok" : "bad"), "assessment chances " + pct(psum, 1)),
    el("span", "pill " + (u.vacant_setpoint_f <= u.occupied_setpoint_f ? "ok" : "bad"), "thermostat " + u.vacant_setpoint_f + "°F ≤ " + u.occupied_setpoint_f + "°F"),
    el("span", "pill " + (u.heating_type === 4 ? "bad" : "ok"), u.heating_type === 4 ? "gas heat not supported yet" : "heating type ok"));
  box.append(checks, el("p", "hint", "Year-1 values in today's dollars, no growth. The run's utilities differ a little: it turns the bill into a daily cost for a vacant and an occupied day, then each scenario multiplies those by its own predicted days (rented nights + that scenario's personal-use plan)."));
}
