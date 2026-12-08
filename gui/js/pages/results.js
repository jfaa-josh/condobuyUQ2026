// The Results page. Pick a run; then, top to bottom: the answer (the chance that buying wins, the typical gain or loss
// and its likely range, one row per comparison) with the summary plot; the run's warnings; every plot, picked by the
// question it answers (plotting.registry: each type's plain title and question) and then by years, price, manager ...;
// and, folded away, managing runs: the pick table that deletes them (stage re-runs are runs of their own, deleted only
// when picked) and what the database and the plot cache take on disk. The server draws a plot when it's first viewed.

import { api, enc } from "../core/api.js";
import { $, button, el, labelled, row, say, table, td } from "../core/dom.js";
import { fmtBytes, fmtTime, pct, SCENARIO_DIMS, scenarioName, usd } from "../core/format.js";
import { confirmDialog, pickTable } from "../core/pick.js";
import { latentLabel } from "../inputs/approx.js";
import { paintDeveloper } from "./developer.js";
import { srv } from "./sessions.js";

// `want` = the plot pickers' choices so far ({facet: value}), kept when the type or the run changes.
export const viz = { runs: [], types: [], questions: [], stages: [], runId: null, run: null, summary: null, plots: [], question: null, plotType: null, plotId: null, want: {} };
export const RUN_KINDS = { scenario_run: "run", model_build: "forecast build", stage_run: "stage re-run" };
// A session's name (its id once it's deleted) and the version (stored as `revision`) that ran.
const sessionLabel = (r) => ((srv.sessions.find((s) => s.session_id === r.session_id) || {}).name || r.session_id) + ", version " + r.session_revision;
// A session run: the property's street address (its label since 2026-12-07; left out when the session is named after
// it), then the session.
const fromSession = (r) => { const s = sessionLabel(r); return r.label && !s.startsWith(r.label) ? r.label + " · " + s : s; };
export const runLabel = (r) => fmtTime(r.started) + " · " + (r.session_id ? fromSession(r) : r.label || "inputs file")
  + (r.kind === "scenario_run" ? "" : " · " + (RUN_KINDS[r.kind] || r.kind)) + (r.status !== "completed" ? " · " + r.status : "") + " (" + r.run_id.split("-").pop() + ")";

export async function vact(fn) {
  say($("#v-msg"), "");
  try { await fn(); } catch (e) { say($("#v-msg"), e.message, true); }
}

export function renderResults(host) {
  const runSel = el("select"); runSel.id = "v-run";
  runSel.addEventListener("change", () => vact(() => selectRun(runSel.value)));
  const runFields = el("div", "fields"); runFields.append(labelled("Run", runSel, true));
  const msg = el("p", "status-line"); msg.id = "v-msg"; msg.setAttribute("role", "status");
  const info = el("p", "hint"); info.id = "v-info";
  const runPanel = el("div", "panel slim"); runPanel.append(runFields, info, msg);
  const answer = el("div", "panel"); answer.id = "v-answer";
  const warn = el("div"); warn.id = "v-warn";

  const plotPanel = el("div", "panel"), qBox = el("div", "chips questions"); qBox.id = "v-questions"; qBox.setAttribute("role", "group"); qBox.setAttribute("aria-label", "What the plots answer");
  const typeSel = el("select"); typeSel.id = "v-type";
  typeSel.addEventListener("change", () => { viz.plotType = typeSel.value; paintPlots(); });
  const facets = el("div", "fields compact"); facets.id = "v-facets";
  const frame = el("div", "plot-frame"); frame.id = "v-frame";
  const typeFields = el("div", "fields"); typeFields.append(labelled("Plot", typeSel, true));
  const desc = el("p", "hint"); desc.id = "v-type-desc";
  const open = el("p", "hint"); open.id = "v-open";
  plotPanel.append(el("h2", "panel-title", "Plots"), qBox, typeFields, facets, desc, frame, open);

  const manage = el("details", "panel fold"), list = el("div", "stack-sm"); list.id = "v-manage";
  const storage = el("p", "hint"); storage.id = "v-storage";
  const del = button("Delete selected", () => mact(deletePickedRuns), "danger"); del.id = "v-delete";
  const mmsg = el("p", "status-line"); mmsg.id = "v-mmsg"; mmsg.setAttribute("role", "status");
  manage.append(el("summary", null, "Manage: delete runs and see disk space"),
    el("p", "hint", "Tick runs, or click rows (Ctrl+click adds one, Shift+click picks a range). A run goes with its results, models and plots. A stage re-run is a run of its own: it's deleted only when you pick it."),
    list, row(del, button("Refresh the list", () => mact(loadResultsLists), "ghost")), mmsg, storage);
  host.append(runPanel, answer, warn, plotPanel, manage);
}

