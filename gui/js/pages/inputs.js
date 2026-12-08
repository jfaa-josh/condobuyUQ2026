// Renders the deck sections onto the pages layout.js gives them, and re-renders them all when a session is opened. A
// page with `groups` shows one section at a time, with a list of them all at the side and Back / Next below. An edit
// (changed() → refresh) repaints the previews and the section repaints, then flags the inputs unsaved and re-checks
// them on the server.

import { $, el } from "../core/dom.js";
import { paintBrand } from "../core/brand.js";
import { changed, deck } from "../core/state.js";
import { helpText, renderField } from "../inputs/fields.js";
import { INPUTS_PAGE, PAGES, pageSections } from "../layout.js";
import { allSections } from "../sections/index.js";
import { inputsChanged, paintErrors } from "./check.js";
import { paintJob } from "./run.js";

export const previews = [];
export const repaints = [];
export let building = false;
const shown = {};  // {page id: the section it shows}

export function refresh() {
  paintBrand(deck);
  previews.forEach(paintPreview);
  repaints.forEach((fn) => fn());
  paintJob();
  const dbg = $("#debug");
  if (dbg) dbg.textContent = JSON.stringify(deck, null, 2);
  if (!building) inputsChanged();
}

// A preview: its key numbers (.stat-row), checks (.key) and anything marked .always show; its other tables fold away.
function paintPreview({ fn, key, more, body }) {
  const all = el("div");
  fn(all);
  key.textContent = ""; body.textContent = "";
  [...all.children].forEach((c) => (c.matches(".stat-row, .key, .pill, .always") ? key : body).append(c));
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
  const help = el("a", "help-link", "Help"); help.href = "#/help/4." + sec.n; help.title = "This section in the manual";
  const side = el("span", "sec-head-side"); side.append(el("code", "eyebrow tech", sec.id + " · README 4." + sec.n), help);
  head.append(h, side);
  const intro = el("div", "sec-intro"); intro.append(...helpText(sec.intro, sec.more));
  s.append(head, intro);
  const panel = el("div", "panel");
  if (sec.custom) sec.custom(panel);
  // `when` (a section, group or field): shown only while it returns true, e.g. a switch under What to compare.
  const showWhen = (node, when) => { if (when) repaints.push(() => { node.hidden = !when(); }); };
  (sec.groups || []).forEach((g) => {
    const grp = el("div", "group" + (g.muted ? " muted" : ""));
    grp.append(el("h3", "group-title", g.title));
    if (g.intro) grp.append(el("p", "hint group-intro", g.intro));
    const fields = el("div", "fields");
    g.fields.forEach((f) => {
      const node = renderField(f, changed);
      if (node._repaint) repaints.push(node._repaint);
      showWhen(node, f.when);
      fields.append(node);
    });
    grp.append(fields);
    showWhen(grp, g.when);
    panel.append(grp);
  });
  if (sec.when) {
    const off = el("div", "panel off-note"), link = el("a", null, "What to compare"); link.href = "#/" + INPUTS_PAGE + "/scenario";
    off.append(el("p", null, sec.offText || "Not used with your choices under "), link);
    s.append(off);
    repaints.push(() => {
      const on = sec.when();
      panel.hidden = intro.hidden = !on; off.hidden = on;
      document.querySelectorAll('.side-nav a[data-sec="' + sec.id + '"]').forEach((a) => { a.parentElement.hidden = !on; });
      document.querySelectorAll('.side-pick option[value="' + sec.id + '"]').forEach((o) => { o.hidden = o.disabled = !on; });
    });
  }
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
// Sections switched off (a section's `when`) are skipped.
function stepper(page, ids, i, titles, byId) {
  const bar = el("nav", "stepper"); bar.setAttribute("aria-label", "Previous and next section");
  const link = (href, text, cls) => { const a = el("a", "btn " + cls, text); a.href = href; return a; };
  const on = (id) => !byId[id].when || byId[id].when();
  const paint = () => {
    const prev = ids.slice(0, i).filter(on).pop(), next = ids.slice(i + 1).find(on);
    bar.textContent = "";
    bar.append(prev ? link("#/" + page.id + "/" + prev, "← " + titles[prev], "ghost") : el("span"),
      next ? link("#/" + page.id + "/" + next, titles[next] + " →", "ghost") : link("#/run", "Run →", ""));
  };
  paint(); repaints.push(paint);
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
        if (p.groups) node.append(stepper(p, ids, i, titles, byId));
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
