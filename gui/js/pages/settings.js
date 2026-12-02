// The Settings page's program settings (the page's `top` in layout.js; section 13's run settings follow it): choices
// that apply to every session and aren't saved in one (src/condobuyuq2026/settings.py, GET/PUT /api/settings).

import { api } from "../core/api.js";
import { $, el, say } from "../core/dom.js";
import { loadForecastFits } from "../sections/s02_forecast_models.js";

export function renderProgramSettings(box) {
  const head = el("div", "sec-head");
  head.append(el("h3", null, "Program settings"), el("span", "eyebrow", "every session · not saved in one"));
  const auto = el("input"); auto.type = "checkbox"; auto.id = "set-auto-update"; auto.disabled = true;
  auto.addEventListener("change", () => saveSetting({ auto_update_forecasts: auto.checked }));
  const lab = el("label", "check-row"); lab.htmlFor = auto.id;
  lab.append(auto, el("span", null, "Keep the forecast data up to date automatically"));
  const msg = el("p", "status-line"); msg.id = "set-msg"; msg.setAttribute("role", "status");
  box.append(head, lab,
    el("p", "hint", "When the program starts (and when you turn this on), any forecast model (Inputs, section 2) whose data is out of date downloads the newest data from its public source and is refitted, in the background; each run checks again before it starts. A source that hasn't published its newest month yet is checked again after 12 hours, not every time. Needs an internet connection; if a download fails, the saved data is kept and runs warn. Turned off, update a model with its Update now button."),
    msg);
}

export async function loadSettings() {
  const s = await api("GET", "/settings");
  const auto = $("#set-auto-update");
  if (auto) { auto.checked = !!s.auto_update_forecasts; auto.disabled = false; }
}

async function saveSetting(change) {
  const msg = $("#set-msg");
  try {
    const s = await api("PUT", "/settings", change);
    $("#set-auto-update").checked = !!s.auto_update_forecasts;
    say(msg, "Saved.");
    loadForecastFits().catch(() => {});  // switching it on may have started an automatic update
  } catch (e) {
    say(msg, e.message, true);
    loadSettings().catch(() => {});
  }
}
