// Running: the Run panel (the Run page's `top` in layout.js), the Run button and progress in the app bar, the watched
// run job, and a job view shared with the Developer page's stage re-runs.

import { api, pollJob } from "../core/api.js";
import { $, button, el, row, say } from "../core/dom.js";
import { fmtTime } from "../core/format.js";
import { deck } from "../core/state.js";
import { loadForecastFits } from "../sections/s02_forecast_models.js";
import { blocksRun, countProblems, goToNextProblem, paintErrors, problemWords } from "./check.js";
import { loadJobs } from "./developer.js";
import { loadResultsLists, viz } from "./results.js";
import { ab, save, sb, srv } from "./sessions.js";

export let runJob = null;  // the run job being watched (its latest view)
let seen = null;           // the finished job whose outcome was looked at: the app bar stops showing it
let starting = false;

export const JOB_STATE = { queued: "Waiting", running: "Running", completed: "Done", failed: "Failed", lost: "Lost track of the job" };
const isBusy = (j) => !!j && (j.status === "queued" || j.status === "running");

export function paintJobView(j, status, log, idle) {
  if (!status) return;
  if (!j) { say(status, idle || ""); log.hidden = true; return; }
  say(status, JOB_STATE[j.status] + ": " + (j.label || "") + (j.run_id ? " → run " + j.run_id : "")
    + (j.status === "running" && j.created ? " · started " + fmtTime(j.created).slice(11) : "") + (j.error ? " · " + j.error : ""),
    j.status === "failed" || j.status === "lost");
  log.hidden = !j.log;
  log.textContent = (j.log || "").split("\n").slice(-80).join("\n");
  log.scrollTop = log.scrollHeight;
}

export function renderRunControls(box) {
  const go = el("button", "btn", "Run"); go.type = "button"; go.id = "run-go";
  go.addEventListener("click", startRun);
  const show = button("Show the results", () => showRunResults(runJob && runJob.run_id), "ghost"); show.id = "run-show"; show.hidden = true;
  const fix = button("Show me", goToNextProblem, "ghost"); fix.id = "run-fix"; fix.hidden = true;
  const count = el("p", "run-count"); count.id = "run-count";
  const blocked = el("p", "status-line"); blocked.id = "run-blocked";
  const msg = el("p", "status-line"); msg.id = "run-msg"; msg.setAttribute("role", "alert");
  const status = el("p", "status-line"); status.id = "run-status"; status.setAttribute("role", "status");
  const d = el("details", "sub"), log = el("pre", "log"); log.id = "run-log"; d.id = "run-log-box"; d.hidden = true;
  d.append(el("summary", null, "Show the log"), log);
  const bar = row(blocked, fix); bar.id = "run-blocked-row";
  box.append(count, row(go, show), bar, msg, status, d,
    el("p", "hint", "Changed inputs are saved first, as a new revision. With automatic updates on (Settings), out-of-date forecasts are downloaded first."));
}

// What the open inputs will run: one buy scenario per sweep combination + one rent case per (horizon, state).
function runCounts() {
  const s = deck.scenario;
  if (!s) return null;
  const buy = [s.alternatives, s.horizon_years, s.residency_state, s.purchase_price, s.family_loan_repaid_at_sale, s.rental_manager, s.personal_use_plan]
    .reduce((n, v) => n * v.length, 1);
  return { buy, rent: s.horizon_years.length * s.residency_state.length };
}

function elapsed(j) {
  const s = Math.max(0, Math.round((Date.now() - new Date(j.created)) / 1000));
  return Number.isFinite(s) ? Math.floor(s / 60) + ":" + String(s % 60).padStart(2, "0") : "";
}

export function paintJob() {
  const go = $("#run-go");
  if (!go) return;
  const c = runCounts(), busy = isBusy(runJob), blocked = blocksRun();
  $("#run-count").textContent = !c ? "" : c.buy ? "This works out " + c.buy + (c.buy === 1 ? " way" : " ways") + " of buying, against " + c.rent + (c.rent === 1 ? " way" : " ways") + " of renting. Change these under What to compare."
    : "Nothing to run yet.";
  go.disabled = busy || blocked || starting || !srv.checked;
  go.textContent = busy ? "Running…" : "Run";
  $("#run-blocked").textContent = blocked ? "Before it can run: " + problemWords(countProblems()) + "." : "";
  $("#run-blocked-row").hidden = !blocked;
  $("#run-fix").hidden = !blocked;
  $("#run-show").hidden = !(runJob && runJob.status === "completed" && runJob.run_id);
  paintJobView(runJob, $("#run-status"), $("#run-log"), "");
  if (busy && runJob.status === "running") $("#run-status").textContent += " · " + elapsed(runJob);
  $("#run-log-box").hidden = !(runJob && runJob.log);
  paintBarJob(busy, blocked);
}

// The app bar's Run button and progress.
function paintBarJob(busy, blocked) {
  if (!ab.run) return;
  ab.run.disabled = busy || blocked || starting || !srv.checked;
  ab.run.title = busy ? "A run is in progress" : blocked ? "Some inputs need attention first" : "Save any changes and run these inputs";
  const j = runJob, over = j && !busy && seen !== j.job_id;
  ab.job.hidden = !(busy || over);
  if (!j) return;
  const bad = j.status === "failed" || j.status === "lost";
  ab.job.className = "pill " + (busy ? "neutral" : bad ? "bad" : "ok");
  ab.job.textContent = busy ? (j.status === "queued" ? "Waiting to run…" : "Running " + elapsed(j)) : bad ? "Run failed · see why" : "Run done · see results";
}

export function openJob(ev) {
  ev.preventDefault();
  if (!runJob) return;
  if (!isBusy(runJob)) seen = runJob.job_id;
  if (runJob.status === "completed" && runJob.run_id) showRunResults(runJob.run_id);
  else location.hash = "#/run";
  paintJob();
}

export async function startRun() {
  if (blocksRun()) { goToNextProblem(); return; }
  if (isBusy(runJob) || starting) return;
  starting = true; say($("#run-msg"), ""); paintJob();
  try {
    if (!srv.session || srv.dirty) {
      if (!sb.note.value.trim()) sb.note.value = "saved for a run";
      await save(false);
    }
    const job = await api("POST", "/runs", { session_id: srv.session.session_id, revision: srv.session.revision });
    watchRun(job);
  } catch (e) {
    if (e.detail && e.detail.errors) { srv.errors = e.detail.errors.map((x) => ({ ...x, preflight: true })); paintErrors(); }
    say($("#run-msg"), "The run didn't start: " + e.message, true);
    location.hash = "#/run";
  } finally {
    starting = false; paintJob();
  }
}

export async function watchRun(job) {
  runJob = job; paintJob();
  const j = await pollJob(job.job_id, (v) => { runJob = { ...runJob, ...v }; paintJob(); });
  if (j.status === "completed") { viz.runId = j.run_id; await loadResultsLists().catch((e) => say($("#v-msg"), e.message, true)); }
  loadForecastFits().catch(() => {});  // the run may have updated the forecast data (auto-update, Settings)
  loadJobs().catch(() => {});
}

// A reload while a run is going: watch it again.
export async function resumeJob() {
  const live = (await api("GET", "/jobs")).jobs.find((j) => j.kind === "run" && isBusy(j));
  if (live) watchRun(live);
}

export function showRunResults(runId) {
  if (runId) viz.runId = runId;
  if (runJob && !isBusy(runJob)) seen = runJob.job_id;
  location.hash = "#/results";
  paintJob();
  loadResultsLists().catch((e) => say($("#v-msg"), e.message, true));
}
