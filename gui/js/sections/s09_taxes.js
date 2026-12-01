// Section 9, taxes: jurisdiction layers and household facts.
// This file is the section's plug-in unit: its schema (`section09()`, rendered by pages/inputs.js), its own
// editors and its derived preview. sections/index.js lists the sections in order.

import { el, table, td } from "../core/dom.js";
import { marginalRate, pct, ratePct, tableFor, usd } from "../core/format.js";
import { deck } from "../core/state.js";
import { approxTaxClass } from "../inputs/approx.js";
import { RESIDENCE_STATES, TAX_FEDERAL, householdTaxable, jurisdictionSelect, taxLayers } from "../inputs/tax.js";

export function section09() {
  return {
    n: 9, id: "taxes", title: "Taxes",
    intro: "How the condo changes your household's income taxes. Each year the run works out your whole federal and state return twice, without the condo and with it; the difference is the condo's effect, at the sale too. Tax LAW isn't entered here: it comes from sourced data layers (src/condobuyuq2026/jurisdictions/data/) that you switch on below. Only facts about your household and how the unit is rented go here.",
    groups: [
      { title: "Where the property is · tax layers, outermost first (federal is always on)", fields: [
        { path: "taxes.jurisdiction.state", label: "State", kind: "constant", type: "custom", render: jurisdictionSelect("state"),
          hint: "Must match the property state (section 1)." },
        { path: "taxes.jurisdiction.county", label: "County", kind: "constant", type: "custom", render: jurisdictionSelect("county"),
          hint: "Active once a state is chosen. None = no county layer." },
        { path: "taxes.jurisdiction.municipality", label: "Municipality", kind: "constant", type: "custom", render: jurisdictionSelect("municipality"),
          hint: "Active once a county is chosen. None = unincorporated." }
      ]},
      { title: "Your household · everything except this condo", fields: [
        { path: "taxes.household_agi", label: "Household AGI", kind: "constant", type: "money", step: 1000, hint: "Adjusted gross income from everything except this condo, per year, in today's dollars. The condo's income and sale gain are added on top to find their brackets." },
        { path: "taxes.other_itemized_deductions", label: "Other itemized deductions", kind: "constant", type: "money", step: 500, hint: "Without the condo, excluding state/local taxes: main-home mortgage interest, charity. Decides itemizing vs. the standard deduction each year." },
        { path: "taxes.other_salt_paid", label: "Other state & local taxes paid", kind: "constant", type: "money", step: 500, hint: "Main-home property tax, state income tax on your other income. Shares the SALT cap with the condo's personal-share property tax." },
        { path: "taxes.filing_status", label: "Filing status", kind: "constant", type: "fixed", hint: "Married filing jointly: the only status the federal tables cover." }
      ]},
      { title: "How the unit is rented", fields: [
        { path: "taxes.average_guest_stay_nights", label: "Average guest stay", kind: "constant", type: "number", unit: "nights", min: 0.5, max: 365, step: 0.5,
          hint: "Your expected nights per booking. 7 or fewer: not a \u201crental activity\u201d, so a pure-rental loss is passive unless you materially participate. 30 or fewer: transient use, so the building depreciates over 39 years, not 27.5." },
        { path: "taxes.owner_materially_participates", label: "You materially participate", kind: "constant", type: "select", bool: true, options: [[false, "no"], [true, "yes"]],
          hint: "E.g. 500+ hours a year, or 100+ and more than anyone else (managers and cleaners included). With a full-service manager: no. Only matters in the rental class with stays of 7 nights or fewer." }
      ]}
    ],
    preview: previewTaxes
  };
}

