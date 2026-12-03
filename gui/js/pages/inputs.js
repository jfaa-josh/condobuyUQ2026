// Renders the deck sections onto the pages layout.js gives them, and re-renders them all when a session is opened. A
// page with `groups` shows one section at a time, with a list of them all at the side and Back / Next below. An edit
// (changed() → refresh) repaints the previews and the section repaints, then flags the inputs unsaved and re-checks
// them on the server.

import { $, el } from "../core/dom.js";
import { changed, deck } from "../core/state.js";
import { helpText, renderField } from "../inputs/fields.js";
import { PAGES, pageSections } from "../layout.js";
import { allSections } from "../sections/index.js";
import { inputsChanged, paintErrors } from "./check.js";
import { paintJob } from "./run.js";

export const previews = [];
export const repaints = [];
export let building = false;
const shown = {};  // {page id: the section it shows}

export function refresh() {
  previews.forEach(paintPreview);
  repaints.forEach((fn) => fn());
  paintJob();
  const dbg = $("#debug");
  if (dbg) dbg.textContent = JSON.stringify(deck, null, 2);
  if (!building) inputsChanged();
}

// A preview: its key numbers (.stat-row) and checks (.key) always show; its tables fold away.
function paintPreview({ fn, key, more, body }) {
  const all = el("div");
  fn(all);
  key.textContent = ""; body.textContent = "";
  [...all.children].forEach((c) => (c.matches(".stat-row, .key, .pill") ? key : body).append(c));
  key.hidden = !key.children.length;
  more.hidden = !body.children.length;
}

// --- Technical names (field paths, kinds): hidden unless switched on; remembered in this browser -------------------
const TECH_KEY = "condobuy.showTechnicalNames";
export function applyTech() {
  let on = false;
  try { on = localStorage.getItem(TECH_KEY) === "1"; } catch { /* storage blocked: off */ }
  document.body.classList.toggle("show-tech", on);
  return on;
}
function techSwitch() {
  const lab = el("label", "toggle tech-switch"), cb = el("input");
  cb.type = "checkbox"; cb.checked = applyTech();
  cb.addEventListener("change", () => {
    try { localStorage.setItem(TECH_KEY, cb.checked ? "1" : "0"); } catch { /* storage blocked: this page only */ }
    document.body.classList.toggle("show-tech", cb.checked);
  });
  lab.append(cb, el("span", null, "Show technical names"));
  return lab;
}

// --- The frame of a page of sections --------------------------------------------------------------------------------
export function renderSectionsPage(page, host) {
  if (!page.groups) { host.append(el("div", "check-list"), el("div", "sections")); return; }
  const frame = el("div", "with-side"), side = el("aside", "side"), main = el("div", "side-main");
  const nav = el("nav", "side-nav"); nav.setAttribute("aria-label", page.title + " sections");
  const pick = el("select", "side-pick"); pick.setAttribute("aria-label", "Section");
  pick.addEventListener("change", () => { location.hash = "#/" + page.id + "/" + pick.value; });
  side.append(pick, nav, techSwitch());
  main.append(el("div", "check-list"), el("div", "sections"));
  frame.append(side, main); host.append(frame);
}

export function renderSection(sec) {
  const s = el("section", "deck-section"); s.id = sec.id; s.setAttribute("aria-labelledby", "h-" + sec.id);
  const head = el("div", "sec-head");
  const h = el("h2", null, sec.title); h.id = "h-" + sec.id;
  head.append(h, el("code", "eyebrow tech", sec.id + " · README 5." + sec.n));
  const intro = el("div", "sec-intro"); intro.append(...helpText(sec.intro, sec.more));
  s.append(head, intro);
  const panel = el("div", "panel");
  if (sec.custom) sec.custom(panel);
  (sec.groups || []).forEach((g) => {
    panel.append(el("h3", "group-title", g.title));
    const fields = el("div", "fields");
    g.fields.forEach((f) => {
      const node = renderField(f, changed);
      if (node._repaint) repaints.push(node._repaint);
      fields.append(node);
    });
    panel.append(fields);
  });
  if (sec.preview) {
    const pv = el("div", "preview"), ph = el("div", "sec-head");
    ph.append(el("h3", null, "Quick check"), el("span", "hint", "approximate; the run does the real math"));
    const key = el("div", "stack-sm"), more = el("details", "sub"), body = el("div", "stack-sm");
    more.append(el("summary", null, "Show the details"), body);
    pv.append(ph, key, more); panel.append(pv);
    previews.push({ fn: sec.preview, key, more, body });
  }
  s.append(panel);
  return s;
}

