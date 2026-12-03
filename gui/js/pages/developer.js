// The Developer page, mirroring the input sections (user, 2026-12-02): one panel per section, in the Inputs/Settings
// order, holding that section's developer tools -- its pipeline stages to re-run ONE at a time from a saved run (every
// stage runs from saved upstream data: constraint T; the stages' sections come from GET /api/stages), and for the
// forecast models, rebuilding each fit from fresh data. The variables themselves stay on the normal pages. Then the
// general tools: save the current inputs as a shipped example or as the default inputs (the ONLY place those tracked
// files are written, each behind a typed confirmation), the server's background jobs, the inputs as JSON, the API docs.

import { api, enc, pollJob } from "../core/api.js";
import { $, button, el, labelled, row, say, table, td } from "../core/dom.js";
import { fmtTime } from "../core/format.js";
import { deck } from "../core/state.js";
import { FORECAST, FORECAST_MODELS, fitStatus, forecastBusy, onForecastChange, updateForecast, updateNote } from "../sections/s02_forecast_models.js";
import { sectionOrder } from "../layout.js";
import { allSections } from "../sections/index.js";
import { loadResultsLists, runLabel, vact, viz } from "./results.js";
import { paintJobView } from "./run.js";
import { loadExampleList, srv } from "./sessions.js";

// The chosen run, each section's chosen stage and case ({section id: {stage, caseKey}}), and the re-run job being
// watched (with the section it was started from).
export const dev = { runId: null, run: null, picks: {}, job: null, jobSection: null };

export function renderDeveloper(host) {
  const order = sectionOrder(), sections = allSections().sort((a, b) => order.indexOf(a.id) - order.indexOf(b.id));
  const nav = el("nav", "nav"); nav.setAttribute("aria-label", "Developer sections");
  const ol = el("ol"); nav.append(ol);
  [...sections.map((sec) => [sec.id, sec.title]), ["general", "General tools"]].forEach(([id, title]) => {
    const li = el("li"), a = el("a"); a.href = "#/developer/dev-" + id; a.append(title); li.append(a); ol.append(li);
  });

  const runSel = el("select"); runSel.id = "d-run";
  runSel.addEventListener("change", () => vact(() => selectDevRun(runSel.value)));
  const f1 = el("div", "fields"); f1.append(labelled("Re-run stages from run", runSel, true));
  const top = el("div", "panel");
  top.append(f1, el("p", "hint", "A section's Re-run runs ONE stage in a new run (kind “stage re-run”) from this run's saved inputs, models and upstream results; this run is untouched. For checking a stage in isolation."));

  const list = el("div", "sections");
  sections.forEach((sec) => list.append(renderDevSection(sec)));
  const general = el("section", "deck-section"); general.id = "dev-general";
  const gh = el("div", "sec-head"), h = el("h2"); h.append("General tools"); gh.append(h);

  const jobs = el("div", "panel");
  const jobsBox = el("div"); jobsBox.id = "d-jobs";
  jobs.append(el("div", "group-title", "Background jobs (this server process)"), row(button("Refresh", () => vact(loadJobs), "ghost")), jobsBox);

  const more = el("div", "panel");
  const docs = el("a", null, "the API's interactive docs (/docs)"); docs.href = "/docs"; docs.target = "_blank"; docs.rel = "noopener";
  const p = el("p", "hint"); p.append("Every endpoint, with a form to try it: ", docs, ". The endpoints are also listed in src/condobuyuq2026/server.py's docstring.");
  const dbg = el("details", "sub"); const pre = el("pre", "log"); pre.id = "debug";
  dbg.append(el("summary", null, "The current inputs as JSON (what a save stores)"), pre);
  more.append(el("div", "group-title", "API and inputs"), p, dbg);
  general.append(gh, renderPresets(), jobs, more);
  list.append(general);
  host.append(nav, top, list);
}

