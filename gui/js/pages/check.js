// The checks. Every edit (debounced) runs the run's own validators (POST /api/validate); a value the page itself
// rejects (core/invalid.js) counts at once. Each problem shows under its field in plain words, is counted on the
// section list and its page's tab, and is listed at the top of that page (each links to its field); the app bar shows
// the total. A blank that hasn't been filled in is "to fill in" (amber); a wrong value is "to fix" (red). Any problem
// blocks Run; a value the page rejected also blocks Save, because it isn't in the inputs a save would store.

import { showPage } from "../app.js";
import { api } from "../core/api.js";
import { $, el } from "../core/dom.js";
import { rejectedInputs } from "../core/invalid.js";
import { deck } from "../core/state.js";
import { INPUTS_PAGE } from "../layout.js";
import { showSection } from "./inputs.js";
import { paintJob } from "./run.js";
import { paintAppBar, paintSession, srv } from "./sessions.js";

export let vTimer = null, vSeq = 0;
// The current problems: [{kind: "fix" | "fill", text, raw, field, section, page, input?, preflight?}].
export const check = { problems: [] };
export const countProblems = () => ({ fix: check.problems.filter((p) => p.kind === "fix").length, fill: check.problems.filter((p) => p.kind === "fill").length });
export const blocksRun = () => check.problems.some((p) => !p.preflight);
export const blocksSave = () => check.problems.some((p) => p.input);

export function inputsChanged() {
  srv.dirty = true;
  paintSession();
  clearTimeout(vTimer);
  vTimer = setTimeout(validateNow, 500);
}

// A value was rejected by the page, or such a value was fixed (state.setInvalidHandler).
export function invalidInputsChanged() {
  srv.dirty = true;
  paintErrors();
  paintSession();
}

export async function validateNow() {
  const seq = ++vSeq;
  let errors, warnings = [];
  try { ({ errors, warnings = [] } = await api("POST", "/validate", { inputs: deck })); }
  catch (e) { errors = [{ path: null, message: "The check itself failed: " + e.message }]; }
  if (seq === vSeq) { srv.errors = errors; srv.warnings = warnings; srv.checked = true; paintErrors(); }
}

// --- Finding a problem's field --------------------------------------------------------------------------------------
// The field an error path belongs to: the longest field path that prefixes it (list indices dropped as a fallback).
export function fieldFor(path, idx) {
  let p = String(path);
  for (;;) {
    if (idx.has(p)) return idx.get(p);
    const bare = p.replace(/\[\d+\]/g, "");
    if (idx.has(bare)) return idx.get(bare);
    const m = p.match(/^(.*)(\.[^.[\]]+|\[\d+\])$/);
    if (!m || !m[1]) return null;
    p = m[1];
  }
}

function fieldIndex() {
  const idx = new Map();
  document.querySelectorAll(".deck-section [data-paths]").forEach((f) => JSON.parse(f.dataset.paths).forEach((p) => { if (!idx.has(p)) idx.set(p, f); }));
  return idx;
}

const labelOf = (field) => { const l = field && field.querySelector(".lbl, h3"); return l ? l.textContent : ""; };
const titleOf = (section) => { const h = section && section.querySelector("h2"); return h ? h.textContent : ""; };

// --- Plain words ------------------------------------------------------------------------------------------------------
// Is the value at `path` still blank (null, "", 0, nothing in it)? As far as the path reaches into the inputs.
function isBlank(path) {
  let v = deck;
  for (const k of String(path).match(/[^.[\]]+/g) || []) {
    if (v == null || typeof v !== "object" || !(k in v)) break;
    v = v[k];
  }
  const blank = (x) => x == null || x === "" || x === 0 || (typeof x === "object" && Object.values(x).every(blank));
  return v !== deck && blank(v);
}

