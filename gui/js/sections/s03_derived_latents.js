// Section 3, derived latents: weights on the founding processes.
// This file is the section's plug-in unit: its schema (`section03()`, rendered by pages/inputs.js), its own
// editors and its derived preview. sections/index.js lists the sections in order.

import { el, row } from "../core/dom.js";
import { changed, deck } from "../core/state.js";

export function section03() {
  return {
    n: 3, id: "derived_latents", title: "Derived latents",
    intro: "Each latent X is a weighted mix of the three founding processes plus its own idiosyncratic share: X = a·market + b·home_price + c·general + √(1 − a² − b² − c²)·shock. The weights are hand-set placeholders for now.",
    custom: renderLatents
  };
}

export const LATENT_INFO = {
  construction_cost: "Growth for hoa_dues_annual and special_assessment severity.",
  insurance: "Growth for insurance_annual.",
  maintenance: "Growth for maintenance_annual.",
  adr: "Growth for adr, the rent branch's lease cost, and alternate lodging cost.",
  utilities: "Growth for utilities."
};

export const DRIVERS = [["market", "Market", "--s-market"], ["home_price", "Home price", "--s-home"], ["general", "General", "--s-general"]];

export function renderLatents(panel) {
  const grid = el("div", "latents");
  Object.keys(deck.derived_latents).forEach((name) => {
    const w = deck.derived_latents[name];
    const card = el("div", "latent");
    const top = el("div", "top");
    const badge = el("span", "pill");
    top.append(el("h3", null, name), badge);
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
      badge.textContent = over ? "Σw² = " + s.toFixed(2) + " > 1" : "Σw² = " + s.toFixed(2);
      stack.setAttribute("aria-label", "Variance share: " + DRIVERS.map(([k], i) => k + " " + Math.round(sq[i] * 100) + "%").join(", ") + (over ? "" : ", idiosyncratic " + Math.round((1 - s) * 100) + "%"));
      legend.textContent = over ? "The sum of squared weights must be ≤ 1. The deck loader rejects this." : "Idiosyncratic share " + Math.round((1 - s) * 100) + "% of variance (weight " + Math.sqrt(1 - s).toFixed(2) + ").";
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
    card.append(stack, legend, el("p", "drives", LATENT_INFO[name]));
    paint();
    grid.append(card);
  });
  panel.append(grid);
}
