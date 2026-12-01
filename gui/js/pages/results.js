// The Results page = the visualization page: pick a run (or all runs), a plot type (every type the code can draw,
// plotting.registry.PLOT_TYPES), then its saved data; the server draws the PNG on demand. Also the run's tiles,
// warnings and summary across scenarios.

import { api, enc } from "../core/api.js";
import { $, button, el, labelled, row, say } from "../core/dom.js";
import { fmtTime, pct, usd } from "../core/format.js";
import { paintDeveloper } from "./developer.js";

export const viz = { runs: [], types: [], stages: [], runId: null, run: null, summary: null, plots: [], plotType: null, plotId: null, owner: null };
export const OWNER_GROUPS = { model: "Models (built once per run)", rent: "Rent cases", buy: "Buy scenarios", run: "The whole run" };
export const RUN_KINDS = { scenario_run: "run", model_build: "model build", stage_run: "stage re-run" };
export const runLabel = (r) => fmtTime(r.started) + " · " + (RUN_KINDS[r.kind] || r.kind) + " · "
  + (r.session_id ? r.session_id + " rev " + r.session_revision : r.label || "deck file") + (r.status !== "completed" ? " · " + r.status : "") + " · " + r.run_id;
export const ownerLabel = (p) => (viz.runId === "all" ? p.run_id + " · " : "") + p.owner.replace(/^[a-z]+:/, "") + (p.title ? " · " + p.title : "");

export async function vact(fn) {
  say($("#v-msg"), "");
  try { await fn(); } catch (e) { say($("#v-msg"), e.message, true); }
}

export function renderResults(host) {
  const runSel = el("select"); runSel.id = "v-run";
  runSel.addEventListener("change", () => vact(() => selectRun(runSel.value)));
  const typeSel = el("select"); typeSel.id = "v-type";
  typeSel.addEventListener("change", () => { viz.plotType = typeSel.value; pickDefaultPlot(); paintResults(); });
  const dataSel = el("select"); dataSel.id = "v-data";
  dataSel.addEventListener("change", () => {
    viz.plotId = dataSel.value ? +dataSel.value : null;
    const p = viz.plots.find((x) => x.plot_id === viz.plotId); if (p) viz.owner = p.owner;
    paintPlot();
  });
  const info = el("div"); info.id = "v-info"; info.style.display = "grid"; info.style.gap = "10px";
  const msg = el("p", "status-line"); msg.id = "v-msg"; msg.setAttribute("role", "status");
  const frame = el("div", "plot-frame"); frame.id = "v-frame";
  const open = el("p", "hint"); open.id = "v-open";
  const typeDesc = el("p", "hint"); typeDesc.id = "v-type-desc";
  const runFields = el("div", "fields"); runFields.append(labelled("Run", runSel, true));
  const plotFields = el("div", "fields"); plotFields.append(labelled("Plot type", typeSel), labelled("Saved data", dataSel));
  const runPanel = el("div", "panel"), plotPanel = el("div", "panel");
  runPanel.append(el("div", "group-title", "Saved run"), runFields, row(button("Refresh lists", () => vact(loadResultsLists), "ghost")), info);
  plotPanel.append(el("div", "group-title", "Plot"), plotFields, typeDesc, frame, open, msg);
  host.append(runPanel, plotPanel);
}

export async function loadResultsLists() {
  const [runs, types, stages] = await Promise.all([api("GET", "/runs"),
    viz.types.length ? { plot_types: viz.types } : api("GET", "/plot-types"),
    viz.stages.length ? { stages: viz.stages } : api("GET", "/stages")]);
  viz.runs = runs.runs; viz.types = types.plot_types; viz.stages = stages.stages;
  if (viz.runId !== "all" && !viz.runs.some((r) => r.run_id === viz.runId)) {
    const pick = viz.runs.find((r) => r.kind === "scenario_run" && r.status === "completed") || viz.runs[0];
    viz.runId = pick ? pick.run_id : null;
  }
  await selectRun(viz.runId);
  await paintDeveloper();
}

export let runSeq = 0;
export async function selectRun(runId) {
  const seq = ++runSeq;
  let run = null, summary = null, plots = [];
  if (runId === "all") plots = (await api("GET", "/plots")).plots;
  else if (runId) {
    [run, plots] = await Promise.all([api("GET", "/runs/" + enc(runId)), api("GET", "/plots?run_id=" + enc(runId)).then((r) => r.plots)]);
    if (run.kind === "scenario_run" && run.status === "completed") summary = await api("GET", "/runs/" + enc(runId) + "/summary").then((r) => r.rows).catch(() => null);
  }
  if (seq !== runSeq) return;  // a newer choice won while this one loaded
  viz.runId = runId || null; viz.run = run; viz.summary = summary; viz.plots = plots;
  const has = (t) => viz.plots.some((p) => p.plot_type === t);
  if (!viz.plotType || !has(viz.plotType)) { const t = viz.types.find((x) => has(x.name)) || viz.types[0]; viz.plotType = t ? t.name : null; }
  pickDefaultPlot();
  paintResults();
}

export function pickDefaultPlot() {
  const ps = viz.plots.filter((p) => p.plot_type === viz.plotType);
  const keep = ps.find((p) => p.plot_id === viz.plotId) || ps.find((p) => p.owner === viz.owner) || ps[0];
  viz.plotId = keep ? keep.plot_id : null;
  if (keep) viz.owner = keep.owner;
}

