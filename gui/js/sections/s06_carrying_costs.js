// Section 6, carrying costs: HOA, special assessments, property tax, insurance, maintenance, utilities.
// This file is the section's plug-in unit: its schema (`section06()`, rendered by pages/inputs.js), its own
// editors and its derived preview. sections/index.js lists the sections in order.

import { el, row, table, td } from "../core/dom.js";
import { DAYS, MONTH_KEYS, mean, pct, usd } from "../core/format.js";
import { deck } from "../core/state.js";
import { latentOptions } from "../inputs/approx.js";
import { monthGrid, numInput, removeButton, sumPill } from "../inputs/fields.js";
import { propertyTaxFor } from "../inputs/tax.js";
import { repaints } from "../pages/inputs.js";

export function section06() {
  return {
    n: 6, id: "carrying_costs", title: "Carrying costs",
    intro: "The ongoing costs of owning the condo. Each one starts from today's value and grows with a latent's fitted process. Property tax follows Colorado's own reassessment cycle. Special assessments are modeled separately and left out of every total.",
    groups: [
      { title: "Property tax · market value (the assessor's value, not the sale price)", fields: [
        { path: "carrying_costs.property_tax.market_value.initial_price", label: "Assessor's value at closing", kind: "constant", type: "money", step: 100, hint: "The value in effect on the closing date. Known, never estimated." },
        { path: "carrying_costs.property_tax.market_value.first_reassessment_year", label: "First reassessment", kind: "constant", type: "number", unit: "yr", min: 1, max: 10, step: 1, hint: "1 = the January right after the closing year. Point to the next cycle, not the one already in effect." },
        { path: "carrying_costs.property_tax.market_value.reassessment_frequency_years", label: "Reassessment every", kind: "constant", type: "number", unit: "yr", min: 1, max: 10, step: 1, hint: "Colorado reassesses every 2 years." },
        { path: "carrying_costs.property_tax.market_value.latent", label: "Trend driver", kind: "constant", type: "select", options: latentOptions(), hint: "Projects later reassessments. Calibrated to this property with the validation file below." },
        { path: "carrying_costs.property_tax.market_value.validation_data_source", label: "Past reassessments file", kind: "constant", type: "text", wide: true, hint: "Optional: blank calibrates from the initial value alone. A CSV of this property's PAST reassessments (columns effective_year, window_start, window_end as YYYY-MM, assessed_value), one row per past cycle, never the current one. Attach it on the Sessions page or put it in workspace/inputs/files/." }
      ]},
      { title: "Property tax · this parcel's mill levies · assessment rates come from the state layer (section 9)", fields: [
        { path: "carrying_costs.property_tax.mill_levy.local", label: "Local mill levy", kind: "constant", type: "number", step: 0.000001, max: 1, hint: "Every levy except the school district's, from the parcel's tax bill, as a fraction of assessed value: 38.219 mills = 0.038219. Levies are set per tax area, so they can differ within one town. The Town of Keystone itself levies 0." },
        { path: "carrying_costs.property_tax.mill_levy.school", label: "School mill levy", kind: "constant", type: "number", step: 0.000001, max: 1, hint: "The school district's levy, same units." }
      ]},
      { title: "HOA dues · today's actual bills, grown together", fields: [
        { path: "carrying_costs.hoa_dues_annual.initial_annual_dues", label: "Annual dues", kind: "constant", type: "money", step: 50, hint: "The regular monthly-billed dues, annualized." },
        { path: "carrying_costs.hoa_dues_annual.initial_annual_association_dues", label: "Annual association charge", kind: "constant", type: "money", step: 25, hint: "Once-a-year charge, billed in January. 0 if the HOA has none." },
        { path: "carrying_costs.hoa_dues_annual.growth.latent", label: "Growth driver", kind: "constant", type: "select", options: latentOptions() }
      ]},
      { title: "Special assessments · how many × how big (excluded from totals)", fields: [
        { path: "carrying_costs.special_assessment.annual_rate", label: "Expected per year (λ)", kind: "constant", type: "number", step: 0.01, max: 2, unit: "/yr", hint: "0.05 ≈ one every 20 years. 0 turns them off. Source it from the HOA reserve study." },
        { path: "carrying_costs.special_assessment.k_max", label: "Most counted (k_max)", kind: "constant", type: "number", min: 1, max: 20, step: 1, hint: "More than this is counted as k_max. The run warns if that folded-in chance tops the threshold on the Settings page (section 13; default 1%)." },
        { path: "carrying_costs.special_assessment.timing", label: "Payment timing", kind: "constant", type: "select", options: [["uniform", "uniform · any month equally likely"], ["worst_case_year1", "worst_case_year1 · all at closing"]] },
        { path: "carrying_costs.special_assessment.growth.latent", label: "Size growth driver", kind: "constant", type: "select", options: latentOptions().concat(["none"]), hint: "none keeps sizes in today's dollars." },
        { path: "carrying_costs.special_assessment.size_scenarios", label: "Size scenarios (one assessment)", kind: "constant", type: "custom", render: renderSizeScenarios, wide: true, hint: "Today's dollars. Probabilities are given that an assessment happens, so they must add up to 100%." }
      ]},
      { title: "Insurance and maintenance · best guesses, uncertainty derived from the driver", fields: [
        { path: "carrying_costs.insurance_annual.initial_guess_premium", label: "Annual insurance premium", kind: "constant", type: "money", step: 50, hint: "Best guess at an STR-rated policy's premium." },
        { path: "carrying_costs.insurance_annual.growth.latent", label: "Insurance growth driver", kind: "constant", type: "select", options: latentOptions() },
        { path: "carrying_costs.maintenance_annual.initial_guess_mean", label: "Annual maintenance", kind: "constant", type: "money", step: 100, hint: "A plain dollar guess (~1% of price is a common rule of thumb)." },
        { path: "carrying_costs.maintenance_annual.growth.latent", label: "Maintenance growth driver", kind: "constant", type: "select", options: latentOptions() }
      ]},
      { title: "Utilities · the previous owner's bill, split into flat / occupancy-driven / heating", fields: [
        { path: "carrying_costs.utilities.bills", label: "Bills and estimates", kind: "constant", type: "custom", render: renderBills, wide: true, hint: "Whatever you know: a year of real bills per entry, or an estimate if you have no bills (or both). Each is restated from its own year to closing-date dollars with CPI, then the included ones are averaged; the model reproduces exactly that average under the calibration occupancy." },
        { path: "carrying_costs.utilities.calibration_occupied_days_by_month", label: "Occupancy the bill was measured under", kind: "constant", type: "custom", render: renderCalibration, wide: true },
        { path: "carrying_costs.utilities.components", label: "Components", kind: "constant", type: "custom", render: renderComponents, wide: true, hint: "Share of bill: each utility's part of the average bill (0 if the HOA pays it). Occupancy-driven: the part of its non-heating cost that scales with occupied days; the rest is flat." },
        { path: "carrying_costs.utilities.heating_type", label: "Heating type", kind: "constant", type: "select", numeric: true, options: [[0, "0 · HOA/common heat"], [1, "1 · electric resistance (COP 1.0)"], [2, "2 · cold-climate heat pump (COP 2.0)"], [3, "3 · heat pump + resistance backup (COP 1.5)"], [4, "4 · gas furnace/boiler (not yet supported)"]] },
        { path: "carrying_costs.utilities.heating_share", label: "Heating share of the fuel's bill", kind: "constant", type: "percent", step: 1, max: 99, hint: "Share of the heating fuel's bill that is space heating, stated as if electric resistance for types 1–3 (heat pumps scale it by their efficiency). 55% is an estimate for a resistance-heated condo at ~9,000 ft. Rough check: 1 − (a no-heating summer month's electric bill ÷ the year's average monthly electric bill)." },
        { path: "carrying_costs.utilities.occupied_setpoint_f", label: "Thermostat, occupied", kind: "constant", type: "number", unit: "°F", min: 32, max: 90, step: 1 },
        { path: "carrying_costs.utilities.vacant_setpoint_f", label: "Thermostat, vacant", kind: "constant", type: "number", unit: "°F", min: 32, max: 90, step: 1, hint: "Freeze protection. Must not exceed the occupied setting." },
        { path: "carrying_costs.utilities.daily_temperature_std_f", label: "Day-to-day temperature spread", kind: "constant", type: "number", unit: "°F", min: 0.5, max: 30, step: 0.5, hint: "Estimate. Only shapes the shoulder months; NOAA normals could replace it." },
        { path: "carrying_costs.utilities.additional_flat_monthly", label: "New monthly costs on top", kind: "constant", type: "custom", render: renderAddOns, wide: true, hint: "Costs the previous owner didn't pay (e.g. guest internet). Added above the calibrated bill." },
        { path: "carrying_costs.utilities.seasonal_data_source", label: "Monthly temperatures file", kind: "constant", type: "text", hint: "Required. A CSV with columns month, avg_temp_f and exactly 12 rows jan…dec: each month's average daily temperature at the property. Attach it on the Sessions page or put it in workspace/inputs/files/." },
        { path: "carrying_costs.utilities.growth.latent", label: "Growth driver", kind: "constant", type: "select", options: latentOptions() }
      ]}
    ],
    preview: previewCarrying
  };
}

