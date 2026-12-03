// Section 3, derived latents: weights on the founding processes.
// This file is the section's plug-in unit: its schema (`section03()`, rendered by pages/inputs.js), its own
// editors and its derived preview. sections/index.js lists the sections in order.

import { el, row } from "../core/dom.js";
import { changed, deck } from "../core/state.js";
import { latentLabel } from "../inputs/approx.js";

export function section03() {
  return {
    n: 3, id: "derived_latents", title: "What drives each cost",
    intro: "How closely each cost follows the three forecasts. Whatever the sliders leave over moves on its own.",
    more: "The math: X = a·market + b·home_price + c·general + √(1 − a² − b² − c²)·shock, where a, b and c are the sliders and the shock is independent of everything else. The squares of the three sliders can't add up to more than 1. The example's settings are placeholders set by hand.",
    custom: renderLatents
  };
}

export const LATENT_INFO = {
  construction_cost: "Used for HOA dues and the size of special assessments.",
  insurance: "Used for the insurance premium.",
  maintenance: "Used for maintenance.",
  adr: "Used for your nightly rate, the cost of renting instead, and lodging elsewhere.",
  utilities: "Used for utilities."
};

export const DRIVERS = [["market", "Stock market", "--s-market"], ["home_price", "Home prices", "--s-home"], ["general", "Inflation", "--s-general"]];

export function renderLatents(panel) {
  const grid = el("div", "latents");
  Object.keys(deck.derived_latents).forEach((name) => {
    const w = deck.derived_latents[name];
    const card = el("div", "latent");
    card.dataset.paths = JSON.stringify(["derived_latents." + name]);
    const top = el("div", "top");
    const badge = el("span", "pill");
    top.append(el("h3", null, latentLabel(name)), badge, el("code", "f-key tech", "derived_latents." + name));
    card.append(top);
    const stack = el("div", "stack"); stack.setAttribute("role", "img");
    const segs = DRIVERS.map(([, , c]) => { const i = el("i"); i.style.background = "var(" + c + ")"; return i; });
    const idio = el("i", "idio");
    stack.append(...segs, idio);
    const legend = el("p", "hint");
    const paint = () => {
      const sq = DRIVERS.map(([k]) => w[k] * w[k]);
      const s = sq.reduce((a, b) => a + b, 0);
      const over = s > 1 + 1e-9;
      const norm = over ? s : 1;
      sq.forEach((v, i) => { segs[i].style.width = (v / norm * 100) + "%"; });
      idio.style.width = over ? "0%" : ((1 - s) * 100) + "%";
      badge.className = "pill " + (over ? "bad" : "ok");
      badge.textContent = over ? "too high" : Math.round(s * 100) + "% explained";
      badge.title = "Sum of the squared weights: " + s.toFixed(2);
      stack.setAttribute("aria-label", "Variance share: " + DRIVERS.map(([k], i) => k + " " + Math.round(sq[i] * 100) + "%").join(", ") + (over ? "" : ", on its own " + Math.round((1 - s) * 100) + "%"));
      legend.textContent = over ? "Lower one of the sliders: together they explain more than 100% (" + Math.round(s * 100) + "%)." : "The other " + Math.round((1 - s) * 100) + "% moves on its own.";
    };
    DRIVERS.forEach(([k, label, c]) => {
      const row = el("div", "w");
      const id = "dl-" + name + "-" + k;
      const lab = el("label"); lab.htmlFor = id;
      const dot = el("span", "dot"); dot.style.background = "var(" + c + ")";
      lab.append(dot, label);
      const r = el("input"); r.type = "range"; r.id = id; r.min = 0; r.max = 1; r.step = 0.05; r.value = w[k];
      const out = el("output", null, (+w[k]).toFixed(2)); out.htmlFor = id;
      r.addEventListener("input", () => { w[k] = +r.value; out.textContent = (+r.value).toFixed(2); paint(); changed(); });
      row.append(lab, r, out);
      card.append(row);
    });
    card.append(stack, legend, el("p", "drives", LATENT_INFO[name] || ""));
    paint();
    grid.append(card);
  });
  panel.append(grid);
}
