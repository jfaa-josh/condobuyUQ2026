// Section 13, run settings: report bands, solver settings, warning thresholds (on the Settings page; the Run controls are
// pages/run.js, on the Run page: both placed by layout.js).
// This file is the section's plug-in unit: its schema (`section13()`, rendered by pages/inputs.js), its own
// editors and its derived preview. sections/index.js lists the sections in order.

import { el } from "../core/dom.js";
import { pct } from "../core/format.js";
import { accept, reject } from "../core/invalid.js";
import { deck } from "../core/state.js";

export function section13() {
  return {
    n: 13, id: "run", title: "How results are calculated",
    intro: "How a run reports results and how precisely it computes them. Nothing here describes the property or your finances. Saved with each session.",
    more: "Models are projected as far as your longest comparison (Years until you sell), so there's no setting for that. Every run saves its inputs, models, results and plot data in one database (workspace/condobuy.sqlite), so it can be rerun exactly.",
    groups: [
      { title: "Ranges shown", fields: [
        { path: "run.report_quantiles", label: "Likely range", kind: "constant", type: "custom", render: quantileList, wide: true,
          hint: "Percentages from low to high; the first and last set the likely range in every result and plot.", more: "At least two, each larger than the one before. The middle outcome (median) is always shown. Values in between change nothing today." },
        { path: "run.outer_band.lo", label: "Wide range, low end", kind: "constant", type: "percent", step: 0.5, max: 50,
          hint: "Dashed on every plot. Below the likely range." },
        { path: "run.outer_band.hi", label: "Wide range, high end", kind: "constant", type: "percent", step: 0.5, max: 100,
          hint: "Above the likely range." }
      ]},
      { title: "Precision: the defaults are accurate to well under a dollar", fields: [
        { path: "run.solver.exit_price_integration_points", label: "Sale prices checked", kind: "constant", type: "number", min: 5, max: 400, step: 1,
          hint: "How many sale prices the tax is averaged over.", more: "Gauss-Hermite integration points. The tax has kinks (loss or gain, brackets), so it's averaged over the range of prices, not straight-lined." },
        { path: "run.solver.delta_w_moment_grouping_months", label: "Months grouped together", kind: "constant", type: "number", min: 1, max: 600, step: 1, unit: "months",
          hint: "12 = yearly. Smaller is much slower.", more: "The average and spread of the result are always exact. Its shape (skew and tail weight) groups months into blocks this long: 12 = yearly, 3 = quarterly, 1 = none. The time needed grows with the 4th power of the number of blocks." },
        { path: "run.solver.cornish_fisher.z_range", label: "How far into the tails", kind: "constant", type: "number", min: 1, max: 12, step: 0.5, unit: "sd",
          hint: "In standard deviations.", more: "How far the result's distribution is traced from its four moments (the Cornish-Fisher expansion)." },
        { path: "run.solver.cornish_fisher.grid_points", label: "Points traced", kind: "constant", type: "number", min: 101, max: 100001, step: 100,
          hint: "More = smoother plots." },
        { path: "run.solver.cornish_fisher.check_z", label: "Reliability check range", kind: "constant", type: "number", min: 0.5, max: 12, step: 0.5, unit: "sd",
          hint: "Must be below How far into the tails.", more: "If the expansion doesn't keep rising over ± this range, the run warns that the tails are unreliable." }
      ]},
      { title: "When to warn", fields: [
        { path: "run.warning_thresholds.special_assessment_tail", label: "Special assessments left out", kind: "constant", type: "percent", step: 0.5, max: 100,
          hint: "Warn above this chance of more than Most to count.", more: "Most to count is under Ongoing costs. Raise it if a run warns." },
        { path: "run.warning_thresholds.forecast_band_coverage", label: "Forecast check tolerance", kind: "constant", type: "percent", step: 1, max: 100,
          hint: "Warn when a forecast misses by more than this.", more: "Every run checks how often what really happened fell inside each forecast's likely range, for its training data and at each length of time compared. It should match the range's width (80% for 10–90%)." }
      ]}
    ],
    preview: previewRun
  };
}