async function mact(fn) {
  say($("#v-mmsg"), "");
  try { await fn(); } catch (e) { say($("#v-mmsg"), e.message, true); }
}

export async function loadResultsLists() {
  const [runs, types, stages] = await Promise.all([api("GET", "/runs"),
    viz.types.length ? { plot_types: viz.types, questions: viz.questions } : api("GET", "/plot-types"),
    viz.stages.length ? { stages: viz.stages } : api("GET", "/stages")]);
  viz.runs = runs.runs; viz.types = types.plot_types; viz.questions = types.questions; viz.stages = stages.stages;
  paintRunTable();
  paintStorage();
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
  paintResults();
}

export function paintResults() {
  if (!$("#v-run")) return;
  paintRunPicker();
  paintRunInfo();
  paintAnswer();
  paintWarnings();
  paintPlots();
}

// The list of sessions loaded: the picker and the delete table show session names.
export function paintRunNames() {
  if (!viz.runs.length) return;
  paintRunPicker();
  paintRunTable();
}

function paintRunPicker() {
  const runSel = $("#v-run");
  runSel.textContent = "";
  if (!viz.runs.length) runSel.append(new Option("no runs yet", ""));
  else {
    viz.runs.forEach((r) => runSel.append(new Option(runLabel(r), r.run_id)));
    runSel.append(new Option("All runs (plots only)", "all"));
  }
  runSel.value = viz.runId || "";
}

function paintRunInfo() {
  const r = viz.run, m = (r && r.manifest) || {};
  $("#v-info").textContent = !r ? "" : [r.status === "completed" ? "" : "Status: " + r.status,
    (m.scenario_count != null ? m.scenario_count : r.cases.buy.length) + " ways of buying, " + (m.reference_case_count != null ? m.reference_case_count : r.cases.rent.length) + " of the other side",
    m.duration_seconds != null ? "took " + Math.round(m.duration_seconds) + " seconds" : ""].filter(Boolean).join(" · ");
}

// --- The answer -----------------------------------------------------------------------------------------------------
const money = (v) => v == null ? "—" : (v > 0 ? "+" : v < 0 ? "−" : "") + usd.format(Math.abs(v));
// A chance in words that never claims certainty: 0.0004 -> "under 0.1%".
const chance = (p) => p == null ? "—" : p < 0.001 ? "under 0.1%" : p > 0.999 ? "over 99.9%" : (p * 100).toFixed(1) + "%";

// The band's two columns, whatever the run's likely range was: [["delta_w_p10", "10%"], ["delta_w_p90", "90%"]].
function bandColumns(r) {
  return Object.keys(r).filter((k) => /^delta_w_p\d+$/.test(k)).map((k) => [k, +k.slice("delta_w_p".length) + "%"]);
}

