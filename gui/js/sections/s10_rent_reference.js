// Section 10, rent reference: the rent branch's lease.
// This file is the section's plug-in unit: its schema (`section10()`, rendered by pages/inputs.js), its own
// editors and its derived preview. sections/index.js lists the sections in order.

import { el, table, td } from "../core/dom.js";
import { MONTHS, MONTH_KEYS, usd } from "../core/format.js";
import { deck } from "../core/state.js";
import { latentOptions } from "../inputs/approx.js";
import { personalMonthMap } from "../inputs/fields.js";

export function section10() {
  return {
    n: 10, id: "rent_reference", title: "Rent reference",
    intro: "What the RENT branch (you don't buy) pays for mountain lodging instead: the direct alternative to owning. Any arrangement works, because you enter each month yourself. Your own estimate, used exactly as entered; nothing here is fitted, and rent isn't tax-deductible.",
    groups: [
      { title: "Lease cost · all-in, charged in full every month, exactly as entered", fields: [
        { path: "rent_reference.lease_cost_by_month", label: "What you'd pay to rent, per month", kind: "constant", type: "custom", wide: true,
          render: personalMonthMap("lease_cost_by_month", { section: "rent_reference", max: 100000, step: 50, what: "Lease cost", total: (t) => usd.format(t) + " in year 1" }),
          hint: "Today's dollars for a comparable Keystone-area place. 12-month lease → its rent every month; month to month → each month's price; a winter seasonal lease only → its rent in those months, 0 the rest. All-in: add utilities, parking, fees, renter's insurance the lease doesn't cover. A refundable deposit isn't a cost. Not prorated by anything." },
        { path: "rent_reference.lease_growth_latent", label: "Growth driver", kind: "constant", type: "select", options: latentOptions(),
          hint: "Rent goes up once a year, like a lease renewal: year 1 (the 12 months from closing) is exactly the amounts above; at each closing anniversary every month steps up by the driver's growth so far, then holds for 12 months. Default adr: the same rental market as your own nightly rate." }
      ]}
    ],
    preview: previewRentReference
  };
}

// Section 10: the rent branch's lease next to the buy branch's alternate lodging, year 1 (both as entered).
export function previewRentReference(box) {
  const rr = deck.rent_reference, lease = rr.lease_cost_by_month, alt = deck.personal_use.alternate_lodging_cost_by_month;
  const start = deck.scenario.closing_month - 1;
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
  [[usd.format(leaseTot), "lease, year 1 (as entered)"], [usd.format(altTot), "buy branch's alternate lodging, year 1"],
   [MONTHS[start] + " " + (deck.scenario.closing_year + 1), "first rent increase (closing anniversary)"]]
    .forEach(([v, l]) => { const d = el("div", "stat"); d.append(el("b", null, v), el("small", null, l)); stats.append(d); });
  box.append(stats,
    table([["Month"], ["Lease (rent branch)", 1], ["Alt. lodging (buy branch)", 1], ["Lease − alt. lodging", 1]], rows),
    el("p", "hint", "Year 1 is exactly as entered. In the run every month steps up once a year, at each closing anniversary, by "
      + rr.lease_growth_latent + "'s growth so far (alternate lodging grows every month instead). The buy branch also has its condo's own nights "
      + "(section 8); this comparison is lodging only, not the full buy-vs-rent result."));
}