export function renderSizeScenarios(wrap, onChange, err) {
  const sa = deck.carrying_costs.special_assessment;
  const box = el("div", "stack-sm");
  const pillBox = el("div");
  const paintSum = () => { pillBox.textContent = ""; pillBox.append(sumPill(sa.size_scenarios.reduce((a, s) => a + s.probability, 0), 1, "Probabilities")); };
  const paint = () => {
    box.textContent = "";
    const rows = sa.size_scenarios.map((s, idx) => {
      const tr = el("tr");
      const name = el("input"); name.type = "text"; name.value = s.label; name.setAttribute("aria-label", "Scenario label");
      name.addEventListener("input", () => {
        const dup = sa.size_scenarios.some((o, j) => j !== idx && o.label === name.value.trim());
        err.textContent = !name.value.trim() ? "Labels can't be empty." : dup ? "Labels must be unique." : "";
        if (!err.textContent) { s.label = name.value.trim(); onChange(); }
      });
      const amount = numInput(s.amount_today_usd, { min: 0, step: 500, label: "Amount" }, (v) => { s.amount_today_usd = v; onChange(); }, err);
      const prob = numInput(s.probability, { min: 0, max: 100, step: 5, pct: true, label: "Probability" }, (v) => { s.probability = v; paintSum(); onChange(); }, err);
      const rm = removeButton("Remove " + s.label, () => {
        if (sa.size_scenarios.length === 1) { err.textContent = "Keep at least one size scenario."; return; }
        sa.size_scenarios.splice(idx, 1); paint(); onChange();
      });
      tr.append(td(name, "cell-in"), td(amount, "num cell-in"), td(prob, "num cell-in"), td(rm));
      return tr;
    });
    box.append(table([["Label"], ["Amount, today's $", 1], ["Probability %", 1], [""]], rows));
    paintSum();
  };
  const add = el("button", "btn ghost", "Add size scenario"); add.type = "button";
  add.addEventListener("click", () => { sa.size_scenarios.push({ label: "scenario " + (sa.size_scenarios.length + 1), amount_today_usd: 10000, probability: 0 }); paint(); onChange(); });
  paint();
  wrap.append(box, pillBox, add);
}

