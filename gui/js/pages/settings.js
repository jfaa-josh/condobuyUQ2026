// The Settings page's program settings (the page's `top` in layout.js; section 13's run settings follow it): choices
// that apply to every session and aren't saved in one (src/condobuyuq2026/settings.py, GET/PUT /api/settings).

import { api } from "../core/api.js";
import { $, el, say } from "../core/dom.js";
import { helpText } from "../inputs/fields.js";
import { loadForecastFits } from "../sections/s02_forecast_models.js";

export function renderProgramSettings(box) {
  const head = el("div", "sec-head");
  head.append(el("h3", null, "Program settings"), el("span", "hint", "apply to every session"));
  const auto = el("input"); auto.type = "checkbox"; auto.id = "set-auto-update"; auto.disabled = true;
  auto.addEventListener("change", () => saveSetting({ auto_update_forecasts: auto.checked }));
  const lab = el("label", "check-row"); lab.htmlFor = auto.id;
  lab.append(auto, el("span", null, "Keep the forecast data up to date automatically"));
  const msg = el("p", "status-line"); msg.id = "set-msg"; msg.setAttribute("role", "status");
  box.append(head, lab,
    ...helpText("Downloads newer data when the program starts, and refits the forecasts. Needs the internet.",
      "Also when you turn this on, and before each run. A source that hasn't published its newest month yet is checked again after 12 hours. If a download fails, the saved data is kept and runs warn you. Turned off, use Update now under Forecast models on the Inputs page."),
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