// One input section's developer panel: its forecast-model tools (section 2 only), then its stages to re-run.
function renderDevSection(sec) {
  const s = el("section", "deck-section"); s.id = "dev-" + sec.id;
  const head = el("div", "sec-head"), h = el("h2");
  h.append(sec.title); head.append(h, el("code", "eyebrow", sec.id + " · README 5." + sec.n));
  s.append(head);
  if (sec.id === "forecast_models") s.append(renderForecastTools());
  const panel = el("div", "panel"); panel.dataset.devSection = sec.id;
  const stageSel = el("select"); stageSel.id = "d-stage-" + sec.id;
  stageSel.addEventListener("change", () => { pick(sec.id).stage = stageSel.value; paintDevSection(sec.id); });
  const caseSel = el("select"); caseSel.id = "d-case-" + sec.id;
  caseSel.addEventListener("change", () => { pick(sec.id).caseKey = caseSel.value; });
  const go = button("Re-run this stage", () => vact(() => startRerun(sec.id))); go.id = "d-go-" + sec.id;
  const status = el("p", "status-line"); status.id = "d-status-" + sec.id;
  const log = el("pre", "log"); log.id = "d-log-" + sec.id; log.hidden = true;
  const none = el("p", "hint", "No pipeline stage belongs to this section."); none.id = "d-none-" + sec.id; none.hidden = true;
  const f = el("div", "fields"); f.append(labelled("Stage", stageSel), labelled("Case", caseSel));
  const tools = el("div"); tools.id = "d-tools-" + sec.id; tools.style.display = "grid"; tools.style.gap = "18px";
  tools.append(f, row(go), status, log);
  panel.append(el("div", "group-title", "Re-run one stage"), none, tools);
  s.append(panel);
  return s;
}

const pick = (id) => (dev.picks[id] ||= { stage: null, caseKey: null });

// Section 2's tools: rebuild each founding fit from fresh data now (stale or not): its build script, a live download.
function renderForecastTools() {
  const panel = el("div", "panel");
  const rows = el("div", "models");
  const log = el("pre", "log"); log.hidden = true;
  const paints = FORECAST_MODELS.map((m) => {
    const card = el("div", "model");
    const status = el("div", "fm-status");
    const script = el("code", "f-key");
    const go = button("Rebuild now", () => updateForecast(m.key).catch((e) => { FORECAST.last[m.key] = { status: "failed", error: e.message }; })) ;
    const note = el("p", "status-line");
    card.append(el("div", "lbl", m.label), script, status, go, note);
    rows.append(card);
    return () => {
      const p = FORECAST.processes[m.key] || {};
      script.textContent = (p.script || "") + " → " + (p.standard_fit || "");
      const st = fitStatus(m.key, p.standard_fit);
      status.textContent = "";
      status.append(el("span", "pill " + st.cls, st.text));
      if (st.detail) status.append(el("span", "hint", st.detail));
      go.disabled = forecastBusy();
      const n = updateNote(m.key);
      note.textContent = n.text; note.style.color = n.bad ? "var(--bad)" : ""; note.hidden = !n.text;
    };
  });
  const paint = () => {
    paints.forEach((fn) => fn());
    const on = (x) => !!x && (x.status === "queued" || x.status === "running");
    const j = on(FORECAST.auto.job) || !FORECAST.job ? FORECAST.auto.job : FORECAST.job;  // the job in progress, else the manual one
    log.hidden = !(j && j.log);
    if (j && j.log) { log.textContent = j.log.split("\n").slice(-60).join("\n"); log.scrollTop = log.scrollHeight; }
  };
  onForecastChange(paint);
  panel.append(el("div", "group-title", "Rebuild the founding fits"),
    el("p", "hint", "Runs the model's run/manual build script now, whether or not its data is out of date: downloads the whole series again from its public source (internet needed) and refits it in place. Runs that already used the old fit keep their own copy."),
    rows, log);
  paint();
  return panel;
}

// Fills the run picker from the Results page's run list; the first time, picks the newest completed run.
export async function paintDeveloper() {
  const runSel = $("#d-run");
  if (!runSel) return;
  runSel.textContent = "";
  const runs = viz.runs.filter((r) => r.status === "completed");
  if (!runs.length) runSel.append(new Option("no completed runs yet", ""));
  runs.forEach((r) => runSel.append(new Option(runLabel(r), r.run_id)));
  if (!runs.some((r) => r.run_id === dev.runId)) {
    const first = runs.find((r) => r.kind === "scenario_run") || runs[0];
    await selectDevRun(first ? first.run_id : null);
    return;
  }
  runSel.value = dev.runId;
  paintDevPanels();
}

