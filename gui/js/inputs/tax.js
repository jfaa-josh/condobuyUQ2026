// Tax law for the section 9-11 previews, built from the run's own data files (src/condobuyuq2026/jurisdictions/data/,
// served by GET /api/jurisdictions), so this page holds no copy of the tax law. setTaxData() adapts the raw files to
// what the previews read: TAX_FEDERAL, TAX_JURISDICTIONS (states → counties → municipalities), RESIDENCE_STATES.
// Rates are fractions, bracket tables [[floor, rate], ...].

import { el } from "../core/dom.js";
import { ratePct, tableFor, usdK } from "../core/format.js";
import { deck } from "../core/state.js";

export let TAX_FEDERAL = null;
export let TAX_JURISDICTIONS = {};
export let RESIDENCE_STATES = {};

export const THIS_YEAR = new Date().getFullYear();
export const guestTaxesOf = (raw) => Object.fromEntries(Object.entries(raw.guest_taxes || {}).map(([k, v]) => [k.replace(/_tax$/, "").replace(/_/g, " "), v]));
export const firstSource = (raw) => Object.values(raw.sources || {})[0] || null;

// The federal SALT cap for one tax year (federal.yaml's salt_cap: by-year tables, then after_last_year).
export function saltFor(sc, year) {
  const years = Object.keys(sc.cap_by_year).map(Number);
  if (year > Math.max(...years)) return { cap: sc.after_last_year, threshold: Infinity, rate: 0, floor: sc.floor };
  return { cap: tableFor(sc.cap_by_year, year), threshold: tableFor(sc.phasedown_threshold_by_year, year), rate: sc.phasedown_rate, floor: sc.floor };
}

// A layer's one-paragraph summary for the section 9 table: generated from its data, then its own notes.
export function describeLayer(raw) {
  const parts = [];
  if (raw.level === "state") {
    const it = raw.income_tax;
    if (!it) parts.push("No income tax.");
    else {
      const years = Object.keys(it.brackets_by_year).sort();
      parts.push("Income tax: " + years.map((y, i) => {
        const rates = it.brackets_by_year[y].map(([, r]) => r), lo = Math.min(...rates), hi = Math.max(...rates);
        return (i === years.length - 1 && years.length > 1 ? y + "+" : y) + " " + (lo === hi ? "flat " + ratePct(lo) : ratePct(lo) + "–" + ratePct(hi));
      }).join(", ") + (it.nonresident_method === "apportion_by_source_income" ? "; nonresidents pay on this state's share" : "") + ".");
    }
    const comps = raw.property_tax && raw.property_tax.components;
    if (comps) parts.push("Property tax: " + Object.entries(comps).map(([name, c]) => {
      const red = c.actual_value_reduction;
      return name + " " + ratePct(tableFor(c.assessment_rate_by_year, THIS_YEAR)) + " of value" + (red ? " after −min(" + ratePct(red.fraction) + ", " + usdK(red.cap) + ")" : "");
    }).join(", ") + ".");
  } else if ("local_income_tax" in raw) parts.push(raw.local_income_tax ? "Has a local income tax." : "No local income tax.");
  return parts.concat(raw.notes || []).join(" ");
}

export function adaptLayer(raw) {
  const comps = raw.property_tax && raw.property_tax.components;
  return {
    name: raw.name, as_of: String(raw.as_of), file: raw.file, source: firstSource(raw), adds: describeLayer(raw),
    guest_taxes: guestTaxesOf(raw),
    income_tax: raw.income_tax ? raw.income_tax.brackets_by_year : null,
    property_tax: comps ? Object.fromEntries(Object.entries(comps).map(([name, c]) => [name,
      { rate: tableFor(c.assessment_rate_by_year, THIS_YEAR), reduction: c.actual_value_reduction || null }])) : null
  };
}

export function setTaxData(tree) {
  const f = tree.federal;
  TAX_FEDERAL = {
    name: f.name, as_of: String(f.as_of), file: f.file, source: (f.sources || {}).vacation_home || firstSource(f),
    ordinary: f.ordinary_brackets, standard_deduction: f.standard_deduction, ltcg: f.long_term_capital_gain_brackets,
    niit: f.niit, salt_2026: saltFor(f.salt_cap, 2026),
    depreciation: { residential: f.depreciation.residential_rental_years, nonresidential: f.depreciation.nonresidential_years,
      transient_max_nights: f.depreciation.transient_max_average_stay_nights },
    not_rental_activity_max_nights: f.passive_activity.not_rental_activity_max_average_stay_nights,
    vacation_home: { max_excluded_rented_days: f.vacation_home.max_excluded_rented_days, personal_days_floor: f.vacation_home.personal_days_floor,
      personal_fraction_of_rented: f.vacation_home.personal_fraction_of_rented_days }
  };
  TAX_JURISDICTIONS = Object.fromEntries(Object.entries(tree.states).map(([code, st]) => [code, {
    ...adaptLayer(st),
    counties: Object.fromEntries(Object.entries(st.counties).map(([ck, c]) => [ck, {
      ...adaptLayer(c),
      municipalities: Object.fromEntries(Object.entries(c.municipalities).map(([mk, m]) => [mk, adaptLayer(m)]))
    }]))
  }]));
  RESIDENCE_STATES = Object.fromEntries(Object.entries(TAX_JURISDICTIONS).map(([code, st]) => [code, { name: st.name, income_tax: st.income_tax }]));
}