// run.report_quantiles as a comma-separated list of percentages ("10, 50, 90").
export function quantileList(wrap, onChange, err) {
  const i = el("input"); i.type = "text"; i.spellcheck = false; i.setAttribute("aria-label", "Report quantiles, percent, comma-separated");
  i.value = deck.run.report_quantiles.map((q) => +(q * 100).toFixed(4)).join(", ");
  i.addEventListener("input", () => {
    const parts = i.value.split(",").map((t) => t.trim()).filter((t) => t !== "");
    const vals = parts.map(Number);
    if (vals.length < 2 || vals.some((v) => !Number.isFinite(v) || v <= 0 || v >= 100)) { reject(i, err, "Enter at least two percentages between 0 and 100, separated by commas."); return; }
    if (vals.some((v, k) => k > 0 && v <= vals[k - 1])) { reject(i, err, "Each must be larger than the one before."); return; }
    accept(i, err);
    deck.run.report_quantiles = vals.map((v) => v / 100);
    onChange();
  });
  const a = el("div", "affix"); a.append(i, el("span", null, "%"));
  wrap.append(a);
}

// Run-setting checks, mirroring input_deck.get_report_quantiles / get_outer_band / get_solver_settings /
// get_warning_thresholds.
export function runChecks() {
  const r = deck.run, q = r.report_quantiles, ob = r.outer_band, sv = r.solver, cf = sv.cornish_fisher;
  const isInt = (v) => Number.isInteger(v);
  return [
    ["Likely range: 2 or more, rising, within 0–100%", q.length >= 2 && q.every((v, k) => v > 0 && v < 1 && (k === 0 || v > q[k - 1]))],
    ["Wide range is outside the likely range", ob.lo > 0 && ob.lo < q[0] && ob.hi > q[q.length - 1] && ob.hi < 1],
    ["Sale prices checked: whole number, 5 or more", isInt(sv.exit_price_integration_points) && sv.exit_price_integration_points >= 5],
    ["Months grouped: whole number, 1 or more", isInt(sv.delta_w_moment_grouping_months) && sv.delta_w_moment_grouping_months >= 1],
    ["Points traced: whole number, 101 or more", isInt(cf.grid_points) && cf.grid_points >= 101],
    ["Check range is below the tails", cf.check_z > 0 && cf.check_z < cf.z_range],
    ["Special assessments within 0–100%", r.warning_thresholds.special_assessment_tail > 0 && r.warning_thresholds.special_assessment_tail < 1],
    ["Forecast check within 0–100%", r.warning_thresholds.forecast_band_coverage > 0 && r.warning_thresholds.forecast_band_coverage < 1]
  ];
}