export async function selectDevRun(runId) {
  dev.runId = runId || null;
  dev.run = dev.runId ? await api("GET", "/runs/" + enc(dev.runId)) : null;
  const runSel = $("#d-run");
  if (runSel && dev.runId) runSel.value = dev.runId;
  paintDevPanels();
}

export function paintDevPanels() {
  document.querySelectorAll("[data-dev-section]").forEach((p) => paintDevSection(p.dataset.devSection));
}

// One section's stage picker, case picker, button and job view.
function paintDevSection(id) {
  const stageSel = $("#d-stage-" + id);
  if (!stageSel) return;
  const mine = viz.stages.filter((s) => s.section === id);
  $("#d-none-" + id).hidden = mine.length > 0;
  $("#d-tools-" + id).hidden = mine.length === 0;
  if (!mine.length) return;
  const p = pick(id);
  stageSel.textContent = "";
  mine.forEach((s) => {
    const o = new Option((s.scope === "build" ? "build" : s.case_kind) + " · " + s.name + (s.description ? " — " + s.description : ""), s.scope + "|" + (s.case_kind || "") + "|" + s.name);
    o.title = s.description || ""; stageSel.append(o);
  });
  if (p.stage && [...stageSel.options].some((o) => o.value === p.stage)) stageSel.value = p.stage;
  p.stage = stageSel.value;
  const [scope, kind] = (p.stage || "||").split("|");
  const caseSel = $("#d-case-" + id);
  caseSel.textContent = "";
  const keys = dev.run && scope === "case" ? dev.run.cases[kind] || [] : [];
  if (scope === "build") caseSel.append(new Option("— (a build stage: no case)", ""));
  else if (!keys.length) caseSel.append(new Option("no " + kind + " cases in this run", ""));
  keys.forEach((k) => caseSel.append(new Option(k, k)));
  if (p.caseKey && keys.includes(p.caseKey)) caseSel.value = p.caseKey;
  p.caseKey = caseSel.value;
  const busy = dev.job && (dev.job.status === "queued" || dev.job.status === "running");
  $("#d-go-" + id).disabled = !dev.run || !(scope === "build" || !!p.caseKey) || busy;
  caseSel.disabled = scope === "build";
  paintJobView(dev.jobSection === id ? dev.job : null, $("#d-status-" + id), $("#d-log-" + id), dev.run ? "" : "Pick a completed run at the top of the page.");
}

export async function startRerun(id) {
  const p = pick(id);
  const [scope, kind, name] = p.stage.split("|");
  const body = scope === "build" ? { stage: name } : { stage: name, case_key: p.caseKey, case_kind: kind };
  const job = await api("POST", "/runs/" + enc(dev.runId) + "/rerun", body);
  dev.job = job; dev.jobSection = id; paintDevPanels();
  const j = await pollJob(job.job_id, (v) => { dev.job = { ...dev.job, ...v }; paintDevPanels(); });
  if (j.status === "completed") await loadResultsLists();
  loadJobs().catch(() => {});
}

// --- Examples & default inputs (tracked files in the repository) -------------------------------------------------
function textBox(id, placeholder) {
  const i = el("input"); i.type = "text"; i.id = id; i.placeholder = placeholder; return i;
}

