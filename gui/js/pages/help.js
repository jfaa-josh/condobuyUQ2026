// The Help page: the user manual, README.md, rendered by the server on every request (GET /api/manual), so the help
// can't drift from it (user, 2026-12-08). Shown one top-level section at a time, like Inputs, with the contents at
// the side and a search box. Addresses: #/help, #/help/<heading id> (GitHub's ids, so the README's own links work),
// or #/help/<section number> (e.g. 4.6: each input section's Help link). The Start page shows the README's intro.

import { api } from "../core/api.js";
import { el } from "../core/dom.js";

let loading = null;           // the one fetch of the manual, shared by Help and the Start page
let current = "about";
const parts = { doc: null, nav: null, pick: null, results: null, search: null, chunks: [], index: [] };

export function loadManual() {
  if (!loading) loading = api("GET", "/manual").then((data) => { build(data.html); return data; });
  loading.catch(() => { loading = null; });
  return loading;
}

export function renderHelp(host) {
  const frame = el("div", "with-side help"), side = el("aside", "side"), main = el("div", "side-main");
  const search = parts.search = el("input", "help-search");
  search.type = "search"; search.placeholder = "Search the manual"; search.setAttribute("aria-label", "Search the manual");
  search.addEventListener("input", () => paintSearch(search.value));
  const nav = parts.nav = el("nav", "side-nav"); nav.setAttribute("aria-label", "Manual contents");
  const pick = parts.pick = el("select", "side-pick"); pick.setAttribute("aria-label", "Manual section");
  pick.addEventListener("change", () => { location.hash = "#/help/" + pick.value; });
  side.append(search, pick, nav);
  parts.results = el("div", "panel help-results"); parts.results.hidden = true;
  parts.doc = el("article", "panel manual"); parts.doc.append(el("p", "hint", "Loading the manual…"));
  main.append(parts.results, parts.doc);
  frame.append(side, main); host.append(frame);
}

// The rendered README, split at its ## headings. The part before the first one is "About Upshot"; the "Contents"
// part is dropped (the side list replaces it) but tells which sections are Advanced (the list after its
// "Advanced" line).
function build(html) {
  const tmp = el("div"); tmp.innerHTML = html;
  tmp.querySelectorAll("hr").forEach((n) => n.remove());
  const chunks = [{ id: "about", title: "About Upshot", nodes: [] }];
  [...tmp.children].forEach((n) => {
    if (n.tagName === "H2") chunks.push({ id: n.id, title: n.textContent, nodes: [n] });
    else chunks[chunks.length - 1].nodes.push(n);
  });
  const advanced = new Set();
  const contents = chunks.find((c) => c.id === "contents");
  if (contents) {
    let after = false;
    contents.nodes.forEach((n) => {
      if (n.tagName === "P" && /^Advanced/.test(n.textContent.trim())) after = true;
      else if (after) n.querySelectorAll("a[href^='#']").forEach((a) => advanced.add(a.getAttribute("href").slice(1)));
    });
  }
  parts.chunks = chunks.filter((c) => c.id !== "contents").map((c) => ({ ...c, advanced: advanced.has(c.id) }));
  parts.doc.textContent = "";
  parts.chunks.forEach((c) => {
    const s = el("section", "help-chunk"); s.dataset.id = c.id; s.hidden = true;
    c.nodes.forEach((n) => {
      if (n.tagName === "TABLE") { const w = el("div", "tbl-wrap"); w.append(n); s.append(w); } else s.append(n);
    });
    c.section = s; parts.doc.append(s);
  });
  parts.doc.querySelectorAll("a[href]").forEach(fixLink);
  buildIndex();
  paintNav();
  showChunk(current);
}

// In-manual links go through the router; web links open a new tab; links to files in the repository become text.
function fixLink(a) {
  const href = a.getAttribute("href");
  if (href.startsWith("#")) a.setAttribute("href", "#/help/" + href.slice(1));
  else if (/^https?:/.test(href)) { a.target = "_blank"; a.rel = "noopener"; }
  else a.replaceWith(el("code", null, a.textContent));
}