const FILL = [
  [/must name a fitted model/, "choose a forecast"], [/no property-tax data|jurisdiction must be/, "choose the state"],
  [/must list (?:states|names)/, "choose at least one"], [/non-empty list/, "add at least one"], [/input file/, "attach the file"], [/must add up to 1|must sum to 1/, "enter the shares"],
  [/heating|setpoint|temperature/, "fill this in"], [/> 0|above 0/, "enter a number above 0"]
];
const FIX = [
  [/must list (?:states|names)/, "choose at least one"], [/non-empty list/, "add at least one"],
  [/must be (?:a number )?> 0\b/, "must be above 0"], [/must be (?:a number )?>= 0\b/, "can't be negative"],
  [/must be a number > 0/, "must be above 0"], [/expected a number/, "enter a number"],
  [/heating_share must be/, "must be from 0 to under 100%"],
  [/must add up to 1\b|must sum to 1\b/, "must add up to 100%"], [/a\^2\+b\^2\+c\^2/, "lower one of the sliders: together they explain more than 100%"],
  [/twice/, "the same value is listed twice"], [/no bookings\), so adr must be null/, "a month with no bookings can't have a nightly rate"],
  [/so adr must be a number > 0/, "enter the nightly rate"], [/must match (?:scenario|property)\.(?:property_)?state/, "choose the property's state again"],
  [/at least one entry must have include/, "tick at least one"], [/vacant_setpoint_f must be/, "can't be above the occupied setting"],
  [/no fitted model/, "isn't downloaded yet: use Download and fit under Forecast models"],
  [/no raw data/, "its data isn't downloaded yet: use Update now under Forecast models"]
];

// A server message in plain words: its field path dropped, the program's own notation cleaned up.
function plain(message, path, fill) {
  for (const [re, text] of fill ? FILL : FIX) if (re.test(message)) return text;
  if (fill) return "fill this in";
  let t = message.startsWith(String(path)) ? message.slice(String(path).length) : message;
  t = t.replace(/^\s*(?:\([^)]*\))?[\w.[\]]*\s*:?\s*/, (m) => (/^[\s:]*$|\./.test(m) ? "" : m))
    .replace(/,? ?got .*$/, "").replace(/(\d)\.\.(\d)/g, "$1 to $2").replace(/\bNone\b/g, "nothing").replace(/'([^']*)'/g, "“$1”").replace(/\bint\b/g, "number");
  return t.trim() || message;
}

