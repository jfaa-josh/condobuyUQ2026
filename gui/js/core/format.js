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

export const fmtTime = (iso) => iso ? String(iso).replace("T", " ").slice(0, 16) : "";
