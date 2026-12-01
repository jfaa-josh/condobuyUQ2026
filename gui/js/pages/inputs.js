// Renders the deck sections onto the pages layout.js gives them (with a section nav where a page has several),
// and re-renders them all when a session is opened. An edit (changed() → refresh) repaints the derived previews and
// the section repaints, then flags the inputs unsaved and re-checks them on the server.

import { $, el } from "../core/dom.js";
import { changed, deck } from "../core/state.js";
import { renderField } from "../inputs/fields.js";
import { PAGES } from "../layout.js";
import { inputsChanged, paintErrors } from "./check.js";
import { paintJob } from "./run.js";
import { allSections } from "../sections/index.js";

export const previews = [];
export const repaints = [];
export let building = false;

export function refresh() {
  previews.forEach(([fn, box]) => { box.textContent = ""; fn(box); });
  repaints.forEach((fn) => fn());
  paintJob();
  const dbg = $("#debug");
  if (dbg) dbg.textContent = JSON.stringify(deck, null, 2);
  if (!building) inputsChanged();
}

// The frame of a page of sections (layout.js `sections`): its server-check list, a section nav, the sections.
export function renderSectionsPage(page, host) {
  host.append(el("div", "check-list"));
  if (page.sections.length > 1) {
    const nav = el("nav", "nav"); nav.setAttribute("aria-label", page.title + " sections");
    nav.append(el("ol")); host.append(nav);
  }
  host.append(el("div", "sections"));
}

export function renderSection(sec) {
  const s = el("section", "deck-section"); s.id = sec.id; s.setAttribute("aria-labelledby", "h-" + sec.id);
  const head = el("div", "sec-head");
  const h = el("h2"); h.id = "h-" + sec.id; h.append(el("span", "n", String(sec.n)), sec.title);
  head.append(h, el("code", "eyebrow", sec.id));
  s.append(head, el("p", "sec-intro", sec.intro));
  const panel = el("div", "panel");
  if (sec.custom) sec.custom(panel);
  (sec.groups || []).forEach((g) => {
    panel.append(el("div", "group-title", g.title));
    const fields = el("div", "fields");
    g.fields.forEach((f) => {
      const node = renderField(f, changed);
      if (node._repaint) repaints.push(node._repaint);
      fields.append(node);
    });
    panel.append(fields);
  });
  if (sec.preview) {
    const pv = el("div", "preview");
    const ph = el("div", "sec-head"); ph.append(el("h3", null, "Derived preview"), el("span", "eyebrow", "approximate · not from src/"));
    const box = el("div"); box.style.display = "grid"; box.style.gap = "10px";
    pv.append(ph, box); panel.append(pv);
    previews.push([sec.preview, box]);
  }
  s.append(panel);
  return s;
}

// (Re)builds every page's sections from the current `deck`.
export function buildSections() {
  building = true;
  try {
    previews.length = 0; repaints.length = 0;
    const byId = Object.fromEntries(allSections().map((sec) => [sec.id, sec]));
    PAGES.filter((p) => p.sections).forEach((p) => {
      const page = $("#page-" + p.id);
      const host = $(".sections", page), nav = $(".nav ol", page);
      host.textContent = "";
      if (nav) nav.textContent = "";
      p.sections.forEach((id) => {
        const sec = byId[id];
        if (!sec) throw new Error("layout.js names an unknown section: " + id);
        if (nav) {
          const li = el("li"), a = el("a"); a.href = "#/" + p.id + "/" + id; a.dataset.sec = id;
          a.append(el("b", null, String(sec.n)), sec.title); li.append(a); nav.append(li);
        }
        host.append(renderSection(sec));
      });
    });
    refresh();
  } finally {
    building = false;
  }
  paintErrors();
  paintJob();
}
