// Section 10, rent reference: the rent branch's lease.
// This file is the section's plug-in unit: its schema (`section10()`, rendered by pages/inputs.js), its own
// editors and its derived preview. sections/index.js lists the sections in order.

import { el, table, td } from "../core/dom.js";
import { MONTHS, MONTH_KEYS, usd } from "../core/format.js";
import { deck } from "../core/state.js";
import { firstClosing, latentLabel, latentOptions } from "../inputs/approx.js";
import { personalMonthMap } from "../inputs/fields.js";

export function section10() {
  return {
    n: 10, id: "rent_reference", title: "Cost of renting instead", when: () => deck.scenario.comparison === "rent_and_invest",
    offText: "You're comparing with investing only, so there's no rent to enter. To compare with renting, change it under ",
    intro: "If you don't buy: what you'd pay to rent a comparable place. Any arrangement works, because you enter each month.",
    groups: [
      { title: "Rent", fields: [
        { path: "rent_reference.lease_cost_by_month", label: "What you'd pay, per month", kind: "constant", type: "custom", wide: true,
          render: personalMonthMap("lease_cost_by_month", { section: "rent_reference", max: 100000, step: 50, what: "Rent", total: (t) => usd.format(t) + " in year 1" }),
          hint: "Today's dollars, everything included, charged exactly as entered. 0 in months you wouldn't rent.",
          more: "A 12-month lease: its rent every month. Month to month: each month's price. A winter lease: its rent in those months, 0 in the rest. Add utilities, parking, fees and renter's insurance the lease doesn't cover. A refundable deposit isn't a cost. Rent isn't tax-deductible." },
        { path: "rent_reference.lease_growth_latent", label: "Grows with", kind: "constant", type: "select", options: latentOptions(),
          hint: "Goes up once a year, like a lease renewal.", more: "The first 12 months are exactly the amounts above. Each closing anniversary, every month steps up by the growth so far and holds for 12 months. Normally the same as your own nightly rate." }
      ]}
    ],
    preview: previewRentReference
  };
}

// Section 10: the rent branch's lease next to the buy branch's alternate lodging, year 1 (both as entered).
export function previewRentReference(box) {
  const rr = deck.rent_reference, lease = rr.lease_cost_by_month, alt = deck.personal_use.alternate_lodging_cost_by_month;
  const { year, month } = firstClosing(), start = month - 1;
  let leaseTot = 0, altTot = 0;
  const rows = MONTH_KEYS.map((m, i) => {
    leaseTot += lease[m]; altTot += alt[m];
    const tr = el("tr");
    tr.append(td(MONTHS[i]), td(usd.format(lease[m]), "num"), td(usd.format(alt[m]), "num dim"), td(usd.format(lease[m] - alt[m]), "num"));
    return tr;
  });
  const tot = el("tr");
  tot.append(td("Year 1"), td(usd.format(leaseTot), "num"), td(usd.format(altTot), "num dim"), td(usd.format(leaseTot - altTot), "num"));
  rows.push(tot);
  const stats = el("div", "stat-row");
  [[usd.format(leaseTot), "rent, year 1"], [usd.format(altTot), "other lodging if you buy, year 1"],
   [MONTHS[start] + " " + (year + 1), "first rent increase" + (deck.scenario.closing_date.length > 1 ? " (first closing date)" : "")]]
    .forEach(([v, l]) => { const d = el("div", "stat"); d.append(el("b", null, v), el("small", null, l)); stats.append(d); });
  box.append(stats,
    table([["Month"], ["Rent instead", 1], ["Other lodging if you buy", 1], ["Difference", 1]], rows),
    el("p", "hint", "Rent steps up once a year with " + latentLabel(rr.lease_growth_latent).toLowerCase() + "; other lodging grows every month. Lodging only: if you buy you also have your own nights in the property, so this isn't the whole comparison."));
}
