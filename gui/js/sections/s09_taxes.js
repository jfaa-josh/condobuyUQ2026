// Section 9, taxes: jurisdiction layers and household facts.
// This file is the section's plug-in unit: its schema (`section09()`, rendered by pages/inputs.js), its own
// editors and its derived preview. sections/index.js lists the sections in order.

import { el, table, td } from "../core/dom.js";
import { marginalRate, pct, ratePct, tableFor, usd } from "../core/format.js";
import { deck } from "../core/state.js";
import { approxTaxClass, TAX_CLASSES } from "../inputs/approx.js";
import { RESIDENCE_STATES, TAX_FEDERAL, householdTaxable, jurisdictionSelect, jurisdictionState, taxLayers } from "../inputs/tax.js";

export function section09() {
  return {
    n: 9, id: "taxes", title: "Taxes",
    intro: "Facts about your household. The tax rules themselves are built in.",
    more: "Each year the run works out your whole federal and state tax return twice, with the condo and without it. The difference is the condo's effect, and the sale is done the same way. The rules come from sourced data files for each place you pick below (src/condobuyuq2026/jurisdictions/data/).",
    groups: [
      { title: "Where the condo is (federal rules always apply)", fields: [
        { path: "taxes.jurisdiction.state", label: "State", kind: "constant", type: "custom", render: jurisdictionState, hint: "Set under What to compare." },
        { path: "taxes.jurisdiction.county", label: "County", kind: "constant", type: "custom", render: jurisdictionSelect("county") },
        { path: "taxes.jurisdiction.municipality", label: "Town", kind: "constant", type: "custom", render: jurisdictionSelect("municipality"), hint: "Pick the county first." }
      ]},
      { title: "Your household, without this condo", fields: [
        { path: "taxes.household_agi", label: "Household income (AGI)", kind: "constant", type: "money", hint: "Adjusted gross income per year, today's dollars.", more: "From everything except this condo. The condo's income and sale gain are added on top to find their tax brackets." },
        { path: "taxes.other_itemized_deductions", label: "Other itemized deductions", kind: "constant", type: "money", hint: "Main-home mortgage interest, charity.", more: "Leave out state and local taxes. Decides whether you itemize or take the standard deduction each year." },
        { path: "taxes.other_salt_paid", label: "Other state and local taxes", kind: "constant", type: "money", hint: "Main-home property tax, state income tax.", more: "Shares the federal limit on these deductions (the SALT cap) with the personal part of the condo's property tax." },
        { path: "taxes.filing_status", label: "Filing status", kind: "constant", type: "plain", text: "Married filing jointly (the only one covered)" }
      ]},
      { title: "How the condo is rented", fields: [
        { path: "taxes.average_guest_stay_nights", label: "Average guest stay", kind: "constant", type: "number", unit: "nights", min: 0.5, max: 365, step: 0.5,
          hint: "Nights per booking. 7 and 30 are the tax cut-offs.", more: "7 or fewer: for taxes it isn't a “rental activity”, so a pure-rental loss is limited unless you take part in running it. 30 or fewer: counts as short stays, so the building depreciates over 39 years instead of 27.5." },
        { path: "taxes.owner_materially_participates", label: "Do you take part in running it?", kind: "constant", type: "select", bool: true, options: [[false, "no"], [true, "yes"]],
          hint: "With a full-service manager: no.", more: "The tax term is material participation: for example 500+ hours a year, or 100+ and more than anyone else, managers and cleaners included. Only matters for a pure rental with stays of 7 nights or fewer." }
      ]}
    ],
    preview: previewTaxes
  };
}

export function previewTaxes(box) {
  const t = deck.taxes, s = deck.scenario, fed = TAX_FEDERAL;
  const { state, county, muni } = taxLayers();
  if (!state) { box.append(el("span", "pill bad", "Choose the condo's state under What to compare.")); return; }
  const path = el("div", "ids key");
  path.append(el("span", "pill ok", ["Federal", state.name, county && county.name, muni && muni.name].filter(Boolean).join(" › ")));
  if (t.jurisdiction.state !== s.property_state) path.append(el("span", "pill bad", "not the state under What to compare: " + s.property_state));
  const layers = [state, county, muni].filter(Boolean);
  const guest = layers.reduce((a, l) => a + Object.values(l.guest_taxes).reduce((x, y) => x + y, 0), 0);

  const stay = t.average_guest_stay_nights;
  const deprYears = stay <= fed.depreciation.transient_max_nights ? fed.depreciation.nonresidential : fed.depreciation.residential;
  const lossesFor = (c) => c !== "rental" ? (c === "mixed_use" ? "limited to the rent" : "none")
    : stay <= fed.not_rental_activity_max_nights ? (t.owner_materially_participates ? "fully deductible" : "carried forward") : "up to $25k a year";
  const sweptPlans = deck.personal_use.plans.filter((p) => s.personal_use_plan.includes(p.name));
  const classes = [...new Set(sweptPlans.map((p) => approxTaxClass(p.personal_use_days_by_month).cls))];
  const cls = classes.map((c) => TAX_CLASSES[c] || c).join(" / ");
  const losses = classes.map(lossesFor).join(" / ");
  const stats = el("div", "stat-row");
  [[cls, "how it's taxed (approx.)"], [deprYears + " yr", "building depreciation"], [losses, "rental losses"], [pct(guest, 3), "lodging taxes (guests pay them)"]]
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
      td(stRate(2026) + " → " + stRate(2027), "num"), td(resident ? "all income" : "the condo's share", "dim"));
    return tr;
  });

  box.append(path, stats,
    el("p", "hint", "Tax rules in use (from the same data files the run uses):"),
    table([["Place"], ["As of"], ["Rules"], ["Data file"], ["Source"]], layerRows),
    el("p", "hint", "Your household without the condo: taxable income ≈ " + usd.format(ti) + "; 2026 limit on state and local tax deductions " + usd.format(salt) + ". Tax rates the condo's income starts from:"),
    table([["Home state"], ["Federal", 1], ["Cap. gains", 1], ["3.8% investment tax"], ["Deduction"], [state.name + " 2026 → 2027+", 1], [state.name + " taxes"]], homeRows),
    el("p", "hint", "Approximate: rates at your current income only. The run works out every year's whole return with and without the condo, including any jump in brackets in the sale year."));
}