function paintAnswer() {
  const box = $("#v-answer"), rows = viz.summary;
  box.textContent = "";
  box.append(el("h2", "panel-title", "The answer"));
  if (!rows || !rows.length) {
    box.append(el("p", "hint", !viz.runs.length ? "No runs yet. Open some inputs, then press Run at the top." : viz.runId === "all" ? "Pick one run to see its answer."
      : viz.run && viz.run.kind !== "scenario_run" ? "This isn't a full run, so it has no answer of its own. Its plots are below." : "This run has no results."));
    return;
  }
  const p = rows.map((r) => r.p_buy_beats_rent), wins = p.filter((x) => x > 0.5).length, best = rows[p.indexOf(Math.max(...p))];
  const dims = Object.keys(SCENARIO_DIMS).filter((k) => k in rows[0] && rows.some((r) => r[k] != null));
  const varies = dims.filter((k) => new Set(rows.map((r) => r[k])).size > 1), same = dims.filter((k) => !varies.includes(k));
  const head = el("p", "answer-line");
  const otherWins = (rows[0].comparison === "invest_only" ? "Just investing" : "Renting and investing") + " is more likely to win";
  head.append(el("b", null, rows.length === 1 ? (wins ? "Buying is more likely to win." : otherWins + ".")
    : wins === 0 ? otherWins + " in all " + rows.length + " comparisons."
    : wins === rows.length ? "Buying is more likely to win in all " + rows.length + " comparisons."
    : "Buying is more likely to win in " + wins + " of " + rows.length + " comparisons."));
  if (rows.length > 1) head.append(" Buying's best chance: " + chance(best.p_buy_beats_rent) + " (" + scenarioName(best, varies) + ").");
  box.append(head);
  if (same.length && rows.length > 1) box.append(el("p", "hint", "The same in every comparison: " + scenarioName(rows[0], same) + "."));

  const [lo, hi] = bandColumns(rows[0]), sa = rows.some((r) => r.p_buy_beats_rent_with_special_assessments != null);
  const cols = varies.map((k) => [SCENARIO_DIMS[k][0], k === "purchase_price"]).concat([["Chance buying wins", 1]], sa ? [["With special assessments", 1]] : [], [["Typical gain or loss", 1]], lo && hi ? [["Likely range (" + lo[1] + " to " + hi[1] + ")", 1]] : []);
  const body = rows.map((r) => {
    const tr = el("tr"), c = el("td", "num chance"), box = el("span", "chance-in"), bar = el("span", "bar"); bar.style.setProperty("--p", (r.p_buy_beats_rent * 100) + "%");
    box.append(bar, chance(r.p_buy_beats_rent)); c.append(box);
    if (r.residency_doubtful) { const b = el("span", "pill warn", "residency?"); b.title = "Your own nights reach the property state's residency limit, so that state may treat you as a resident. Check with a tax adviser."; c.append(" ", b); }
    varies.forEach((k) => tr.append(td(SCENARIO_DIMS[k][1](r[k]), k === "purchase_price" ? "num" : null)));
    tr.append(c);
    if (sa) tr.append(td(chance(r.p_buy_beats_rent_with_special_assessments), "num dim"));
    tr.append(td(money(r.delta_w_median), "num " + (r.delta_w_median < 0 ? "neg" : "pos")));
    if (lo && hi) tr.append(td(money(r[lo[0]]) + " to " + money(r[hi[0]]), "num dim"));
    return tr;
  });
  const main = table(cols, body); main.classList.add("answer-table");
  const other = SCENARIO_DIMS.comparison[1](rows[0].comparison || "rent_and_invest");
  box.append(main, el("p", "hint", "Gain or loss: how much wealthier buying leaves you at the sale than " + other + ", after tax. Typical is the middle outcome; the likely range leaves out the most extreme ones at each end."
    + (sa ? " Special assessments are left out except in their own column." : "")));
  const summaryPlot = viz.plots.find((x) => x.plot_type === "run_summary");
  if (summaryPlot) { const frame = el("div", "plot-frame"); drawPlot(summaryPlot, frame); box.append(frame); }
  const d = el("details", "sub"); d.append(el("summary", null, "Show all columns"), fullTable(rows)); box.append(d);
}

// Every column of the run's summary, as the run saved it.
function fullTable(rows) {
  const cols = Object.keys(rows[0]);
  const fmt = (k, v) => v == null ? "—" : typeof v !== "number" ? String(v)
    : /^p_|_share$/.test(k) ? pct(v, 1) : /^(delta_w|w_)/.test(k) || k === "purchase_price" ? usd.format(v) : String(v);
  return table(cols.map((c) => [c.replace(/^delta_w/, "gain or loss").replace(/_/g, " "), typeof rows[0][c] === "number"]),
    rows.map((r) => { const tr = el("tr"); cols.forEach((c) => tr.append(td(fmt(c, r[c]), typeof r[c] === "number" ? "num" : null))); return tr; }));
}

