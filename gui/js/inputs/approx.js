// Client-side APPROXIMATIONS of src/ math, shared by several sections' derived previews (labeled approximate on the
// page; the real math is in src/condobuyuq2026). Keep in step when the src rule changes.

import { DAYS, MONTH_KEYS, mean } from "../core/format.js";
import { deck } from "../core/state.js";
import { TAX_FEDERAL } from "./tax.js";

// The growth/trend drivers a `latent` field can name: the three founding processes, then the deck's derived latents
// (the backend checks the same list: input_deck.known_latents).
export const LATENT_LABELS = { general: "General inflation", home_price: "Home prices", market: "Stock market",
  construction_cost: "Construction costs", insurance: "Insurance costs", maintenance: "Maintenance costs",
  adr: "Nightly rental rates", utilities: "Utility costs" };
export const latentLabel = (name) => LATENT_LABELS[name] || name;
export function latentOptions() {
  return ["general", "home_price", "market", ...Object.keys(deck.derived_latents || {})].map((n) => [n, latentLabel(n)]);
}

// Loan classes, in words.
export const LOAN_CLASSES = { primary_residence: "main home", second_home: "second home", investment: "investment" };
// Tax use classes (classification.get_tax_use_class), in words.
export const TAX_CLASSES = { rental: "rental", mixed_use: "part personal", personal_use: "personal" };

// The first closing date compared ("YYYY-MM"), as {year, month}: what figures that don't belong to one comparison use.
export function firstClosing() {
  const d = String((deck.scenario.closing_date || [])[0] || "");
  return { year: +d.slice(0, 4) || new Date().getFullYear(), month: +d.slice(5, 7) || 1 };
}

// The assessor's value in effect at the first closing date: the latest row at or before its year ({year, value}, or null).
export function assessorValueAtClosing() {
  const y = firstClosing().year;
  return (deck.property.assessor_values || []).filter((r) => r.year <= y).sort((a, b) => a.year - b.year).pop() || null;
}

// The loan includes the points (financing.points, a fraction of the loan, financed with it): acquisition.loan_for_price.
export function acqFor(price) {
  const a = deck.acquisition;
  const c = a.purchase_closing_costs;
  const closing = c.fixed_fees + (c.percent_of_price + (c.agent_fee_percent_of_price || 0)) * price;
  const outlay = a.personal_cash_at_closing + (deck.scenario.gift_or_loan ? a.gift_or_loan : 0);
  const points = deck.financing.points || 0, loan = (price + closing - outlay) / (1 - points);
  return { closing, outlay, loan, points: points * loan };
}

export function payment(loan, rate, years) {
  const r = rate / 12, n = years * 12;
  if (n <= 0) return NaN;
  return r === 0 ? loan / n : loan * r / (1 - Math.pow(1 + r, -n));
}

// The balance after `months` payments; the first `io` months pay interest only (financing.amortize_loan).
export function loanBalance(loan, rate, years, months, io = 0) {
  if (months <= io) return loan;
  const rest = years - io / 12, m = months - io, r = rate / 12, pm = payment(loan, rate, rest);
  if (r === 0) return Math.max(0, loan - pm * m);
  return Math.max(0, loan * Math.pow(1 + r, m) - pm * (Math.pow(1 + r, m) - 1) / r);
}

// Loan products (financing.loan_product); "arm" is shown, greyed, as coming later.
export const LOAN_PRODUCTS = { fixed: "Fixed rate", interest_only: "Interest-only", dscr: "DSCR (qualified on the rent)", arm: "Adjustable rate (ARM)" };
// Your main home for this tax home state (scenario.main_home applies only where it's the property's state).
export const isMainHome = (res) => deck.scenario.main_home === true && res === deck.property.state;
// The product a comparison gets: a DSCR loan can't finance your main home or a property that isn't rented out.
export function loanProductFor(res) {
  const p = deck.financing.loan_product || "fixed";
  return p === "dscr" && (isMainHome(res) || deck.scenario.rental_property === false) ? "fixed" : p;
}
// The rate (financing.get_mortgage_rate) and the interest-only months for a loan type and product.
export function loanRate(cls, product) {
  const f = deck.financing;
  const base = product === "dscr" ? f.dscr.rate : f.mortgage_rate[cls] + (product === "interest_only" ? f.interest_only.rate_premium : 0);
  return base + (f.non_warrantable_premium || 0);
}
export function ioMonths(product) {
  const f = deck.financing;
  return product === "interest_only" ? f.interest_only.years * 12 : product === "dscr" ? (f.dscr.interest_only_years || 0) * 12 : 0;
}
// Every loan the comparisons can have: [{res, cls, product}] (classification.py's rules).
export function loanCombos() {
  return deck.scenario.residency_state.flatMap((res) => loanClassesFor(res).map((cls) => ({ res, cls, product: loanProductFor(res) })));
}
// Typical lender minimum down payments (financing.MIN_DOWN_PAYMENT).
export const MIN_DOWN = { fixed: { primary_residence: 0.03, second_home: 0.10, investment: 0.15 }, interest_only: 0.20, dscr: 0.20 };
export const minDown = (product, cls) => product === "fixed" ? MIN_DOWN.fixed[cls] : MIN_DOWN[product];