// An illustrative right-skewed distribution with the report band shaded and the outer band dashed.
export function bandSketch() {
  const NS = "http://www.w3.org/2000/svg", W = 560, H = 150, pad = 18;
  const q = deck.run.report_quantiles, ob = deck.run.outer_band;
  const svg = document.createElementNS(NS, "svg");
  svg.setAttribute("viewBox", "0 0 " + W + " " + H); svg.setAttribute("width", "100%"); svg.setAttribute("role", "img");
  svg.setAttribute("aria-label", "Illustration: likely range " + pct(q[0], 1) + " to " + pct(q[q.length - 1], 1) + " shaded, wide range " + pct(ob.lo, 1) + " to " + pct(ob.hi, 1) + " dashed");
  const sigma = 0.45, mu = 0;
  // Inverse normal CDF (Acklam) for the band positions.
  const inv = (p) => {
    const a = [-39.69683028665376, 220.9460984245205, -275.9285104469687, 138.357751867269, -30.66479806614716, 2.506628277459239];
    const b = [-54.47609879822406, 161.5858368580409, -155.6989798598866, 66.80131188771972, -13.28068155288572];
    const c = [-0.007784894002430293, -0.3223964580411365, -2.400758277161838, -2.549732539343734, 4.374664141464968, 2.938163982698783];
    const d = [0.007784695709041462, 0.3224671290700398, 2.445134137142996, 3.754408661907416];
    const pl = 0.02425;
    if (p < pl) { const t = Math.sqrt(-2 * Math.log(p)); return (((((c[0] * t + c[1]) * t + c[2]) * t + c[3]) * t + c[4]) * t + c[5]) / ((((d[0] * t + d[1]) * t + d[2]) * t + d[3]) * t + 1); }
    if (p > 1 - pl) { const t = Math.sqrt(-2 * Math.log(1 - p)); return -(((((c[0] * t + c[1]) * t + c[2]) * t + c[3]) * t + c[4]) * t + c[5]) / ((((d[0] * t + d[1]) * t + d[2]) * t + d[3]) * t + 1); }
    const t = p - 0.5, r = t * t;
    return (((((a[0] * r + a[1]) * r + a[2]) * r + a[3]) * r + a[4]) * r + a[5]) * t / (((((b[0] * r + b[1]) * r + b[2]) * r + b[3]) * r + b[4]) * r + 1);
  };
  const xq = (p) => Math.exp(mu + sigma * inv(p));
  const x0 = xq(0.0005), x1 = xq(0.9995);
  const sx = (x) => pad + (x - x0) / (x1 - x0) * (W - 2 * pad);
  const dens = (x) => Math.exp(-Math.pow(Math.log(x) - mu, 2) / (2 * sigma * sigma)) / (x * sigma * Math.sqrt(2 * Math.PI));
  const peak = dens(Math.exp(mu - sigma * sigma));
  const sy = (y) => H - pad - y / peak * (H - 2 * pad - 14);
  const path = (from, to) => {
    let d = "M" + sx(from) + "," + sy(0);
    for (let k = 0; k <= 120; k++) { const x = from + (to - from) * k / 120; d += " L" + sx(x).toFixed(1) + "," + sy(dens(x)).toFixed(1); }
    return d + " L" + sx(to) + "," + sy(0) + " Z";
  };
  const mk = (tag, attrs) => { const e = document.createElementNS(NS, tag); Object.entries(attrs).forEach(([k, v]) => e.setAttribute(k, v)); return e; };
  const valid = q.length >= 2 && ob.lo > 0 && ob.hi < 1;
  if (valid) svg.append(mk("path", { d: path(xq(q[0]), xq(q[q.length - 1])), fill: "var(--accent)", "fill-opacity": "0.18" }));
  svg.append(mk("path", { d: path(x0, x1), fill: "none", stroke: "var(--accent)", "stroke-width": "2" }));
  const label = (x, text, anchor) => { const t = mk("text", { x: sx(x), y: 12, "text-anchor": anchor, "font-size": "11", fill: "var(--muted)" }); t.textContent = text; svg.append(t); };
  if (valid) {
    [ob.lo, ob.hi].forEach((p) => svg.append(mk("line", { x1: sx(xq(p)), x2: sx(xq(p)), y1: 18, y2: sy(0), stroke: "var(--muted)", "stroke-dasharray": "4 3" })));
    svg.append(mk("line", { x1: sx(xq(0.5)), x2: sx(xq(0.5)), y1: 18, y2: sy(0), stroke: "var(--accent)", "stroke-width": "1.5" }));
    label(xq(ob.lo), pct(ob.lo, 1), "middle"); label(xq(ob.hi), pct(ob.hi, 1), "middle"); label(xq(0.5), "median", "middle");
  }
  svg.append(mk("line", { x1: pad, x2: W - pad, y1: sy(0), y2: sy(0), stroke: "var(--line)" }));
  return svg;
}

export function previewRun(box) {
  const s = deck.scenario, r = deck.run, q = r.report_quantiles, sv = r.solver;
  const checks = runChecks();
  const pills = el("div", "ids key");
  checks.forEach(([label, ok]) => pills.append(el("span", "pill " + (ok ? "ok" : "bad"), (ok ? "✓ " : "✗ ") + label)));
  const maxH = Math.max(...s.horizon_months) / 12;
  // ΔW shape cost relative to the default grouping, for the longest horizon: ~ (pieces)^4, pieces ∝ months / grouping.
  const pieces = (g) => 2 * 8 * Math.ceil(maxH * 12 / g) + 2;
  const rel = Math.pow(pieces(sv.delta_w_moment_grouping_months) / pieces(12), 4);
  const stats = el("div", "stat-row");
  [[pct(q[0], 1) + "–" + pct(q[q.length - 1], 1), "likely range"], [pct(r.outer_band.lo, 1) + "–" + pct(r.outer_band.hi, 1), "wide range"],
   [Math.round(maxH * 12) + " months", "projected (your longest comparison)"],
   [rel < 1.05 && rel > 0.95 ? "default" : (rel >= 1 ? "~" + Math.round(rel).toLocaleString() + "× slower" : "~" + (1 / rel).toFixed(0) + "× faster"), "run time, against yearly grouping"]]
    .forEach(([v, l]) => { const d = el("div", "stat"); d.append(el("b", null, v), el("small", null, l)); stats.append(d); });
  box.append(stats, pills, bandSketch(),
    el("p", "hint", "Just an illustration: the shaded area is the likely range, the dashed lines the wide range."));
}
