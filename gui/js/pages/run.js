// Running: the Run panel (the Run page's `top` in layout.js), the watched run job, and a job view shared with the Developer
// page's stage re-runs.

import { api, pollJob } from "../core/api.js";
import { $, button, el, row, say } from "../core/dom.js";
import { fmtTime } from "../core/format.js";
import { deck } from "../core/state.js";
import { loadForecastFits } from "../sections/s02_forecast_models.js";
import { paintErrors } from "./check.js";
import { loadJobs } from "./developer.js";
import { loadResultsLists, viz } from "./results.js";
import { paintAppBar, save, sb, srv } from "./sessions.js";

export let runJob = null;  // the run job being watched (its latest view)

export const JOB_STATE = { queued: "Queued", running: "Running", completed: "Done", failed: "Failed", lost: "Lost track of the job" };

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
  const head = el("div", "sec-head");
  head.append(el("h3", null, "Run"), el("span", "eyebrow", "on this computer · one job at a time"));
  const go = el("button", "btn", "Run this session"); go.type = "button"; go.id = "run-go";
  go.addEventListener("click", startRun);
  const show = button("Show its results", () => showRunResults(runJob && runJob.run_id), "ghost"); show.id = "run-show"; show.hidden = true;
  const count = el("p", "hint"); count.id = "run-count";
  const status = el("p", "status-line"); status.id = "run-status"; status.setAttribute("role", "status");
  const log = el("pre", "log"); log.id = "run-log"; log.hidden = true;
  box.append(head,
    el("p", "hint", "Saves the inputs first if they've changed (a new revision of the open session, or a new session), then runs that saved revision. With auto-update on (Settings), out-of-date forecast data is downloaded first. Everything the run produces lands in workspace/condobuy.sqlite and shows on the Results page. The log below is the run's developer log."),
    count, row(go, show), status, log);
}

// What the open inputs will run: one buy scenario per sweep combination + one rent case per (horizon, state).
function runCounts() {
  const s = deck.scenario;
  if (!s) return null;
  const buy = [s.alternatives, s.horizon_years, s.residency_state, s.purchase_price, s.family_loan_repaid_at_sale, s.rental_manager, s.personal_use_plan]
    .reduce((n, v) => n * v.length, 1);
  return { buy, rent: s.horizon_years.length * s.residency_state.length };
}

export function paintJob() {
  const go = $("#run-go");
  if (!go) return;
  const c = runCounts();
  $("#run-count").textContent = c ? "These inputs run " + c.buy + " buy scenario" + (c.buy === 1 ? "" : "s") + " + " + c.rent + " rent case" + (c.rent === 1 ? "" : "s")
    + " (each buy scenario takes about the same time; the sweeps are on the Inputs page, section 1)." : "";
  const busy = !!runJob && (runJob.status === "queued" || runJob.status === "running");
  go.disabled = busy;
  $("#run-show").hidden = !(runJob && runJob.status === "completed" && runJob.run_id);
  paintJobView(runJob, $("#run-status"), $("#run-log"), "");
}

export async function startRun() {
  const status = $("#run-status");
  const n = srv.errors.length;
  if (n) { say(status, "Fix the " + n + " failing input" + (n === 1 ? "" : "s") + " first (the tabs with a red count list them).", true); return; }
  try {
    if (!srv.session || srv.dirty) {
      if (!sb.note.value.trim()) sb.note.value = "saved for a run";
      await save(false);
    }
    const job = await api("POST", "/runs", { session_id: srv.session.session_id, revision: srv.session.revision });
    watchRun(job);
  } catch (e) {
    if (e.detail && e.detail.errors) { srv.errors = e.detail.errors; paintErrors(); paintAppBar(); }
    say($("#run-status"), e.message, true);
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
  const live = (await api("GET", "/jobs")).jobs.find((j) => j.kind === "run" && (j.status === "queued" || j.status === "running"));
  if (live) watchRun(live);
}

export function showRunResults(runId) {
  if (runId) viz.runId = runId;
  location.hash = "#/results";
  loadResultsLists().catch((e) => say($("#v-msg"), e.message, true));
}
