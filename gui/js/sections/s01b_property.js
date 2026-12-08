// Section 1b, property: the property's fixed facts, entered once and used wherever they're needed (user, 2026-12-07):
// where it is (the tax layers), the listing sheet, the assessor's value and tax rates, the HOA dues and the heating.
// This file is the section's plug-in unit: its schema (`section01b()`, rendered by pages/inputs.js), its own
// editors and its derived preview. sections/index.js lists the sections in order.

import { el, table, td } from "../core/dom.js";
import { MONTHS, MONTH_KEYS, pct, usd } from "../core/format.js";
import { note } from "../core/invalid.js";
import { deck } from "../core/state.js";
import { assessorValueAtClosing, firstClosing } from "../inputs/approx.js";
import { numInput, removeButton } from "../inputs/fields.js";
import { jurisdictionSelect, propertyStateSelect, propertyTaxFor, taxLayers } from "../inputs/tax.js";

export const HEATING_TYPES = [[0, "included in the HOA"], [1, "electric resistance"], [2, "cold-climate heat pump"], [3, "heat pump with electric backup"], [4, "gas (not supported yet)"]];

export function section01b() {
  return {
    n: "1b", id: "property", title: "Property information",
    intro: "The facts about this property that don't change between comparisons, mostly from the listing sheet and the tax bill.",
    groups: [
      { title: "Where it is", fields: [
        { path: "property.address", label: "Street address", kind: "constant", type: "text", placeholder: "e.g. 123 Main St, Unit 4", wide: true,
          hint: "Street and unit. It names your runs and new sessions." },
        { path: "property.state", label: "State", kind: "constant", type: "custom", render: propertyStateSelect, aliases: ["taxes.jurisdiction", "scenario.property_state"] },
        { path: "property.county", label: "County", kind: "constant", type: "custom", render: jurisdictionSelect("county") },
        { path: "property.municipality", label: "Town", kind: "constant", type: "custom", render: jurisdictionSelect("municipality"), hint: "Pick the county first. None if it's outside any town." }
      ]},
      { title: "From the listing", fields: [
        { path: "property.property_type", label: "Type", kind: "constant", type: "select", options: [["condo", "condo"], ["townhouse", "townhouse"], ["house", "house"], ["other", "other"]], blank: "— not given —" },
        { path: "property.bedrooms", label: "Bedrooms", kind: "constant", type: "number", optional: true, max: 100, step: 1 },
        { path: "property.bathrooms", label: "Bathrooms", kind: "constant", type: "number", optional: true, max: 100, step: 0.5 },
        { path: "property.square_feet", label: "Size", kind: "constant", type: "number", optional: true, max: 1000000, step: 1, unit: "sq ft" },
        { path: "property.year_built", label: "Year built", kind: "constant", type: "number", optional: true, max: 2100, step: 1,
          hint: "These are kept with the inputs for your records; nothing is worked out from them yet." },
        { path: "property.percent_improved", label: "Building's share of the value", kind: "constant", type: "number", unit: "%", step: 1, max: 100, hint: "“% Improved” on the listing sheet; often 100 for a condo.",
          aliases: ["acquisition.percent_improved"], more: "Only the building wears out for tax purposes (depreciation), not the land. If the sheet gives land and improvement values instead, enter improvement ÷ (land + improvement) × 100." }
      ]},
      { title: "Property tax", intro: PROPERTY_TAX_BLURB, fields: [
        { path: "property.assessor_values", label: "The assessor's value", kind: "constant", type: "custom", render: renderAssessorValues, wide: true,
          aliases: ["property.assessed_value", "carrying_costs.property_tax.market_value.initial_price", "property.assessment_history_file"],
          hint: "The “actual value” on each notice of valuation, by the year it took effect. Not the sale price.",
          more: "Not the much smaller “assessed value” on the same notice: the program works that out. The latest year at or before closing is the value at closing. Add past years if you have them: they fit the forecast to this property." },
        { path: "property.mill_levy.local", label: "All local rates except schools", kind: "constant", type: "mills", step: 0.001, max: 1000, hint: "In mills, from the tax bill, e.g. 38.219.", aliases: ["carrying_costs.property_tax.mill_levy"],
          more: "Add up every levy except the school district's. Rates are set per tax area (fire, water and metro districts), so they can differ within one town; that's why they're entered here and not looked up. The Town of Keystone itself levies 0." },
        { path: "property.mill_levy.school", label: "School rate", kind: "constant", type: "mills", step: 0.001, max: 1000, hint: "The school district's levy, in mills." }
      ]},
      { title: "HOA dues today", fields: [
        { path: "property.hoa_annual_dues", label: "Dues per year", kind: "constant", type: "money", hint: "The monthly dues × 12. 0 if there's no HOA.", aliases: ["carrying_costs.hoa_dues_annual.initial_annual_dues"] },
        { path: "property.hoa_annual_association_dues", label: "Once-a-year charge", kind: "constant", type: "money", hint: "0 if there isn't one.", aliases: ["carrying_costs.hoa_dues_annual.initial_annual_association_dues"] },
        { path: "property.hoa_association_month", label: "Once-a-year charge billed in", kind: "constant", type: "select", options: MONTH_KEYS.map((k, i) => [k, MONTHS[i]]),
          when: () => (deck.property.hoa_annual_association_dues || 0) > 0, hint: "The month you pay it. The dues per year are spread evenly over the months." }
      ]},
      { title: "Heating", fields: [
        { path: "property.heating_type", label: "Heating type", kind: "constant", type: "select", numeric: true, options: HEATING_TYPES, aliases: ["carrying_costs.utilities.heating_type"],
          more: "Efficiency used (COP): electric resistance 1.0, cold-climate heat pump 2.0, heat pump with backup 1.5. The rest of the heating inputs are under Ongoing costs." }
      ]}
    ],
    preview: previewProperty
  };
}