export function paintResults() {
  const runSel = $("#v-run");
  if (!runSel) return;
  runSel.textContent = "";
  if (!viz.runs.length) runSel.append(new Option("no runs yet: run a session on the Run page", ""));
  else {
    viz.runs.forEach((r) => runSel.append(new Option(runLabel(r), r.run_id)));
    runSel.append(new Option("All runs (every saved plot)", "all"));
  }
  runSel.value = viz.runId || "";
  paintRunInfo();
  const typeSel = $("#v-type");
  typeSel.textContent = "";
  const counts = {};
  viz.plots.forEach((p) => { counts[p.plot_type] = (counts[p.plot_type] || 0) + 1; });
  const kinds = [...Object.keys(OWNER_GROUPS), ...new Set(viz.types.map((t) => t.owner_kind).filter((k) => !(k in OWNER_GROUPS)))];
  kinds.forEach((k) => {
    const g = el("optgroup"); g.label = OWNER_GROUPS[k] || k;
    viz.types.filter((t) => t.owner_kind === k).forEach((t) => g.append(new Option(t.name + (counts[t.name] ? " (" + counts[t.name] + ")" : " (no data here)"), t.name)));
    if (g.children.length) typeSel.append(g);
  });
  if (!viz.types.length) typeSel.append(new Option("—", ""));
  typeSel.value = viz.plotType || "";
  const t = viz.types.find((x) => x.name === viz.plotType);
  $("#v-type-desc").textContent = t ? t.description : "";
  const dataSel = $("#v-data");
  dataSel.textContent = "";
  const ps = viz.plots.filter((p) => p.plot_type === viz.plotType);
  if (!ps.length) dataSel.append(new Option(viz.runId ? "no saved data for this plot type here" : "—", ""));
  ps.forEach((p) => dataSel.append(new Option(ownerLabel(p), p.plot_id)));
  dataSel.value = viz.plotId != null ? String(viz.plotId) : "";
  paintPlot();
}

export function paintRunInfo() {
  const info = $("#v-info");
  info.textContent = "";
  if (viz.runId === "all") { info.append(el("p", "hint", "Every saved plot, from every run in the database: the data list names each one's run.")); return; }
  const r = viz.run;
  if (!r) return;
  const m = r.manifest || {};
  const stats = el("div", "stat-row");
  [[r.status, (RUN_KINDS[r.kind] || r.kind) + " status"],
   [m.scenario_count != null ? m.scenario_count + " + " + m.reference_case_count : r.cases.buy.length + " + " + r.cases.rent.length, "buy scenarios + rent cases"],
   [m.duration_seconds != null ? Math.round(m.duration_seconds) + " s" : "—", "run time"],
   [r.session_id ? r.session_id + " · " + r.session_revision : "—", "session · revision"]]
    .forEach(([v, l]) => { const d = el("div", "stat"); d.append(el("b", null, String(v)), el("small", null, l)); stats.append(d); });
  info.append(stats, el("p", "hint", "Started " + fmtTime(r.started) + (r.label ? " · " + r.label : "") + " · " + (m.plot_count != null ? m.plot_count : viz.plots.length) + " saved plots"));
  const warnings = m.warnings || [];
  if (warnings.length) {
    const d = el("details", "sub"); d.append(el("summary", null, "Warnings (" + warnings.length + ")"));
    const ul = el("ul", "errlist warnlist"); warnings.forEach((w) => ul.append(el("li", null, w.where + ": " + w.message))); d.append(ul);
    info.append(d);
  }
  if (viz.summary && viz.summary.length) {
    const d = el("details", "sub"); d.open = true; d.append(el("summary", null, "Summary across scenarios (" + viz.summary.length + ")"));
    d.append(summaryTable(viz.summary)); info.append(d);
  }
}

export function summaryTable(rows) {
  const cols = Object.keys(rows[0]);
  const fmt = (k, v) => v == null ? "—" : typeof v !== "number" ? String(v)
    : /^p_|_share$/.test(k) ? pct(v, 1) : /^(delta_w|w_)/.test(k) ? usd.format(v) : String(v);
  const wrap = el("div", "tbl-wrap"), t = el("table"), thead = el("thead"), hr = el("tr"), tb = el("tbody");
  cols.forEach((c) => hr.append(el("th", typeof rows[0][c] === "number" ? "num" : null, c.replace(/_/g, " "))));
  thead.append(hr);
  rows.forEach((r) => { const tr = el("tr"); cols.forEach((c) => tr.append(el("td", typeof r[c] === "number" ? "num" : null, fmt(c, r[c])))); tb.append(tr); });
  t.append(thead, tb); wrap.append(t); return wrap;
}

export function paintPlot() {
  const frame = $("#v-frame"), open = $("#v-open");
  frame.textContent = ""; open.textContent = "";
  if (viz.plotId == null) {
    const none = viz.runId && viz.runId !== "all" && viz.plotType;
    frame.append(el("p", "hint", none
      ? "This run saved no data for " + viz.plotType + " (each run saves only the plots its stages produce). Pick another type, or “All runs” to see every run's."
      : "Pick a run, a plot type and its saved data."));
    return;
  }
  const p = viz.plots.find((x) => x.plot_id === viz.plotId);
  const wait = el("p", "hint", "Drawing…");
  const img = new Image();
  img.alt = (p ? p.plot_type + " · " + p.owner : "plot");
  img.onload = () => wait.remove();
  img.onerror = () => { img.remove(); wait.textContent = "Couldn't draw this plot (the server's console has the error)."; };
  img.src = "/api/plots/" + viz.plotId + ".png";
  frame.append(wait, img);
  const a = el("a", null, "Open the image on its own"); a.href = img.src; a.target = "_blank"; a.rel = "noopener";
  open.append(a, " · drawn on demand from the saved data, then cached in workspace/cache/plots.");
}