export const managerKeep = (m) => (1 - m.channel_commission_fraction) * (1 - m.mgmt_fee_fraction);

// Section 8: named personal-use plans (personal_use.plans). Renaming one renames it in section 1's sweep; removing
// one removes it from the sweep.
export const planNights = (p) => MONTH_KEYS.reduce((a, m) => a + (p.personal_use_days_by_month[m] || 0), 0);

export const firstPlanDays = () => deck.personal_use.plans[0].personal_use_days_by_month;

// Loan classes a tax home state can reach with the swept managers (same rule as classification.get_loan_occupancy_class).
export function loanClassesFor(res) {
  const s = deck.scenario;
  if (isMainHome(res)) return ["primary_residence"];
  if (!s.rental_property) return ["second_home"];
  const by = (n) => (deck.rental_operations.managers.find((m) => m.name === n) || {}).managed_by;
  const self = deck.financing.self_managed_rental_loan || "second_home";
  return [...new Set(s.rental_manager.map((n) => by(n) === "self" ? self : "investment"))];
}

export function sourceAnnual(src) {
  // Annual occupancy (nights rented ÷ nights available) and nights-weighted ADR of one source.
  if (src.resolution === "annual") return { occupancy: src.occupancy, adr: src.occupancy > 0 ? src.adr : null };
  const owner = src.owner_nights_by_month || {};
  let avail = 0, nights = 0, revenue = 0;
  MONTH_KEYS.forEach((m, i) => {
    const a = DAYS[i] - (owner[m] || 0), n = src.months[m].occupancy * a;
    avail += a; nights += n; if (src.months[m].adr != null) revenue += n * src.months[m].adr;
  });
  return { occupancy: avail ? nights / avail : 0, adr: nights ? revenue / nights : null };
}

// Section 7's approximate per-calendar-month fit, shared by the section 7 and 8 previews: plain mean and
// spread of occupancy across included sources (annual sources spread by the monthly sources' seasonal
// pattern), ADR from booked months only. Returns null when no source is included, else 12 x {n, occ, sd, adr}.
export function rentalMonthFit() {
  const inc = deck.rental_operations.sources.filter((s) => s.include);
  if (!inc.length) return null;
  const monthly = inc.filter((s) => s.resolution === "monthly");
  const occPat = MONTH_KEYS.map(() => []), adrPat = MONTH_KEYS.map(() => []);
  monthly.forEach((s) => {
    const a = sourceAnnual(s);
    if (!a.occupancy) return;
    MONTH_KEYS.forEach((m, i) => { occPat[i].push(s.months[m].occupancy / a.occupancy); if (s.months[m].adr != null) adrPat[i].push(s.months[m].adr / a.adr); });
  });
  const occP = occPat.map((xs) => xs.length ? mean(xs) : 1), adrP = adrPat.map((xs) => xs.length ? mean(xs) : (monthly.length ? null : 1));
  return MONTH_KEYS.map((m, i) => {
    const obs = inc.map((s) => s.resolution === "monthly" ? s.months[m]
      : { occupancy: Math.min(s.occupancy * occP[i], 1), adr: adrP[i] != null && s.occupancy > 0 ? s.adr * adrP[i] : null });
    const occ = obs.map((o) => o.occupancy), adrs = obs.filter((o) => o.adr != null).map((o) => o.adr);
    const mo = mean(occ);
    return { n: occ.length, occ: mo, sd: occ.length > 1 ? Math.sqrt(occ.reduce((a, x) => a + (x - mo) ** 2, 0) / (occ.length - 1)) : null,
             adr: adrs.length ? mean(adrs) : null };
  });
}

// Tax use class, same rule as classification.get_tax_use_class (IRC 280A day counts, federal layer thresholds),
// on section 7's approximate rented nights, for one plan's nights (default: the first plan). Returns { cls, personal,
// rented, headroom } (cls "—" with no sources; headroom = personal nights you could add before mixed_use, null for
// personal_use).
export function approxTaxClass(days = firstPlanDays()) {
  const fit = rentalMonthFit(), vh = TAX_FEDERAL.vacation_home;
  let personal = 0, rented = 0;
  MONTH_KEYS.forEach((m, i) => { const avail = DAYS[i] - days[m]; personal += days[m]; if (fit) rented += Math.min(fit[i].occ * avail, avail); });
  const limit = Math.max(vh.personal_days_floor, vh.personal_fraction_of_rented * rented);
  const cls = !fit ? "—" : rented <= vh.max_excluded_rented_days ? "personal_use" : personal > limit ? "mixed_use" : "rental";
  return { cls, personal, rented, headroom: fit && cls !== "personal_use" ? limit - personal : null };
}