// For the search: every heading with the text up to the next heading.
function buildIndex() {
  parts.index = [];
  parts.chunks.forEach((c) => {
    let entry = null;
    [...c.section.children].forEach((n) => {
      if (/^H[1-4]$/.test(n.tagName)) { entry = { id: n.id, title: n.textContent, chunk: c, text: "" }; parts.index.push(entry); }
      else if (entry) entry.text += " " + n.textContent;
      else { entry = { id: c.id, title: c.title, chunk: c, text: n.textContent }; parts.index.push(entry); }
    });
  });
}

function paintNav() {
  const nav = parts.nav, pick = parts.pick;
  nav.textContent = ""; pick.textContent = "";
  const add = (label, list) => {
    if (!list.length) return;
    if (label) nav.append(el("div", "side-group", label));
    const ul = el("ul");
    list.forEach((c) => {
      const li = el("li"), a = el("a", null); a.href = "#/help/" + c.id; a.dataset.sec = c.id;
      a.append(el("span", null, c.title)); li.append(a);
      const subs = el("ul", "help-subs"); subs.dataset.for = c.id;
      c.section.querySelectorAll("h3").forEach((h) => {
        const sl = el("li"), sa = el("a", null, h.textContent); sa.href = "#/help/" + h.id; sl.append(sa); subs.append(sl);
      });
      if (subs.children.length) li.append(subs);
      ul.append(li);
      const o = el("option", null, c.title); o.value = c.id; pick.append(o);
    });
    nav.append(ul);
  };
  add(null, parts.chunks.filter((c) => !c.advanced));
  add("Advanced", parts.chunks.filter((c) => c.advanced));
}

function showChunk(id) {
  const c = parts.chunks.find((x) => x.id === id) || parts.chunks[0];
  if (!c) return null;
  current = c.id;
  parts.chunks.forEach((x) => { x.section.hidden = x !== c; });
  parts.nav.querySelectorAll("a[data-sec]").forEach((a) => {
    if (a.dataset.sec === c.id) a.setAttribute("aria-current", "true"); else a.removeAttribute("aria-current");
  });
  parts.nav.querySelectorAll(".help-subs").forEach((u) => { u.hidden = u.dataset.for !== c.id; });
  parts.pick.value = c.id;
  return c;
}

// The router's entry: #/help[/<id or section number>].
export async function showHelp(target) {
  try { await loadManual(); }
  catch (e) { parts.doc.textContent = ""; parts.doc.append(el("p", "f-err", "The manual couldn't load: " + e.message)); return; }
  if (parts.search.value) { parts.search.value = ""; paintSearch(""); }
  const key = target ? decodeURIComponent(target) : current;
  let node = key && parts.doc.querySelector('[id="' + CSS.escape(key) + '"]');
  if (!node && /^\d+(\.\d+b?)?$/.test(key)) {
    node = [...parts.doc.querySelectorAll("h2, h3")].find((h) => h.textContent.startsWith(key + " ") || h.textContent.startsWith(key + ". "));
  }
  const chunk = node ? parts.chunks.find((c) => c.section.contains(node)) : parts.chunks.find((c) => c.id === key);
  showChunk(chunk ? chunk.id : current);
  if (node && node.tagName !== "H2") node.scrollIntoView({ block: "start" }); else window.scrollTo(0, 0);
}

function paintSearch(q) {
  const box = parts.results, query = q.trim().toLowerCase();
  box.textContent = "";
  box.hidden = query.length < 2; parts.doc.hidden = !box.hidden;
  if (box.hidden) return;
  const hits = parts.index.filter((e) => (e.title + " " + e.text).toLowerCase().includes(query));
  box.append(el("p", "hint", hits.length ? hits.length + (hits.length === 1 ? " place mentions “" : " places mention “") + q.trim() + "”." : "Nothing matches “" + q.trim() + "”."));
  const ul = el("ul", "help-hits");
  hits.slice(0, 60).forEach((e) => {
    const li = el("li"), a = el("a", null, e.title); a.href = "#/help/" + e.id;
    const where = el("small", "hint", e.chunk.title === e.title ? "" : e.chunk.title);
    const text = e.text.replace(/\s+/g, " "), at = text.toLowerCase().indexOf(query);
    const snip = el("p", "hint");
    if (at >= 0) {
      const start = Math.max(0, at - 60);
      snip.append((start ? "…" : "") + text.slice(start, at), el("mark", null, text.slice(at, at + query.length)), text.slice(at + query.length, at + query.length + 90) + "…");
    }
    li.append(a, where, snip); ul.append(li);
  });
  box.append(ul);
}
