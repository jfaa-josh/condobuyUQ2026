// The Developer page: re-run ONE stage from a saved run (every stage runs from saved upstream data: constraint T),
// the server's background jobs, the inputs as JSON, and the API's own docs.

import { api, enc, pollJob } from "../core/api.js";
import { $, button, el, labelled, row, table, td } from "../core/dom.js";
import { fmtTime } from "../core/format.js";
import { loadResultsLists, runLabel, vact, viz } from "./results.js";
import { paintJobView } from "./run.js";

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
  host.append(rerun, jobs, more);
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
