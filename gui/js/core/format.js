// Number/date formatting and calendar constants.


export const usd = new Intl.NumberFormat("en-US", { style: "currency", currency: "USD", maximumFractionDigits: 0 });

export const usdK = (v) => v >= 1e6 ? "$" + (v / 1e6).toFixed(2).replace(/\.?0+$/, "") + "M" : "$" + Math.round(v / 1000) + "k";

// Trims trailing zeros only after a decimal point (20% stays "20%", 12.50% -> "12.5%").
export const pct = (f, d = 2) => { const t = (f * 100).toFixed(d); return (d > 0 ? t.replace(/\.?0+$/, "") : t) + "%"; };

export const ratePct = (r) => (r * 100).toFixed(2).replace(/\.?0+$/, "") + "%";  // 0.2 -> "20%", 0.044 -> "4.4%", 0 -> "0%"

export const MONTHS = ["Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec"];

export const MONTH_KEYS = MONTHS.map((m) => m.toLowerCase());

export const DAYS = [31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31];

export const mean = (xs) => xs.reduce((a, b) => a + b, 0) / xs.length;

export const marginalRate = (income, tbl) => tbl.reduce((r, [floor, rate]) => (income >= floor ? rate : r), tbl[0][1]);

export const tableFor = (byYear, year) => { const ys = Object.keys(byYear).map(Number).sort((a, b) => a - b); return byYear[ys.filter((y) => y <= year).pop() ?? ys[0]]; };

export const fmtBytes = (n) => n >= 1024 ** 3 ? (n / 1024 ** 3).toFixed(1).replace(/\.0$/, "") + " GB"
  : n >= 1024 ** 2 ? (n / 1024 ** 2).toFixed(1).replace(/\.0$/, "") + " MB" : n > 0 ? Math.max(1, Math.round(n / 1024)) + " KB" : "0 KB";

// A buy scenario in words: "5 years · $375,000 · FL · company_b · two_weeks". `s` has the swept fields (a row of the
// run summary, or built from the inputs); `only` limits it to some of them.
export const SCENARIO_DIMS = {
  horizon_years: ["Years", (v) => v + (v === 1 ? " year" : " years")],
  purchase_price: ["Price", (v) => usd.format(v)],
  residency_state: ["Home state", (v) => v],
  family_loan_repaid_at_sale: ["Family loan", (v) => v ? "loan paid back" : "loan not paid back"],
  rental_manager: ["Manager", (v) => v],
  personal_use_plan: ["Personal-use plan", (v) => v]
};
export const scenarioName = (s, only) => Object.entries(SCENARIO_DIMS)
  .filter(([k]) => s[k] != null && (!only || only.includes(k)) && !(k === "family_loan_repaid_at_sale" && !only && s[k]))
  .map(([k, [, fmt]]) => fmt(s[k])).join(" · ");

// "today, 2:14 PM", "yesterday, 9:02 AM", "Nov 30, 2026, 4:25 PM".
export function fmtWhen(iso) {
  const d = new Date(iso);
  if (!iso || Number.isNaN(+d)) return "";
  const day = (x) => new Date(x.getFullYear(), x.getMonth(), x.getDate()), ago = Math.round((day(new Date()) - day(d)) / 864e5);
  const time = d.toLocaleTimeString("en-US", { hour: "numeric", minute: "2-digit" });
  return (ago === 0 ? "today" : ago === 1 ? "yesterday" : d.toLocaleDateString("en-US", { month: "short", day: "numeric", year: "numeric" })) + ", " + time;
}

export const fmtTime = (iso) => iso ? String(iso).replace("T", " ").slice(0, 16) : "";