function renderPresets() {
  const panel = el("div", "panel");
  const newId = textBox("d-ex-id", "e.g. denver_loft (lowercase letters, digits, _)");
  const newName = textBox("d-ex-name", "e.g. Example: loft in Denver, CO");
  const newDesc = textBox("d-ex-desc", "one or two sentences");
  const upSel = el("select"); upSel.id = "d-ex-update";
  const upConfirm = textBox("d-ex-confirm", "type the example's id to confirm");
  const defConfirm = textBox("d-def-confirm", "type default to confirm");
  const msg = el("p", "status-line"); msg.id = "d-preset-msg"; msg.setAttribute("role", "status");
  const f1 = el("div", "fields"); f1.append(labelled("New example id", newId), labelled("Name", newName), labelled("Description", newDesc, true));
  const f2 = el("div", "fields"); f2.append(labelled("Example", upSel), labelled("Confirm", upConfirm));
  const f3 = el("div", "fields"); f3.append(labelled("Confirm", defConfirm));
  panel.append(el("div", "group-title", "Examples & default inputs"),
    el("p", "hint", "Examples and the default inputs ship with the program as tracked files (src/condobuyuq2026/examples/ and defaults/): commit them with git after changing them. The normal pages can't write them; these do, from the inputs currently open."),
    el("div", "group-title", "Save the current inputs as a NEW example"), f1,
    row(button("Save as a new example", () => presetAct(createExample))),
    el("div", "group-title", "Update an existing example"),
    el("p", "hint", "Overwrites the example's inputs and input files with the current ones; its notes (where its values came from) are kept."),
    f2, row(button("Update this example", () => presetAct(updateExample), "danger")),
    el("div", "group-title", "Replace the default inputs"),
    el("p", "hint", "The default inputs are what the GUI opens with: generic placeholders, plus the real run settings. Replacing them with real values defeats their purpose; use an example for that."),
    f3, row(button("Replace the default inputs", () => presetAct(updateDefaults), "danger")), msg);
  return panel;
}

export function paintPresets() {
  const sel = $("#d-ex-update");
  if (!sel) return;
  const keep = sel.value;
  sel.textContent = "";
  if (!srv.examples.length) sel.append(new Option("no examples", ""));
  srv.examples.forEach((x) => sel.append(new Option(x.name + " · " + x.example_id, x.example_id)));
  if (srv.examples.some((x) => x.example_id === keep)) sel.value = keep;
}

async function presetAct(fn) {
  say($("#d-preset-msg"), "");
  try { await fn(); } catch (e) { say($("#d-preset-msg"), e.message, true); }
}

// Where the input files come from: the open session's revision, else the open example, plus anything attached.
function fileSource() {
  const body = {};
  if (srv.session) { body.files_from_session = srv.session.session_id; body.files_from_revision = srv.session.revision; }
  else if (srv.example) body.files_from_example = srv.example.example_id;
  if (Object.keys(srv.pendingFiles).length) body.files = srv.pendingFiles;
  return body;
}

async function createExample() {
  const id = $("#d-ex-id").value.trim();
  const r = await api("POST", "/examples", { example_id: id, name: $("#d-ex-name").value.trim(), description: $("#d-ex-desc").value.trim(), inputs: deck, ...fileSource() });
  await loadExampleList();
  say($("#d-preset-msg"), "Saved example " + r.example_id + " (" + r.path + "). It's a tracked file: commit it with git.");
}

async function updateExample() {
  const id = $("#d-ex-update").value;
  if (!id) throw new Error("Choose an example.");
  const confirmText = $("#d-ex-confirm").value.trim();
  if (confirmText !== id) throw new Error("Type the example's id (" + id + ") in Confirm to overwrite it.");
  const r = await api("PUT", "/examples/" + enc(id), { confirm: confirmText, inputs: deck, ...fileSource() });
  $("#d-ex-confirm").value = "";
  await loadExampleList();
  say($("#d-preset-msg"), "Updated example " + r.example_id + ". It's a tracked file: commit it with git.");
}

async function updateDefaults() {
  const confirmText = $("#d-def-confirm").value.trim();
  if (confirmText !== "default") throw new Error("Type default in Confirm to replace the default inputs.");
  await api("PUT", "/defaults", { confirm: confirmText, inputs: deck });
  $("#d-def-confirm").value = "";
  say($("#d-preset-msg"), "Replaced the default inputs (src/condobuyuq2026/defaults/default_inputs.yaml). It's a tracked file: commit it with git.");
}

export async function loadJobs() {
  const box = $("#d-jobs");
  if (!box) return;
  const jobs = (await api("GET", "/jobs")).jobs;
  box.textContent = "";
  if (!jobs.length) { box.append(el("p", "hint", "No jobs since the server started.")); return; }
  box.append(table([["Started"], ["Kind"], ["What"], ["Status"], ["Run"]],
    jobs.map((j) => { const tr = el("tr"); tr.append(td(fmtTime(j.created)), td(j.kind), td(j.label), td(j.status + (j.error ? ": " + j.error : "")), td(j.run_id || "—", "dim")); return tr; })));
}