// --- The problem list -------------------------------------------------------------------------------------------------
function collect() {
  const idx = fieldIndex(), out = [], filled = new Set();
  rejectedInputs().forEach((input) => {
    const field = input.closest("[data-paths]"), section = input.closest(".deck-section");
    const label = labelOf(field);
    out.push({ kind: "fix", input, field, section, text: (label ? label + ": " : "") + input._rejected + " The old value is still in use.", short: null, raw: input._rejected });
  });
  srv.errors.forEach((e) => {
    const field = e.path ? fieldFor(e.path, idx) : null;
    const first = e.path ? document.getElementById(String(e.path).split(/[.[]/)[0]) : null;
    const section = field ? field.closest(".deck-section") : (first && first.classList.contains("deck-section") ? first : null);
    const fill = !e.preflight && !!e.path && isBlank(e.path);
    if (fill && field) { if (filled.has(field)) return; filled.add(field); }  // one blank, one line
    const short = e.path ? plain(e.message, e.path, fill) : e.message;
    const label = labelOf(field) || titleOf(section);
    out.push({ kind: fill ? "fill" : "fix", field, section, preflight: !!e.preflight, short, text: (label ? label + ": " : "") + short, raw: e.message });
  });
  out.forEach((p) => { p.page = p.section ? p.section.closest(".page") : $("#page-" + INPUTS_PAGE); });
  return out;
}

// "2 to fix · 7 left to fill in"
export function problemWords({ fix, fill }) {
  return [fix ? fix + " to fix" : "", fill ? fill + " left to fill in" : ""].filter(Boolean).join(" · ");
}

// Shows a field (or section) wherever layout.js put it: its page, its section, then scrolls to it.
export function goTo(target, input) {
  const page = target.closest(".page"), sec = target.closest(".deck-section");
  const hash = "#/" + page.dataset.page + (sec ? "/" + sec.id : "");
  if (location.hash !== hash) history.pushState(null, "", location.pathname + location.search + hash);
  showPage(page.dataset.page);
  if (sec) showSection(page.dataset.page, sec.id);
  target.scrollIntoView({ block: target === sec ? "start" : "center" });
  const c = input || target.querySelector("input:not([type=hidden]):not([type=file]), select, button");
  if (c) c.focus({ preventScroll: true });
}

// The next problem after the one last visited (in page order), wrapping around.
let lastGone = null;
export function goToNextProblem() {
  const list = check.problems.filter((p) => p.field || p.section);
  if (!list.length) return;
  const keyOf = (p) => p.input || p.field || p.section;
  list.sort((a, b) => (keyOf(a).compareDocumentPosition(keyOf(b)) & Node.DOCUMENT_POSITION_FOLLOWING ? -1 : 1));
  const at = list.findIndex((p) => keyOf(p) === lastGone);
  const next = list[(at + 1) % list.length];
  lastGone = keyOf(next);
  goTo(next.field || next.section, next.input);
}

export function paintErrors() {
  document.querySelectorAll(".f-err.srv, .f-warn.srv, .errc").forEach((n) => n.remove());
  // Each list is rebuilt; an opened one stays open.
  const open = new Set([...document.querySelectorAll(".check-list details[open]")].map((d) => d.closest(".page").dataset.page));
  document.querySelectorAll(".check-list").forEach((n) => { n.textContent = ""; n.className = "check-list"; });
  check.problems = collect();
  const byField = new Map(), perSection = {}, perPage = {};
  const bump = (o, k, kind) => { (o[k] || (o[k] = { fix: 0, fill: 0 }))[kind]++; };
  check.problems.forEach((p) => {
    if (p.section) bump(perSection, p.section.id, p.kind);
    bump(perPage, p.page.dataset.page, p.kind);
    if (p.field && p.short) { if (!byField.has(p.field)) byField.set(p.field, []); byField.get(p.field).push(p); }
  });
  byField.forEach((ps, field) => {
    const fill = ps.every((p) => p.kind === "fill");
    const d = el("div", "f-err srv" + (fill ? " fill" : ""), ps.map((p) => p.short[0].toUpperCase() + p.short.slice(1)).join(" · "));
    d.title = ps.map((p) => p.raw).join("\n");
    field.append(d);
  });
  // Warnings: under their field, never counted (they don't block anything).
  const idx = fieldIndex();
  (srv.warnings || []).forEach((w) => { const field = w.path ? fieldFor(w.path, idx) : null; if (field) field.append(el("div", "f-warn srv", w.message)); });
  const badge = (a, n) => {
    if (!a) return;
    if (n.fix) { const c = el("span", "errc", String(n.fix)); c.title = n.fix + " to fix"; a.append(c); }
    if (n.fill) { const c = el("span", "errc fill", String(n.fill)); c.title = n.fill + " left to fill in"; a.append(c); }
  };
  Object.entries(perSection).forEach(([id, n]) => badge(document.querySelector('.side-nav a[data-sec="' + id + '"]'), n));
  Object.entries(perPage).forEach(([id, n]) => badge(document.querySelector('.tab[data-page="' + id + '"]'), n));
  Object.entries(perPage).forEach(([id, n]) => paintList(id, n, open.has(id)));
  paintAppBar();
  paintJob();
}

function paintList(pageId, n, open) {
  const box = $("#page-" + pageId + " .check-list");
  if (!box) return;
  box.classList.add(n.fix ? "fix" : "fill");
  const bar = el("div", "check-bar"), next = el("button", "btn small ghost", "Go to the next one"); next.type = "button";
  next.addEventListener("click", goToNextProblem);
  bar.append(el("b", null, problemWords(n)), next);
  const d = el("details"), ul = el("ul", "errlist"); d.open = open;
  d.append(el("summary", null, "Show the list"));
  check.problems.filter((p) => p.page.dataset.page === pageId).forEach((p) => {
    const li = el("li"), target = p.field || p.section;
    if (target) {
      const a = el("a", p.kind, p.text); a.href = "#/" + pageId + (p.section ? "/" + p.section.id : ""); a.title = p.raw;
      a.addEventListener("click", (ev) => { ev.preventDefault(); goTo(target, p.input); });
      li.append(a);
    } else li.append(p.text);
    ul.append(li);
  });
  d.append(ul);
  if (n.fill) d.append(el("p", "hint", "More may appear as you fill these in."));
  box.append(bar, d);
}
