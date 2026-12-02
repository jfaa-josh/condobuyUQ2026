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
    intro: "The three founding processes. Each one is fitted from real data as an annualized growth rate on a monthly AR(1) path. These are ground truth: nothing else in the deck feeds back into them. New data comes out every month (Case-Shiller home prices about three months late): each box shows the months its fit was built from, and Update now downloads the newest data and refits it (internet needed). The Settings page can do this automatically at the start of each run. Every run also checks each model against its own data (the forecast_fit_check and forecast_horizon_check plots); the coverage tolerance is on the Settings page.",
    custom: renderForecastModels
  };
}

export const FORECAST_MODELS = [
  { key: "general", label: "General inflation", src: "BLS CPI-U, all items, NSA" },
  { key: "home_price", label: "Home price", src: "S&P/Case-Shiller Denver-Metro HPI, NSA (FRED)" },
  { key: "market", label: "Market", src: "S&P 500 price return, ^GSPC (Yahoo Finance)" }
];

// The fits in the workspace and how current they are (GET /api/forecast-fits, loaded at boot by app.js), the update
// job being watched, and the last update's outcome per model.
export const FORECAST = { fits: [], data: {}, processes: {}, job: null, last: {} };
export function setForecastFits(r) { FORECAST.fits = r.fits || []; FORECAST.data = r.data || {}; FORECAST.processes = r.processes || {}; }
export async function loadForecastFits() { setForecastFits(await api("GET", "/forecast-fits")); paintForecast(); }

const cardPainters = [];  // this section's cards (rebuilt with the sections)
const listeners = [];  // other views of the fits: the Developer page's forecast tools
export function onForecastChange(fn) { listeners.push(fn); }
export function paintForecast() { cardPainters.forEach((fn) => fn()); listeners.forEach((fn) => fn()); }

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
export const fmtMonth = (ym) => { const [y, m] = String(ym).split("-"); return MONTHS[+m - 1] + " " + y; };

// How current fit `fit` is for process `key`: {cls (pill class), text, detail, stale}.
export function fitStatus(key, fit) {
  if (!fit) return { cls: "neutral", text: "no fit chosen", detail: "", stale: false };
  if (!FORECAST.fits.includes(fit)) return { cls: "bad", text: "not in the workspace", detail: "", stale: true };
  const d = FORECAST.data[fit], p = FORECAST.processes[key];
  if (!d) return { cls: "bad", text: "no data file", detail: "", stale: true };
  const stale = !!p && d.last < p.expected;
  return { cls: stale ? "warn" : "ok", text: stale ? "out of date" : "up to date", stale,
    detail: "Data " + fmtMonth(d.first) + " – " + fmtMonth(d.last) + (stale ? " · newer data should be out (through " + fmtMonth(p.expected) + ")" : "") };
}

export const forecastBusy = () => !!FORECAST.job && (FORECAST.job.status === "queued" || FORECAST.job.status === "running");

// A line about model `key`'s update: in progress, or how the last one went ("" if none this page load).
export function updateNote(key) {
  const j = FORECAST.job;
  if (j && j.key === key && (j.status === "queued" || j.status === "running"))
    return { text: j.status === "queued" ? "Update queued (waits for the run in progress)…" : "Downloading the newest data and refitting…", bad: false };
  const last = FORECAST.last[key];
  if (!last) return { text: "", bad: false };
  return last.status === "completed" ? { text: "Updated.", bad: false }
    : { text: "The update failed: " + (last.error || last.status) + ". The saved fit is unchanged.", bad: true };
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
    const id = "fm-" + m.key;
    const top = el("div", "f-top");
    const lab = el("label", "lbl", m.label); lab.htmlFor = id;
    top.append(lab, el("span", "kind fitted", "fitted"));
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
    card.append(top, el("code", "f-key", "forecast_models." + m.key + ".model_name"), s, status, go, note, el("p", "hint", m.src));
    grid.append(card);

    function paintCard() {
      const current = deck.forecast_models[m.key] || "";
      const fits = !current || FORECAST.fits.includes(current) ? FORECAST.fits : [current, ...FORECAST.fits];
      s.textContent = "";
      if (!current) s.append(new Option("— choose a fit —", ""));
      fits.forEach((f) => s.append(new Option(f + (FORECAST.fits.includes(f) ? "" : " (not in the workspace)"), f)));
      s.value = current; s.title = current;
      const st = fitStatus(m.key, current);
      status.textContent = "";
      status.append(el("span", "pill " + st.cls, st.text));
      if (st.detail) status.append(el("span", "hint", st.detail));
      const standard = (FORECAST.processes[m.key] || {}).standard_fit;
      // Update rebuilds the standard fit: offered when that's the one chosen (or none is) and it's behind, and always
      // when the standard fit isn't in the workspace yet (a fresh install: "Download and fit").
      const mine = !current || current === standard;
      const missing = !!standard && !FORECAST.fits.includes(standard);
      go.textContent = missing ? "Download and fit" : "Update now";
      go.hidden = !(st.stale && mine) && !missing && !(forecastBusy() && FORECAST.job.key === m.key);
      go.disabled = forecastBusy();
      const n = updateNote(m.key);
      note.textContent = n.text || (!mine && st.stale ? "Update now only rebuilds " + standard + "; choose it to get the newest data." : "");
      note.style.color = n.bad ? "var(--bad)" : "";
      note.hidden = !note.textContent;
    }
    cardPainters.push(paintCard);
    paintCard();
  });
  panel.append(grid);
  panel.append(el("p", "hint", "The picker lists the fits saved in the workspace (workspace/models/)."));
}
