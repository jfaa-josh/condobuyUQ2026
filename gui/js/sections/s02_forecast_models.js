// Section 2, forecast models: which saved fit each founding process uses, how current its data is, and updating it.
// This file is the section's plug-in unit: its schema (`section02()`, rendered by pages/inputs.js), its own
// editors and its derived preview. sections/index.js lists the sections in order. The fits' status and the update
// job live here too (FORECAST), shared with the Developer page's forecast-model tools.

import { api, enc, pollJob } from "../core/api.js";
import { button, el } from "../core/dom.js";
import { changed, deck } from "../core/state.js";

export function section02() {
  return {
    n: 2, id: "forecast_models", title: "Forecast models",
    intro: "Three forecasts, each fitted to decades of real data, drive every uncertain number in a run. Normally you only check here that they're up to date.",
    more: "Each forecast is a yearly growth rate that wanders around its long-run average (a monthly AR(1) path). New data comes out every month; home prices arrive about three months late. With automatic updates on (Settings; on by default) the program downloads newer data when it starts. Otherwise use Update now, which needs the internet. Every run also checks each forecast against its own history: see Model checks on the Results page.",
    custom: renderForecastModels
  };
}

export const FORECAST_MODELS = [
  { key: "general", label: "General inflation", src: "BLS CPI-U, all items, NSA" },
  { key: "home_price", label: "Home prices", src: "S&P/Case-Shiller Denver-Metro HPI, NSA (FRED)" },
  { key: "market", label: "Stock market", src: "S&P 500 price return, ^GSPC (Yahoo Finance)" }
];

// The fits in the workspace and how current they are (GET /api/forecast-fits, loaded at boot by app.js): each process's
// standard fit, expected month and last update attempt; the automatic update (server start, the setting switched on)
// and the manual update job being watched; the last manual update's outcome per model.
export const FORECAST = { fits: [], data: {}, processes: {}, auto: { enabled: false, models: [], job: null }, job: null, last: {} };
export function setForecastFits(r) {
  FORECAST.fits = r.fits || []; FORECAST.data = r.data || {}; FORECAST.processes = r.processes || {};
  FORECAST.auto = r.auto || { enabled: false, models: [], job: null };
  watchAuto();
}
export async function loadForecastFits() { setForecastFits(await api("GET", "/forecast-fits")); paintForecast(); }