// The household's federal taxable income WITHOUT the condo or the portfolio (section 9's household facts).
export function householdTaxable() {
  const t = deck.taxes, fed = TAX_FEDERAL;
  const salt = Math.max(fed.salt_2026.floor, fed.salt_2026.cap - fed.salt_2026.rate * Math.max(0, t.household_agi - fed.salt_2026.threshold));
  const itemized = t.other_itemized_deductions + Math.min(salt, t.other_salt_paid);
  return { salt, itemized, ti: Math.max(0, t.household_agi - Math.max(fed.standard_deduction, itemized)) };
}

// The selected layers (state, county, municipality objects or null), mirroring jurisdictions.load_tax_jurisdiction.
export function taxLayers() {
  const j = deck.taxes.jurisdiction;
  const state = j.state ? TAX_JURISDICTIONS[j.state] : null;
  const county = state && j.county ? state.counties[j.county] : null;
  const muni = county && j.municipality ? county.municipalities[j.municipality] : null;
  return { state, county, muni };
}

// Property tax via the state layer's model (CO: local on value − min(10%, $70k), school on full value) × the deck's mill levies.
export function propertyTaxFor(value) {
  const st = taxLayers().state, ml = deck.carrying_costs.property_tax.mill_levy;
  if (!st || !st.property_tax) return 0;
  const lp = st.property_tax.local, sp = st.property_tax.school;
  const localBase = value - Math.min(lp.reduction.fraction * value, lp.reduction.cap);
  return localBase * lp.rate * ml.local + value * sp.rate * ml.school;
}

// Where the condo is: ONE picker for the two places the inputs name it (scenario.property_state and
// taxes.jurisdiction.state, which must match). If they don't match yet, nothing is selected, so any choice fixes it.
export function propertyStateSelect(wrap, onChange) {
  const sel = el("select"); sel.setAttribute("aria-label", "State the condo is in");
  const paint = () => {
    const s = deck.scenario, j = deck.taxes.jurisdiction;
    sel.textContent = "";
    sel.append(new Option("— choose a state —", ""));
    Object.entries(TAX_JURISDICTIONS).filter(([, v]) => v.property_tax).forEach(([k, v]) => sel.append(new Option(v.name, k)));
    sel.value = s.property_state && s.property_state === j.state ? s.property_state : "";
  };
  sel.addEventListener("change", () => {
    const j = deck.taxes.jurisdiction;
    if (j.state !== (sel.value || null)) { j.county = null; j.municipality = null; }
    deck.scenario.property_state = sel.value; j.state = sel.value || null;
    onChange();
  });
  paint(); wrap._repaint = paint;
  wrap.append(sel);
}

// The state, shown on the Taxes section (chosen in section 1).
export function jurisdictionState(wrap) {
  const p = el("p", "plain-value");
  const paint = () => { const { state } = taxLayers(); p.textContent = state ? state.name : "Not chosen yet"; };
  paint(); wrap._repaint = paint;
  wrap.append(p);
}

// One cascading combo box per layer: the state → county enables (only Summit) → municipality enables (only Keystone).
export function jurisdictionSelect(level) {
  return (wrap, onChange) => {
    const sel = el("select"); sel.setAttribute("aria-label", "Tax layer: " + level);
    const j = deck.taxes.jurisdiction;
    const paint = () => {
      const { state, county } = taxLayers();
      let opts, enabled;
      if (level === "county") {
        opts = [["", "— none —"]].concat(state ? Object.entries(state.counties).map(([k, v]) => [k, v.name]) : []);
        enabled = !!state;
      } else {
        opts = [["", "— none (outside any town) —"]].concat(county ? Object.entries(county.municipalities).map(([k, v]) => [k, v.name]) : []);
        enabled = !!county;
      }
      sel.textContent = "";
      opts.forEach(([v, t]) => { const o = el("option", null, t); o.value = v; sel.append(o); });
      sel.value = j[level] || "";
      sel.disabled = !enabled;
    };
    sel.addEventListener("change", () => {
      j[level] = sel.value || null;
      if (level === "county") j.municipality = null;
      onChange();
    });
    paint(); wrap._repaint = paint;
    wrap.append(sel);
  };
}