// --- Warnings -------------------------------------------------------------------------------------------------------
function plainWarning(text) {
  const t = String(text), band = t.match(/(\d+)-yr outcomes inside the projection's (\d+)% band (\d+)%/);
  const cpi = t.match(/CPI for the closing month \(([\d-]+)\) isn't in the general CPI data yet -- (ADR|utility bills) restated to ([\d-]+) dollars/);
  if (band) return "in the past, " + band[1] + "-year outcomes landed inside the forecast's " + band[2] + "% range " + band[3] + "% of the time, so the range looks too " + (+band[3] < +band[2] ? "narrow" : "wide") + ".";
  if (cpi) return "inflation data doesn't reach the closing month (" + cpi[1] + ") yet, so " + (cpi[2] === "ADR" ? "nightly rates" : "utility bills") + " are in " + cpi[3] + " dollars.";
  return t.replace(/^forecast_models\.\w+: /, "");
}
const plainWhere = (t) => String(t).replace(/forecast_models\.(\w+)/, (_, k) => latentLabel(k) + " forecast").replace(/^forecast_models$/, "Forecast models")
  .replace(/ \(distribution check\)/, "").replace("rental_operations priors", "Rental fit").replace("utilities prior", "Utilities fit");

function paintWarnings() {
  const box = $("#v-warn"), list = (viz.run && viz.run.manifest && viz.run.manifest.warnings) || [];
  box.textContent = ""; box.hidden = !list.length;
  if (!list.length) return;
  const d = el("details", "panel fold warn"), ul = el("ul", "errlist warnlist");
  list.forEach((w) => { const li = el("li", null, plainWhere(w.where) + ": " + plainWarning(w.message)); li.title = w.where + ": " + w.message; ul.append(li); });
  d.append(el("summary", null, list.length === 1 ? "1 warning about this run" : list.length + " warnings about this run"), ul);
  box.append(d);
}

// --- Plots ----------------------------------------------------------------------------------------------------------
// What distinguishes one saved plot of a type from another: {facet: text}, from its owner ("buy:<label>", "rent:<label>",
// "model:<name>", "run") and title. A buy scenario's values come from the run's summary; without one (a stage re-run,
// All runs) they're read from its label, where the manager and the plan can't be told apart.
function facetsOf(p) {
  const f = {}, i = p.owner.indexOf(":"), kind = i < 0 ? p.owner : p.owner.slice(0, i), key = i < 0 ? "" : p.owner.slice(i + 1);
  if (viz.runId === "all") { const r = viz.runs.find((x) => x.run_id === p.run_id); f.Run = r ? runLabel(r) : p.run_id; }
  if (kind === "buy") {
    const rowOf = (viz.summary || []).find((r) => r.scenario === key);
    const m = key.match(/^buy_h(\w+?)_c(\d{4}-\d{2})_p([\d.]+)_([A-Z]{2})(_loan_kept)?_(.+)$/), old = key.match(/^buy_h(\d+)y_p([\d.]+)_([A-Z]{2})(_loan_kept)?_(.+)$/);
    const add = (dim, v) => { if (v != null) f[SCENARIO_DIMS[dim][0]] = SCENARIO_DIMS[dim][1](v); };
    if (rowOf) Object.keys(SCENARIO_DIMS).forEach((k) => add(k, rowOf[k]));
    else if (m) { add("horizon_months", heldMonths(m[1])); add("closing_date", m[2]); add("purchase_price", +m[3]); add("residency_state", m[4]); f["Manager and plan"] = m[6]; }
    else if (old) { add("horizon_years", +old[1]); add("purchase_price", +old[2]); add("residency_state", old[3]); add("family_loan_repaid_at_sale", !old[4]); f["Manager and plan"] = old[5]; }
    else f.Comparison = key;
  } else if (kind === "rent") {
    const m = key.match(/^rent_ref\d+_h(\w+?)_c(\d{4}-\d{2})_([A-Z]{2})$/), old = key.match(/^rent_ref\d+_h(\d+)y_([A-Z]{2})$/);
    f.Side = "the other side";
    if (m) { f.Held = SCENARIO_DIMS.horizon_months[1](heldMonths(m[1])); f.Closing = SCENARIO_DIMS.closing_date[1](m[2]); f["Tax home state"] = m[3]; }
    else if (old) { f.Held = SCENARIO_DIMS.horizon_years[1](+old[1]); f["Tax home state"] = old[2]; } else f.Comparison = key;
  } else if (kind === "model") f.Model = modelName(key);
  if (kind === "buy") f.Side = "buying";
  const what = String(p.title || "").split(" — ")[0].split(":")[0].trim();
  f.What = kind === "model" || !what || what === p.plot_type ? "" : what.replace(/ per Month$/, "").replace(/^ADR$/, "Nightly rate").replace(/^Gross Rental Revenue$/, "Rent before fees").replace(/^Alternate Lodging Cost$/, "Other lodging").replace(/^Nights Rented$/, "Rented nights");
  return f;
}

const MODEL_NAMES = { yfinance_spx: "Stock market", fred_denver_homes: "Home prices", bls_cpi_all_nsa: "General inflation", insurance_annual: "Insurance", maintenance_annual: "Maintenance",
  utilities: "Utilities", hoa_dues_annual: "HOA dues", market_value: "Assessor's value", occupancy: "Occupancy", special_assessment: "Special assessments" };
function modelName(key) {
  const last = key.split("/").pop();
  if (key === "rental_operations_priors/adr") return "Nightly rate";
  return key.startsWith("derived_variables/") ? latentLabel(last) : MODEL_NAMES[last] || last.replace(/_/g, " ");
}

const FACET_ORDER = ["Run", "Side", "What", "Model", "Compared with", "Closing", "Held", "Price", "Tax home state", "Gift or loan", "Manager", "Personal-use plan", "Manager and plan", "Comparison"];
// A label's holding time ("5y", "1y6m", "6m", results.horizon_label) in months.
function heldMonths(t) { const m = String(t).match(/^(?:(\d+)y)?(?:(\d+)m)?$/); return m ? (+m[1] || 0) * 12 + (+m[2] || 0) : NaN; }

function paintPlots() {
  const has = (t) => viz.plots.some((p) => p.plot_type === t.name);
  const types = viz.types.filter(has);
  const qBox = $("#v-questions"), typeSel = $("#v-type"), facets = $("#v-facets");
  const t0 = types.find((t) => t.name === viz.plotType);
  if (t0) viz.question = t0.question;
  if (!types.some((t) => t.question === viz.question)) viz.question = (types.find((t) => t.name === "delta_w_distribution") || types[0] || {}).question || null;
  const here = types.filter((t) => t.question === viz.question);
  if (!here.some((t) => t.name === viz.plotType)) viz.plotType = (here.find((t) => t.name === "delta_w_distribution") || here[0] || {}).name || null;

  qBox.textContent = "";
  viz.questions.filter((q) => types.some((t) => t.question === q)).forEach((q) => {
    const c = el("label", "chip"), i = el("input"); i.type = "radio"; i.name = "v-question"; i.checked = q === viz.question;
    i.addEventListener("change", () => { viz.question = q; viz.plotType = null; paintPlots(); $('#v-questions input:checked').focus(); });
    c.append(i, el("span", null, q)); qBox.append(c);
  });
  typeSel.textContent = "";
  here.forEach((t) => typeSel.append(new Option(t.title, t.name)));
  if (!here.length) typeSel.append(new Option("no plots here", ""));
  typeSel.value = viz.plotType || "";
  const t = viz.types.find((x) => x.name === viz.plotType);
  $("#v-type-desc").textContent = t ? t.description + "." : "";

  // One picker per facet that still has a choice, each narrowed by the ones before it.
  const buyFirst = (p) => (p.owner.startsWith("rent:") ? 1 : 0);
  let left = viz.plots.filter((p) => p.plot_type === viz.plotType).sort((x, y) => buyFirst(x) - buyFirst(y)).map((p) => ({ p, f: facetsOf(p) }));
  facets.textContent = "";
  FACET_ORDER.forEach((name) => {
    const values = [...new Set(left.map((x) => x.f[name] || ""))];
    if (!left.length) return;
    const v = values.includes(viz.want[name]) ? viz.want[name] : values[0];
    if (values.length > 1) {
      const s = el("select"); s.id = "v-facet-" + name.replace(/\W+/g, "-").toLowerCase();
      values.forEach((x) => s.append(new Option(x || "—", x)));
      s.value = v;
      s.addEventListener("change", () => { viz.want[name] = s.value; paintPlots(); const again = document.getElementById(s.id); if (again) again.focus(); });
      facets.append(labelled(name, s));
    }
    left = left.filter((x) => (x.f[name] || "") === v);
  });
  facets.hidden = !facets.children.length;
  viz.plotId = left.length ? left[0].p.plot_id : null;
  paintPlot(left.length ? left[0].p : null);
}

function drawPlot(p, frame) {
  const wait = el("p", "hint", "Drawing…"), img = new Image(), t = viz.types.find((x) => x.name === p.plot_type);
  img.alt = (t ? t.title : p.plot_type) + " · " + p.owner.replace(/^[a-z]+:/, "");
  img.onload = () => wait.remove();
  img.onerror = () => { img.remove(); wait.textContent = "Couldn't draw this plot (the server's console has the error)."; };
  img.src = "/api/plots/" + p.plot_id + ".png";
  frame.append(wait, img);
  return img.src;
}

function paintPlot(p) {
  const frame = $("#v-frame"), open = $("#v-open");
  frame.textContent = ""; open.textContent = "";
  if (!p) { frame.append(el("p", "hint", viz.runId ? "This run saved no plots." : "Run something first.")); return; }
  const a = el("a", null, "Open the picture on its own"); a.href = drawPlot(p, frame); a.target = "_blank"; a.rel = "noopener";
  open.append(a, el("code", "f-key tech", " " + p.plot_type + " · " + p.owner));
}

// --- Managing runs --------------------------------------------------------------------------------------------------
// Where a run came from: its session, or its label; a stage re-run's source run is marked once it's deleted.
const runSource = (r) => {
  if (r.session_id) return fromSession(r);
  const m = r.kind === "stage_run" && / from (\S+)$/.exec(r.label || "");
  return (r.label || "—") + (m && !viz.runs.some((x) => x.run_id === m[1]) ? " (source deleted)" : "");
};

export function paintRunTable() {
  const host = $("#v-manage"), del = $("#v-delete");
  if (!host) return;
  host.textContent = "";
  const paintButton = (ids) => { del.disabled = !ids.length; del.textContent = ids.length ? "Delete selected (" + ids.length + ")" : "Delete selected"; };
  if (!viz.runs.length) { viz.picker = null; paintButton([]); host.append(el("p", "hint", "No saved runs.")); return; }
  viz.picker = pickTable([["Started"], ["Type"], ["From", false, true], ["Status"], ["Run"]],
    viz.runs.map((r) => ({ id: r.run_id, label: runLabel(r), disabled: r.deletable === false,
      title: r.deletable === false ? "In progress: it can be deleted once it finishes" : null,
      cells: [fmtTime(r.started), RUN_KINDS[r.kind] || r.kind, runSource(r), r.status, r.run_id] })),
    paintButton);
  host.append(viz.picker.node);
}

export async function paintStorage() {
  const p = $("#v-storage");
  if (!p) return;
  const s = await api("GET", "/storage").catch(() => null);
  p.textContent = s ? "On disk: saved runs and sessions " + fmtBytes(s.database_bytes) + " (deleting frees it); plot pictures " + fmtBytes(s.plot_cache_bytes)
    + ", kept under " + fmtBytes(s.plot_cache_max_bytes) + " automatically (unused for " + s.plot_cache_max_age_days + " days: removed, and redrawn when next viewed)." : "";
}

export async function deletePickedRuns() {
  const ids = viz.picker ? viz.picker.picked() : [];
  if (!ids.length) return;
  const n = ids.length, many = n === 1 ? "run" : n + " runs";
  const items = ids.map((id) => { const r = viz.runs.find((x) => x.run_id === id); return r ? runLabel(r) : id; });
  const ok = await confirmDialog({ title: "Delete " + many + "?",
    message: "Each goes with its results, models and plots. This can't be undone. Sessions, and other runs (stage re-runs included), are kept.",
    items, confirm: "Delete " + many });
  if (!ok) return;
  const r = await api("POST", "/runs/delete", { run_ids: ids });
  await loadResultsLists();
  say($("#v-mmsg"), "Deleted " + (r.deleted === 1 ? "1 run" : r.deleted + " runs") + "."
    + (r.compacted ? "" : " The disk space comes back the next time the program starts (a run was in progress)."));
}