export function previewTaxes(box) {
  const t = deck.taxes, s = deck.scenario, fed = TAX_FEDERAL;
  const { state, county, muni } = taxLayers();
  if (!state) { box.append(el("span", "pill bad", "No state chosen: the run needs taxes.jurisdiction.state.")); return; }
  const path = el("div", "ids");
  path.append(el("span", "pill ok", ["Federal", state.name, county && county.name, muni && muni.name].filter(Boolean).join(" › ")));
  if (t.jurisdiction.state !== s.property_state) path.append(el("span", "pill bad", "state ≠ property state " + s.property_state + " (section 1)"));
  const layers = [state, county, muni].filter(Boolean);
  const guest = layers.reduce((a, l) => a + Object.values(l.guest_taxes).reduce((x, y) => x + y, 0), 0);

  const stay = t.average_guest_stay_nights;
  const deprYears = stay <= fed.depreciation.transient_max_nights ? fed.depreciation.nonresidential : fed.depreciation.residential;
  const lossesFor = (c) => c !== "rental" ? (c === "mixed_use" ? "capped at rent" : "n/a")
    : stay <= fed.not_rental_activity_max_nights ? (t.owner_materially_participates ? "nonpassive" : "passive") : "passive, $25k allowance";
  const sweptPlans = deck.personal_use.plans.filter((p) => s.personal_use_plan.includes(p.name));
  const classes = [...new Set(sweptPlans.map((p) => approxTaxClass(p.personal_use_days_by_month).cls))];
  const cls = classes.join(" / ");
  const losses = classes.map(lossesFor).join(" / ");
  const stats = el("div", "stat-row");
  [[cls, "tax use class (approx.)"], [deprYears + " yr", "building depreciation"], [losses, "rental losses"], [pct(guest, 3), "STR guest taxes (guest-paid)"]]
    .forEach(([v, l]) => { const d = el("div", "stat"); d.append(el("b", null, v), el("small", null, l)); stats.append(d); });

  const link = (url, text) => { const a = el("a", null, text); a.href = url; a.target = "_blank"; a.rel = "noopener"; return a; };
  const guestText = (l) => Object.keys(l.guest_taxes).length ? " Guest taxes: " + Object.entries(l.guest_taxes).map(([k, v]) => k + " " + pct(v, 3)).join(", ") + "." : "";
  const layerRows = [["Federal", fed.as_of, "Brackets, capital gains 0/15/20%, 3.8% NIIT, SALT cap, depreciation, passive and vacation-home rules.", fed.source, "federal.yaml"]]
    .concat(layers.map((l) => [l.name, l.as_of, l.adds + guestText(l), l.source, l.file]))
    .map(([n, asOf, adds, src, file]) => {
      const tr = el("tr"); const c = el("td"); c.style.whiteSpace = "normal"; c.style.minWidth = "260px"; c.textContent = adds;
      tr.append(td(n), td(asOf, "dim"), c, td(file, "dim"), td(link(src, "source")));
      return tr;
    });

  // The household's own position (without the condo): what the condo's income and gains land on.
  const { salt, itemized, ti } = householdTaxable();
  const stRate = (year) => state.income_tax ? ratePct(marginalRate(ti, tableFor(state.income_tax, year))) : "none";
  const homeRows = s.residency_state.map((r) => {
    const res = RESIDENCE_STATES[r];
    const resident = r === t.jurisdiction.state;
    const tr = el("tr");
    tr.append(td(res ? res.name : r), td(ratePct(marginalRate(ti, fed.ordinary)), "num"), td(ratePct(marginalRate(ti, fed.ltcg)), "num"),
      td(t.household_agi > fed.niit.magi_threshold ? "yes" : "no"), td(itemized > fed.standard_deduction ? "itemizes" : "standard", "dim"),
      td(stRate(2026) + " → " + stRate(2027), "num"), td(resident ? "all income" : "its share of AGI", "dim"));
    return tr;
  });

  box.append(path, stats,
    el("p", "hint", "Layers in use (read from the same data files the run uses):"),
    table([["Layer"], ["As of"], ["Adds"], ["Data file (src/condobuyuq2026/jurisdictions/data/)"], ["Source"]], layerRows),
    el("p", "hint", "Your household without the condo: taxable income ≈ " + usd.format(ti) + "; 2026 SALT cap at your income " + usd.format(salt) + ". Marginal rates the condo's income starts from:"),
    table([["Residence"], ["Federal", 1], ["Cap. gains", 1], ["3.8% NIIT"], ["Deduction"], [state.name + " 2026 → 2027+", 1], [state.name + " taxes"]], homeRows),
    el("p", "hint", "Approximate: marginal rates at your current income only. The run computes each year's whole return with and without the condo (bracket jumps in a sale year included) and saves the tax_effects_by_year plot data."));
}
