// The Developer page: re-run ONE stage from a saved run (every stage runs from saved upstream data: constraint T),
// save the current inputs as a shipped example or as the default inputs (the ONLY place those tracked files are
// written, each behind a typed confirmation), the server's background jobs, the inputs as JSON, the API's docs.

import { api, enc, pollJob } from "../core/api.js";
import { $, button, el, labelled, row, say, table, td } from "../core/dom.js";
import { fmtTime } from "../core/format.js";
import { deck } from "../core/state.js";
import { loadResultsLists, runLabel, vact, viz } from "./results.js";
import { paintJobView } from "./run.js";
import { loadExampleList, srv } from "./sessions.js";

export const dev = { runId: null, run: null, stage: null, caseKey: null, job: null };

export function renderDeveloper(host) {
  const runSel = el("select"); runSel.id = "d-run";
  runSel.addEventListener("change", () => vact(() => selectDevRun(runSel.value)));
  const stageSel = el("select"); stageSel.id = "d-stage";
  stageSel.addEventListener("change", () => { dev.stage = stageSel.value; paintDevPanel(); });
  const caseSel = el("select"); caseSel.id = "d-case";
  caseSel.addEventListener("change", () => { dev.caseKey = caseSel.value; });
  const go = button("Re-run this stage", () => vact(startRerun)); go.id = "d-go";
  const status = el("p", "status-line"); status.id = "d-status";
  const log = el("pre", "log"); log.id = "d-log"; log.hidden = true;
  const f1 = el("div", "fields"); f1.append(labelled("From run", runSel, true));
  const f2 = el("div", "fields"); f2.append(labelled("Stage", stageSel), labelled("Case", caseSel));
  const rerun = el("div", "panel");
  rerun.append(el("div", "group-title", "Re-run one stage"),
    el("p", "hint", "Runs ONE stage in a new run (kind “stage re-run”) from the chosen run's saved inputs, models and upstream results; that run is untouched. For checking a stage in isolation."),
    f1, f2, row(go), status, log);

  const jobs = el("div", "panel");
  const jobsBox = el("div"); jobsBox.id = "d-jobs";
  jobs.append(el("div", "group-title", "Background jobs (this server process)"), row(button("Refresh", () => vact(loadJobs), "ghost")), jobsBox);

  const more = el("div", "panel");
  const docs = el("a", null, "the API's interactive docs (/docs)"); docs.href = "/docs"; docs.target = "_blank"; docs.rel = "noopener";
  const p = el("p", "hint"); p.append("Every endpoint, with a form to try it: ", docs, ". The endpoints are also listed in src/condobuyuq2026/server.py's docstring.");
  const dbg = el("details", "sub"); const pre = el("pre", "log"); pre.id = "debug";
  dbg.append(el("summary", null, "The current inputs as JSON (what a save stores)"), pre);
  more.append(el("div", "group-title", "API and inputs"), p, dbg);
  host.append(rerun, renderPresets(), jobs, more);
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
    el("p", "hint", "The default inputs are what the GUI opens with: generic placeholders, plus section 13's real settings. Replacing them with real values defeats their purpose; use an example for that."),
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

// Fills the run picker from the Results page's run list; the first time, picks the newest completed run.
export async function paintDeveloper() {
  const runSel = $("#d-run");
  if (!runSel) return;
  runSel.textContent = "";
  const runs = viz.runs.filter((r) => r.status === "completed");
  if (!runs.length) runSel.append(new Option("no completed runs yet", ""));
  runs.forEach((r) => runSel.append(new Option(runLabel(r), r.run_id)));
  if (!runs.some((r) => r.run_id === dev.runId)) {
    const pick = runs.find((r) => r.kind === "scenario_run") || runs[0];
    await selectDevRun(pick ? pick.run_id : null);
    return;
  }
  runSel.value = dev.runId;
  paintDevPanel();
}

export async function selectDevRun(runId) {
  dev.runId = runId || null;
  dev.run = dev.runId ? await api("GET", "/runs/" + enc(dev.runId)) : null;
  const runSel = $("#d-run");
  if (runSel && dev.runId) runSel.value = dev.runId;
  paintDevPanel();
}

export function paintDevPanel() {
  const stageSel = $("#d-stage");
  if (!stageSel) return;
  stageSel.textContent = "";
  viz.stages.forEach((s) => {
    const o = new Option((s.scope === "build" ? "build" : s.case_kind) + " · " + s.name, s.scope + "|" + (s.case_kind || "") + "|" + s.name);
    o.title = s.description || ""; stageSel.append(o);
  });
  if (dev.stage && [...stageSel.options].some((o) => o.value === dev.stage)) stageSel.value = dev.stage;
  dev.stage = stageSel.value;
  const [scope, kind] = (dev.stage || "||").split("|");
  const caseSel = $("#d-case");
  caseSel.textContent = "";
  const keys = dev.run && scope === "case" ? dev.run.cases[kind] || [] : [];
  if (scope === "build") caseSel.append(new Option("— (a build stage: no case)", ""));
  else if (!keys.length) caseSel.append(new Option("no " + kind + " cases in this run", ""));
  keys.forEach((k) => caseSel.append(new Option(k, k)));
  if (dev.caseKey && keys.includes(dev.caseKey)) caseSel.value = dev.caseKey;
  dev.caseKey = caseSel.value;
  const busy = dev.job && (dev.job.status === "queued" || dev.job.status === "running");
  $("#d-go").disabled = !dev.run || !(scope === "build" || !!dev.caseKey) || busy;
  caseSel.disabled = scope === "build";
  paintJobView(dev.job, $("#d-status"), $("#d-log"), dev.run ? "" : "Pick a completed run.");
}

export async function startRerun() {
  const [scope, kind, name] = dev.stage.split("|");
  const body = scope === "build" ? { stage: name } : { stage: name, case_key: dev.caseKey, case_kind: kind };
  const job = await api("POST", "/runs/" + enc(dev.runId) + "/rerun", body);
  dev.job = job; paintDevPanel();
  const j = await pollJob(job.job_id, (v) => { dev.job = { ...dev.job, ...v }; paintDevPanel(); });
  if (j.status === "completed") await loadResultsLists();
  loadJobs().catch(() => {});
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
