// The server check: every edit (debounced) runs the run's own validators (POST /api/validate). Each error shows
// under its field, is counted on the section nav and on its page's tab, is listed at the top of that page (each
// item links to its field), and the app bar shows the total.

import { showPage } from "../app.js";
import { api } from "../core/api.js";
import { $, el } from "../core/dom.js";
import { deck } from "../core/state.js";
import { HOME_PAGE } from "../layout.js";
import { paintAppBar, paintSession, srv } from "./sessions.js";

export let vTimer = null, vSeq = 0;

export function inputsChanged() {
  srv.dirty = true;
  paintSession();
  clearTimeout(vTimer);
  vTimer = setTimeout(validateNow, 500);
}

export async function validateNow() {
  const seq = ++vSeq;
  let errors;
  try { errors = (await api("POST", "/validate", { inputs: deck })).errors; }
  catch (e) { errors = [{ path: null, message: "The server check itself failed: " + e.message }]; }
  if (seq === vSeq) { srv.errors = errors; srv.checked = true; paintErrors(); paintAppBar(); }
}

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

// Shows a field (or section) wherever layout.js put it: switches to its page, then scrolls to it.
export function goTo(target) {
  const page = target.closest(".page");
  if (page) showPage(page.dataset.page);
  target.scrollIntoView({ block: "center" });
  const c = target.querySelector("input:not([type=hidden]), select, button");
  if (c) c.focus({ preventScroll: true });
}

export function paintErrors() {
  document.querySelectorAll(".f-err.srv, .errc").forEach((n) => n.remove());
  document.querySelectorAll(".check-list").forEach((n) => { n.textContent = ""; });
  const idx = new Map();
  document.querySelectorAll(".deck-section .field").forEach((f) => {
    const k = f.querySelector(":scope > .f-top > .f-key");
    if (k && !idx.has(k.textContent)) idx.set(k.textContent, f);
  });
  const byField = new Map(), perSection = {}, perPage = {}, lists = {};
  srv.errors.forEach((e) => {
    const field = e.path ? fieldFor(e.path, idx) : null;
    const first = e.path ? document.getElementById(String(e.path).split(/[.[]/)[0]) : null;
    const sec = field ? field.closest(".deck-section") : (first && first.classList.contains("deck-section") ? first : null);
    const page = sec ? sec.closest(".page") : $("#page-" + HOME_PAGE);
    if (sec) perSection[sec.id] = (perSection[sec.id] || 0) + 1;
    perPage[page.dataset.page] = (perPage[page.dataset.page] || 0) + 1;
    if (field) {
      // The validators' messages start with the path; next to the field, its own key is already shown.
      const key = field.querySelector(":scope > .f-top > .f-key").textContent;
      if (!byField.has(field)) byField.set(field, []);
      byField.get(field).push(e.message.startsWith(key + ": ") ? e.message.slice(key.length + 2) : e.message);
    }
    const li = el("li");
    const target = field || sec;
    if (target) {
      const a = el("a", null, e.message); a.href = "#/" + page.dataset.page + (sec ? "/" + sec.id : "");
      a.addEventListener("click", (ev) => { ev.preventDefault(); goTo(target); });
      li.append(a);
    } else li.append(e.message);
    (lists[page.dataset.page] = lists[page.dataset.page] || el("ul", "errlist")).append(li);
  });
  byField.forEach((msgs, field) => field.append(el("div", "f-err srv", msgs.join(" · "))));
  const badge = (a, n) => { if (!a) return; const c = el("span", "errc", String(n)); c.title = n + (n === 1 ? " input fails" : " inputs fail") + " the server check"; a.append(c); };
  Object.entries(perSection).forEach(([id, n]) => badge(document.querySelector('.nav a[data-sec="' + id + '"]'), n));
  Object.entries(perPage).forEach(([id, n]) => badge(document.querySelector('.tab[data-page="' + id + '"]'), n));
  Object.entries(lists).forEach(([id, list]) => {
    const box = $("#page-" + id + " .check-list");
    if (!box) return;
    const n = list.children.length;
    box.append(el("p", null, n + (n === 1 ? " input on this page fails" : " inputs on this page fail") + " the checks a run makes (also shown next to each field):"), list);
  });
}