// Back / Next under a section of a one-at-a-time page.
function stepper(page, ids, i, titles) {
  const bar = el("nav", "stepper"); bar.setAttribute("aria-label", "Previous and next section");
  const link = (href, text, cls) => { const a = el("a", "btn " + cls, text); a.href = href; return a; };
  bar.append(i > 0 ? link("#/" + page.id + "/" + ids[i - 1], "← " + titles[ids[i - 1]], "ghost") : el("span"),
    i < ids.length - 1 ? link("#/" + page.id + "/" + ids[i + 1], titles[ids[i + 1]] + " →", "ghost") : link("#/run", "Run →", ""));
  return bar;
}

// (Re)builds every page's sections from the current `deck`.
export function buildSections() {
  building = true;
  try {
    previews.length = 0; repaints.length = 0;
    const byId = Object.fromEntries(allSections().map((sec) => [sec.id, sec]));
    const titles = Object.fromEntries(Object.values(byId).map((s) => [s.id, s.title]));
    PAGES.filter((p) => pageSections(p).length).forEach((p) => {
      const page = $("#page-" + p.id), host = $(".sections", page), ids = pageSections(p);
      host.textContent = "";
      if (p.groups) buildSide(p, page, titles);
      ids.forEach((id, i) => {
        if (!byId[id]) throw new Error("layout.js names an unknown section: " + id);
        const node = renderSection(byId[id]);
        if (p.groups) node.append(stepper(p, ids, i, titles));
        host.append(node);
      });
      if (p.groups) showSection(p.id, shown[p.id]);
    });
    refresh();
  } finally {
    building = false;
  }
  paintErrors();
  paintJob();
}

function buildSide(p, page, titles) {
  const nav = $(".side-nav", page), pick = $(".side-pick", page);
  nav.textContent = ""; pick.textContent = "";
  p.groups.forEach((g) => {
    const solo = g.sections.length === 1 && titles[g.sections[0]] === g.title;
    if (!solo) nav.append(el("p", "side-group", g.title));
    const ul = el("ul"), og = el("optgroup"); og.label = g.title;
    g.sections.forEach((id) => {
      const li = el("li"), a = el("a"); a.href = "#/" + p.id + "/" + id; a.dataset.sec = id;
      a.append(el("span", null, titles[id])); li.append(a); ul.append(li);
      og.append(new Option(titles[id], id));
    });
    nav.append(ul); pick.append(og);
  });
}

// Shows section `id` of a one-at-a-time page (default: the one last shown, else the first). False if it isn't such a page.
export function showSection(pageId, id) {
  const p = PAGES.find((x) => x.id === pageId);
  if (!p || !p.groups) return false;
  const ids = pageSections(p), page = $("#page-" + pageId);
  const pickId = ids.includes(id) ? id : ids.includes(shown[pageId]) ? shown[pageId] : ids[0];
  shown[pageId] = pickId;
  page.querySelectorAll(".deck-section").forEach((s) => { s.hidden = s.id !== pickId; });
  page.querySelectorAll(".side-nav a").forEach((a) => { if (a.dataset.sec === pickId) a.setAttribute("aria-current", "true"); else a.removeAttribute("aria-current"); });
  $(".side-pick", page).value = pickId;
  return true;
}