const cardPainters = [];  // this section's cards (rebuilt with the sections)
const listeners = [];  // other views of the fits: the Developer page's forecast tools
export function onForecastChange(fn) { listeners.push(fn); }
export function paintForecast() { cardPainters.forEach((fn) => fn()); listeners.forEach((fn) => fn()); }

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
export const fmtMonth = (ym) => { const [y, m] = String(ym).split("-"); return MONTHS[+m - 1] + " " + y; };
const fmtWhen = (iso) => { const d = new Date(iso); return isNaN(d) ? String(iso) : d.toLocaleString([], { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" }); };
const active = (j) => !!j && (j.status === "queued" || j.status === "running");

// The automatic update is running (or queued) for model `key`.
export const autoActive = (key) => active(FORECAST.auto.job) && FORECAST.auto.models.includes(key);
// Any update (manual or automatic) is queued or running: the update buttons wait.
export const forecastBusy = () => active(FORECAST.job) || active(FORECAST.auto.job);

// The standard fit was checked recently and the source hasn't published the expected month yet: an automatic update
// won't retry until retry_after, and a manual one would almost surely find nothing new either.
function waiting(key) {
  const p = FORECAST.processes[key] || {}, u = p.last_update;
  return !!u && u.result !== "failed" && !!p.retry_after && new Date(p.retry_after) > new Date();
}

// How current fit `fit` is for process `key`: {cls (pill class), text, detail, stale}.
export function fitStatus(key, fit) {
  if (!fit) return { cls: "neutral", text: "no forecast chosen", detail: "", stale: false };
  if (!FORECAST.fits.includes(fit)) return { cls: "bad", text: "not in the workspace", detail: "", stale: true };
  const d = FORECAST.data[fit], p = FORECAST.processes[key];
  if (!d) return { cls: "bad", text: "no data file", detail: "", stale: true };
  const stale = !!p && d.last < p.expected;
  const months = "Data " + fmtMonth(d.first) + " – " + fmtMonth(d.last);
  if (stale && fit === p.standard_fit && waiting(key))
    return { cls: "neutral", text: "waiting for new data", stale, waiting: true,
      detail: months + " · checked " + fmtWhen(p.last_update.attempted) + ": " + fmtMonth(p.expected) + " isn't published yet" };
  return { cls: stale ? "warn" : "ok", text: stale ? "out of date" : "up to date", stale,
    detail: months + (stale ? " · newer data should be out (through " + fmtMonth(p.expected) + ")" : "") };
}

// A line about model `key`'s updates: one in progress, the last manual one this page load, or a failed attempt.
export function updateNote(key) {
  const j = FORECAST.job, p = FORECAST.processes[key] || {}, u = p.last_update;
  if (j && j.key === key && active(j))
    return { text: j.status === "queued" ? "Update queued (waits for the job in progress)…" : "Downloading the newest data and refitting…", bad: false };
  if (autoActive(key))
    return { text: FORECAST.auto.job.status === "queued" ? "Automatic update queued…" : "Updating automatically: downloading the newest data and refitting…", bad: false };
  const last = FORECAST.last[key];
  if (last && last.status !== "completed")
    return { text: "The update failed: " + (last.error || last.status) + ". The saved fit is unchanged.", bad: true };
  if (last) return { text: u && u.result === "no newer data" ? "Checked: no newer data is published yet." : "Updated.", bad: false };
  if (u && u.result === "failed" && FORECAST.data[p.standard_fit] && FORECAST.data[p.standard_fit].last < p.expected)
    return { text: "The last update (" + fmtWhen(u.attempted) + ") failed: " + (u.error || "unknown error") + ". The saved fit is unchanged."
      + (FORECAST.auto.enabled && p.retry_after ? " It will try again automatically after " + fmtWhen(p.retry_after) + "." : ""), bad: true };
  return { text: "", bad: false };
}

// Watches the automatic update job (started by the server; see setForecastFits), repainting as it goes.
let watching = null;
function watchAuto() {
  const j = FORECAST.auto.job;
  if (!active(j) || watching === j.job_id) return;
  watching = j.job_id;
  pollJob(j.job_id, (v) => { FORECAST.auto.job = { ...FORECAST.auto.job, ...v }; paintForecast(); })
    .then(() => { watching = null; return loadForecastFits(); })
    .catch(() => { watching = null; });
}

// Downloads fresh data for model `key` and refits it (a background job: POST /api/forecast-models/{key}/update).
export async function updateForecast(key) {
  if (forecastBusy()) return null;
  const job = await api("POST", "/forecast-models/" + enc(key) + "/update");
  FORECAST.job = { ...job, key }; delete FORECAST.last[key]; paintForecast();
  const j = await pollJob(job.job_id, (v) => { FORECAST.job = { ...FORECAST.job, ...v }; paintForecast(); });
  FORECAST.last[key] = j;
  await loadForecastFits().catch(() => paintForecast());
  return j;
}

export function renderForecastModels(panel) {
  cardPainters.length = 0;
  const grid = el("div", "models");
  FORECAST_MODELS.forEach((m) => {
    const card = el("div", "model");
    card.dataset.paths = JSON.stringify(["forecast_models." + m.key, "forecast_models." + m.key + ".model_name"]);
    const id = "fm-" + m.key;
    const top = el("div", "f-top");
    const lab = el("label", "lbl", m.label); lab.htmlFor = id;
    top.append(lab, el("span", "kind fitted", "from data"));
    const s = el("select"); s.id = id;
    s.addEventListener("change", () => { deck.forecast_models[m.key] = s.value; changed(); paintCard(); });
    const status = el("div", "fm-status");
    const go = button("Update now", async () => {
      const j = await updateForecast(m.key).catch((e) => { FORECAST.last[m.key] = { status: "failed", error: e.message }; paintForecast(); return null; });
      // A first download into an empty picker: choose the fit just built (an input change, like picking it).
      const standard = (FORECAST.processes[m.key] || {}).standard_fit;
      if (j && j.status === "completed" && !deck.forecast_models[m.key] && FORECAST.fits.includes(standard)) {
        deck.forecast_models[m.key] = standard; changed(); paintCard();
      }
    });
    const note = el("p", "status-line");
    card.append(top, el("code", "f-key tech", "forecast_models." + m.key + ".model_name"), s, status, go, note, el("p", "hint", m.src));
    grid.append(card);

    function paintCard() {
      const current = deck.forecast_models[m.key] || "";
      const fits = !current || FORECAST.fits.includes(current) ? FORECAST.fits : [current, ...FORECAST.fits];
      s.textContent = "";
      if (!current) s.append(new Option("— choose a forecast —", ""));
      fits.forEach((f) => s.append(new Option(f + (FORECAST.fits.includes(f) ? "" : " (not in the workspace)"), f)));
      s.value = current; s.title = current;
      const st = fitStatus(m.key, current);
      status.textContent = "";
      status.append(el("span", "pill " + st.cls, st.text));
      if (st.detail) status.append(el("span", "hint", st.detail));
      const standard = (FORECAST.processes[m.key] || {}).standard_fit;
      // Update rebuilds the standard fit: offered when that's the one chosen (or none is) and it's behind (unless it
      // was just checked and the source hasn't published yet), and always when the standard fit isn't in the
      // workspace yet (a fresh install: "Download and fit"). Hidden while the automatic update is on it.
      const mine = !current || current === standard;
      const missing = !!standard && !FORECAST.fits.includes(standard);
      go.textContent = missing ? "Download and fit" : "Update now";
      const mineRunning = active(FORECAST.job) && FORECAST.job.key === m.key;
      go.hidden = autoActive(m.key) || (!(st.stale && mine && !st.waiting) && !missing && !mineRunning);
      go.disabled = forecastBusy();
      const n = updateNote(m.key);
      note.textContent = n.text || (!mine && st.stale ? "Update now only rebuilds " + standard + "; choose it to get the newest data."
        : !current && !missing ? "Choose " + standard + " above." : "");
      note.style.color = n.bad ? "var(--bad)" : "";
      note.hidden = !note.textContent;
    }
    cardPainters.push(paintCard);
    paintCard();
  });
  panel.append(grid);
  panel.append(el("p", "hint tech", "The picker lists the fits saved in workspace/models/."));
}