export function renderCalibration(wrap, onChange, err) {
  const u = deck.carrying_costs.utilities;
  const s = el("select"); s.setAttribute("aria-label", "Calibration occupancy");
  [["history", "history · the previous owner's real nights (section 7 history sources with owner nights)"],
   ["plan", "plan · assume the previous owner used it like you will (your first personal-use plan)"],
   ["map", "12-month map · enter occupied days yourself"]].forEach(([v, t]) => { const o = el("option", null, t); o.value = v; s.append(o); });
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
      ? (hist.length ? "Uses: " + hist.map((x) => x.label).join("; ") + "." + (mismatch ? " Warning: history bills are from " + billYears.join(", ") + " but this occupancy is from " + histYears.join(", ") + "; the years should match." : "")
        : "No included history source has owner nights yet. The run will stop with an error until one does.")
      : c === "plan" ? "Your own predicted rented nights plus your personal use under the first personal-use plan." : "Occupied days (rented + owner) in each calendar month.";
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
      td(numInput(comps[name].occupancy_fraction, { min: 0, max: 100, step: 5, pct: true, label: name + " occupancy-driven %" }, (v) => { comps[name].occupancy_fraction = v; onChange(); }, err), "num cell-in"));
    return tr;
  });
  wrap.append(table([["Utility"], ["Share of bill %", 1], ["Occupancy-driven %", 1]], rows), pillBox);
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
      amt.append(el("span", null, "$"), numInput(a.amount_usd, { min: 0, step: 5, label: "Monthly amount" }, (v) => { a.amount_usd = v; onChange(); }, err), el("span", null, "/mo"));
      row.append(name, amt, removeButton("Remove " + a.label, () => { list.splice(idx, 1); paint(); onChange(); }));
      box.append(row);
    });
  };
  const add = el("button", "btn ghost", "Add monthly cost"); add.type = "button";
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
      [["history", "history"], ["estimate", "estimate"]].forEach(([v, t]) => { const o = el("option", null, t); o.value = v; kind.append(o); });
      kind.value = b.kind; kind.addEventListener("change", () => { b.kind = kind.value; onChange(); });
      const amt = el("div", "affix");
      amt.append(el("span", null, "$"), numInput(b.average_monthly_cost, { min: 0.01, step: 1, label: "Average monthly cost" }, (v) => { b.average_monthly_cost = v; onChange(); }, err), el("span", null, "/mo"));
      tr.append(td(name, "cell-in"), td(inc), td(kind, "cell-in"),
        td(numInput(b.year, { min: 1990, max: 2100, step: 1, label: "Year" }, (v) => { b.year = Math.round(v); onChange(); }, err), "num cell-in"),
        td(amt, "num cell-in"),
        td(removeButton("Remove " + b.label, () => {
          if (list.length === 1) { err.textContent = "Keep at least one entry (an estimate if you have no bills)."; return; }
          list.splice(idx, 1); paint(); onChange();
        })));
      return tr;
    });
    box.append(table([["Label"], ["Include"], ["Kind"], ["Year", 1], ["Average bill (that year's $)", 1], [""]], rows));
  };
  const add = el("button", "btn ghost", "Add bills or estimate"); add.type = "button";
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
  const items = [["Property tax", tax, "assessor's value × state rates (section 9) × mill levies"], ["HOA dues", hoa, "dues + association charge"],
    ["Insurance", c.insurance_annual.initial_guess_premium, "guess"], ["Maintenance", c.maintenance_annual.initial_guess_mean, "guess"],
    ["Utilities", util, "average of " + bills.length + " bill entr" + (bills.length === 1 ? "y" : "ies") + " × 12" + (addOns ? " + new costs" : "") + " (the run restates each by CPI first)"]];
  const total = items.reduce((a, [, v]) => a + v, 0);
  const rows = items.map(([l, v, n]) => { const tr = el("tr"); tr.append(td(l), td(usd.format(v), "num"), td(usd.format(v / 12), "num"), td(n, "dim")); return tr; });
  const tot = el("tr"); tot.append(td("Total (excl. special assessments)"), td(usd.format(total), "num"), td(usd.format(total / 12), "num"), td("", "dim")); rows.push(tot);
  const expectedSize = sa.size_scenarios.reduce((a, s) => a + s.amount_today_usd * s.probability, 0);
  const stats = el("div", "stat-row");
  [[usd.format(total), "year 1, before growth"], [usd.format(sa.annual_rate * expectedSize), "special assessments, expected/yr (excluded)"],
   [sa.annual_rate > 0 ? Math.round(1 / sa.annual_rate) + " yr" : "off", "average gap between assessments"]]
    .forEach(([v, l]) => { const d = el("div", "stat"); d.append(el("b", null, v), el("small", null, l)); stats.append(d); });
  box.append(stats, table([["Item"], ["Per year", 1], ["Per month", 1], ["Basis"]], rows));
  const checks = el("div", "ids");
  const wsum = Object.values(u.components).reduce((a, x) => a + x.weight, 0);
  const psum = sa.size_scenarios.reduce((a, s) => a + s.probability, 0);
  checks.append(el("span", "pill " + (bills.length ? "ok" : "bad"), bills.length ? bills.length + " utility bill entr" + (bills.length === 1 ? "y" : "ies") + " included" : "no utility bill entry included"),
    el("span", "pill " + (Math.abs(wsum - 1) < 1e-6 ? "ok" : "bad"), "utility shares " + pct(wsum, 1)),
    el("span", "pill " + (Math.abs(psum - 1) < 1e-6 ? "ok" : "bad"), "assessment probabilities " + pct(psum, 1)),
    el("span", "pill " + (u.vacant_setpoint_f <= u.occupied_setpoint_f ? "ok" : "bad"), "setpoints " + u.vacant_setpoint_f + "°F ≤ " + u.occupied_setpoint_f + "°F"),
    el("span", "pill " + (u.heating_type === 4 ? "bad" : "ok"), u.heating_type === 4 ? "gas heat not yet supported" : "heating type " + u.heating_type));
  box.append(checks, el("p", "hint", "Year-1 values in today's dollars, no growth. The run's utilities differ a little: it turns the bill into a daily cost for a vacant and an occupied day, then each scenario multiplies those by its own predicted days (rented nights + that scenario's personal-use plan)."));
}
