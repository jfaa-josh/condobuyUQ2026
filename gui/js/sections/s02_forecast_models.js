// Section 2, forecast models: which saved fit each founding process uses.
// This file is the section's plug-in unit: its schema (`section02()`, rendered by pages/inputs.js), its own
// editors and its derived preview. sections/index.js lists the sections in order.

import { el } from "../core/dom.js";
import { changed, deck } from "../core/state.js";

export function section02() {
  return {
    n: 2, id: "forecast_models", title: "Forecast models",
    intro: "The three founding processes. Each one is fitted from real data as an annualized growth rate on a monthly AR(1) path. These are ground truth: nothing else in the deck feeds back into them. Every run also checks each one against its own data: the forecast_fit_check plot (every training point over the fit's assumed distribution) and forecast_horizon_check (the projection vs what actually happened, at each horizon in use); the coverage tolerance is in section 13.",
    custom: renderForecastModels
  };
}

export function renderForecastModels(panel) {
  const MODELS = [
    { key: "general", label: "General inflation", src: "BLS CPI-U, all items, NSA", script: "run/manual/build_general_price_model.py", fits: ["bls_cpi_all_nsa_1984_1_2026_8"] },
    { key: "home_price", label: "Home price", src: "S&P/Case-Shiller Denver-Metro HPI, NSA (FRED)", script: "run/manual/build_co_home_price_model.py", fits: ["fred_denver_homes_1987_1_2026_8"] },
    { key: "market", label: "Market", src: "S&P 500 price return, ^GSPC (Yahoo Finance)", script: "run/manual/build_market_model.py", fits: ["yfinance_spx_1984_1_2026_9"] }
  ];
  const grid = el("div", "models");
  MODELS.forEach((m) => {
    const card = el("div", "model");
    const id = "fm-" + m.key;
    const top = el("div", "f-top");
    const lab = el("label", "lbl", m.label); lab.htmlFor = id;
    top.append(lab, el("span", "kind fitted", "fitted"));
    const s = el("select"); s.id = id;
    m.fits.forEach((f) => { const o = el("option", null, f); o.value = f; s.append(o); });
    s.value = deck.forecast_models[m.key];
    s.addEventListener("change", () => { deck.forecast_models[m.key] = s.value; changed(); });
    card.append(top, el("code", "f-key", "forecast_models." + m.key + ".model_name"), s,
      el("p", "hint", m.src), el("p", "hint", "Built by " + m.script));
    grid.append(card);
  });
  panel.append(grid);
  panel.append(el("p", "hint", "The picker lists fits saved under workspace/models/. Until the GUI is wired in, it only shows the fits the deck uses now."));
}