const PROPERTY_TAX_BLURB = "Each year: the assessor's value → the state's rules make it a smaller taxable value → × your mill levies = the tax. "
  + "After closing, the value changes at each reassessment with the home-price forecast, fitted to this property's past values.";

// property.assessor_values: a row per reassessment (year it took effect, the assessor's actual value); "Add a year"
// adds the next cycle after the latest row.
const money = (input) => { const a = el("div", "affix"); a.append(el("span", null, "$"), input); return a; };

function renderAssessorValues(wrap, onChange, err) {
  const list = deck.property.assessor_values = deck.property.assessor_values || [];
  const box = el("div", "stack-sm"), marks = [], limit = el("div", "callout warn");
  // Which row is the value at closing (an edit anywhere, e.g. the closing date, can move it); inputs stay as typed.
  const paintMarks = () => {
    const now = assessorValueAtClosing(), y = firstClosing().year;
    marks.forEach(([r, cell]) => {
      cell.replaceChildren(r === now ? el("span", "pill ok", "at closing") : el("span", "dim", r.year > y ? "after closing: not used" : ""));
    });
    // The limit (README §9): the value must still be in effect at every closing date; the next one isn't forecast.
    const every = deck.carrying_costs.property_tax.market_value.reassessment_frequency_years || 1;
    const next = (now ? now.year : y) + every;
    limit.replaceChildren(el("b", null, "Closing in " + next + " or later?"),
      el("span", null, " Add the " + next + " value too, your best estimate. The program can't forecast the value at closing yet."));
  };
  const paint = () => {
    box.textContent = ""; marks.length = 0;
    const rows = list.map((r, idx) => {
      const tr = el("tr"), cell = td("");
      marks.push([r, cell]);
      tr.append(td(numInput(r.year, { min: 1950, max: 2100, step: 1, label: "Year it took effect" }, (v) => { r.year = Math.round(v); onChange(); }, err), "num cell-in"),
        td(money(numInput(r.value, { min: 1, money: true, label: "Assessor's value" }, (v) => { r.value = v; onChange(); }, err)), "num cell-in"),
        cell,
        td(removeButton("Remove " + r.year, () => {
          if (list.length === 1) { note(err, "Keep at least the value at closing."); return; }
          list.splice(idx, 1); paint(); onChange();
        })));
      return tr;
    });
    const t = table([["Year it took effect"], ["Value"], [""], [""]], rows);
    t.classList.add("assessor"); box.append(t);
    paintMarks();
  };
  const add = el("button", "btn ghost", "Add a year"); add.type = "button";
  add.addEventListener("click", () => {
    const every = deck.carrying_costs.property_tax.market_value.reassessment_frequency_years || 1;
    const last = list.reduce((m, r) => Math.max(m, r.year || 0), 0);
    list.push({ year: last ? last + every : firstClosing().year, value: 0 });
    paint(); onChange();
  });
  paint(); wrap._repaint = paintMarks;
  wrap.append(box, add, limit);
}

function previewProperty(box) {
  const p = deck.property, { state, county, muni } = taxLayers();
  if (!state) { box.append(el("span", "pill bad", "Choose the state.")); return; }
  const path = el("div", "ids key");
  path.append(el("span", "pill ok", ["Federal", state.name, county && county.name, muni && muni.name].filter(Boolean).join(" › ")));
  const stats = el("div", "stat-row");
  const now = assessorValueAtClosing(), tax = now && now.value > 0 ? propertyTaxFor(now.value) : null;
  [[tax != null ? usd.format(tax) : "—", "property tax a year at the value at closing"],
   [usd.format((p.hoa_annual_dues || 0) + (p.hoa_annual_association_dues || 0)), "HOA a year"]]
    .forEach(([v, l]) => { const d = el("div", "stat"); d.append(el("b", null, v), el("small", null, l)); stats.append(d); });
  box.append(path, stats);
  const pt = state.property_tax;
  if (pt && now && now.value > 0) {
    const lp = pt.local, sp = pt.school, cut = Math.min(lp.reduction.fraction * now.value, lp.reduction.cap);
    box.append(el("p", "hint", state.name + "'s rules: local rates on (" + usd.format(now.value) + " − " + usd.format(cut) + ") × " + pct(lp.rate)
      + ", school rate on " + usd.format(now.value) + " × " + pct(sp.rate) + "."));
  }
}
