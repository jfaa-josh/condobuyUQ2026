// Sessions (the inputs store, sessions.py): the Sessions page (save, open any revision, delete, input files, export,
// import) and the app bar shown on every page (current session · revision · unsaved flag · check status · Save).

import { api, enc } from "../core/api.js";
import { button, el, row, say } from "../core/dom.js";
import { fmtTime } from "../core/format.js";
import { deck, replaceDeck } from "../core/state.js";
import { validateNow } from "./check.js";
import { buildSections } from "./inputs.js";

export const srv = {
  session: null,     // the saved revision the inputs came from: {session_id, revision, name, saved, note, files, revisions}
  dirty: false,      // the inputs changed since that revision (or were never saved)
  pendingFiles: {},  // {filename: base64} attached here, saved with the next save
  checked: false,    // a server check has come back since the inputs were loaded
  errors: [],        // the last server check: [{path, message}]
  sessions: []
};
export const sb = {};  // Sessions-page elements
export const ab = {};  // app-bar elements

export async function act(fn) {
  say(sb.msg, "");
  try { await fn(); } catch (e) { say(sb.msg, e.message, true); location.hash = "#/sessions"; }
}

export function fileInput(accept, onFile) {
  const i = el("input"); i.type = "file"; i.accept = accept; i.hidden = true;
  i.addEventListener("change", () => { const f = i.files[0]; i.value = ""; if (f) act(() => onFile(f)); });
  document.body.append(i); return i;
}

// --- App bar ----------------------------------------------------------------------------------------------------
export function renderAppBar(host) {
  ab.label = el("span", "name");
  ab.dirty = el("span", "pill warn", "unsaved changes");
  ab.check = el("a", "pill neutral", "checking…"); ab.check.href = "#/inputs";
  ab.save = button("Save", () => act(quickSave));
  host.append(ab.label, ab.dirty, ab.check, ab.save);
  paintAppBar();
}

export function paintAppBar() {
  if (!ab.label) return;
  const s = srv.session, n = srv.errors.length;
  ab.label.textContent = s ? s.name + " · revision " + s.revision : "Unsaved inputs (not a session yet)";
  ab.label.title = s ? s.session_id + ", saved " + fmtTime(s.saved) : "Starts as input_deck.yaml's values";
  ab.dirty.hidden = !srv.dirty;
  ab.check.className = "pill " + (!srv.checked ? "neutral" : n ? "bad" : "ok");
  ab.check.textContent = !srv.checked ? "checking…" : n ? "✗ " + n + (n === 1 ? " input fails" : " inputs fail") + " the checks" : "✓ inputs pass the checks";
  ab.save.textContent = s ? "Save revision" : "Save…";
  ab.save.title = s ? "Save the inputs as a new revision of " + s.session_id : "Name the inputs and save them as a session";
}

// Save from the app bar: a new revision of the open session, or (no session yet) to the Sessions page to name it.
export async function quickSave() {
  if (srv.session) { await save(false); return; }
  location.hash = "#/sessions";
  sb.name.focus();
  say(sb.msg, "Name the inputs, then “Save as new session”.");
}

// --- Sessions page ----------------------------------------------------------------------------------------------
export function renderSessionsPage(host) {
  const panel = el("div", "panel sess"); sb.panel = panel;
  sb.state = el("p", "status-line");
  sb.name = el("input"); sb.name.type = "text"; sb.name.placeholder = "session name"; sb.name.setAttribute("aria-label", "Session name");
  sb.note = el("input"); sb.note.type = "text"; sb.note.placeholder = "note for this revision (optional)"; sb.note.setAttribute("aria-label", "Revision note");
  sb.save = button("Save revision", () => act(() => save(false)));
  sb.saveNew = button("Save as new session", () => act(() => save(true)), "ghost");
  sb.list = el("select"); sb.list.setAttribute("aria-label", "Saved sessions");
  sb.rev = el("select"); sb.rev.setAttribute("aria-label", "Revision");
  sb.list.addEventListener("change", () => act(pickSession));
  sb.rev.addEventListener("change", paintSession);
  sb.open = button("Open", () => act(() => openSession(sb.list.value, +sb.rev.value || null)), "ghost");
  sb.delRev = button("Delete revision", () => act(deleteRevision), "danger");
  sb.delSess = button("Delete session", () => act(deleteWholeSession), "danger");
  sb.files = el("p", "hint");
  const attachIn = fileInput(".csv,.txt,text/csv", attachFile);
  const importIn = fileInput(".json,application/json", importFile);
  sb.attach = button("Attach input file…", () => attachIn.click(), "ghost");
  sb.export = button("Export…", () => act(exportSession), "ghost");
  sb.import = button("Import…", () => importIn.click(), "ghost");
  sb.fromDeck = button("New session from input_deck.yaml", () => act(importDeck), "ghost");
  sb.msg = el("p", "status-line"); sb.msg.setAttribute("role", "status");
  panel.append(sb.state, sb.msg,
    el("div", "group-title", "Save"), row(sb.name, sb.note), row(sb.save, sb.saveNew),
    el("div", "group-title", "Open a saved session"), row(sb.list, sb.rev), row(sb.open, sb.delRev, sb.delSess),
    el("div", "group-title", "Input files & backup"), sb.files,
    el("p", "hint", "The file-name fields (past reassessments and monthly temperatures, both in section 6) name a file; a session stores those files with each revision. To use a new file, attach it here and type its name in the field. Export saves the open revision (inputs + files) as one JSON file; Import opens such a file as a new session."),
    row(sb.attach, sb.export, sb.import, sb.fromDeck));
  host.append(panel);
}

export function paintSession() {
  paintAppBar();
  if (!sb.state) return;
  const s = srv.session;
  sb.state.textContent = "";
  if (!s) sb.state.append("These inputs aren't a saved session yet (they start as input_deck.yaml's values). Name them and save, or open a saved session.");
  else sb.state.append("Open: ", el("b", null, s.name), " · ", el("code", null, s.session_id), " · revision " + s.revision + " · saved " + fmtTime(s.saved) + (s.note ? " · “" + s.note + "”" : ""));
  if (srv.dirty) sb.state.append(" ", el("span", "pill warn", "unsaved changes"));
  sb.save.disabled = !s;
  sb.save.title = s ? "Saves the current inputs as revision " + (Math.max(...s.revisions.map((r) => r.revision)) + 1) + " of " + s.session_id : "Nothing to add a revision to yet: save as a new session";
  sb.export.disabled = !s;
  const picked = !!sb.list.value;
  sb.open.disabled = sb.delSess.disabled = !picked;
  sb.delRev.disabled = !picked || !sb.rev.value;
  const pend = Object.keys(srv.pendingFiles);
  sb.files.textContent = (s ? "Input files in this revision: " + (s.files.length ? s.files.join(", ") : "none")
    : "Input files: taken from workspace/inputs/files when first saved") + (pend.length ? " · attached, saved with the next save: " + pend.join(", ") : "");
}

export function setUrl() {
  const q = srv.session ? "?session=" + enc(srv.session.session_id) + "&revision=" + srv.session.revision : "";
  history.replaceState(null, "", location.pathname + q + location.hash);
}

export async function loadSessionList() {
  srv.sessions = (await api("GET", "/sessions")).sessions;
  const keep = sb.list.value || (srv.session && srv.session.session_id);
  sb.list.textContent = "";
  if (!srv.sessions.length) sb.list.append(new Option("no saved sessions", ""));
  srv.sessions.forEach((x) => sb.list.append(new Option(x.name + " · " + x.session_id + " · " + x.revisions + (x.revisions === 1 ? " revision" : " revisions"), x.session_id)));
  if (keep && srv.sessions.some((x) => x.session_id === keep)) sb.list.value = keep;
  await pickSession();
}

export async function pickSession() {
  const id = sb.list.value;
  sb.rev.textContent = "";
  if (id) {
    const s = await api("GET", "/sessions/" + enc(id));
    s.revisions.forEach((r) => sb.rev.append(new Option("revision " + r.revision + " · " + fmtTime(r.saved) + (r.note ? " · " + r.note : ""), r.revision)));
    if (srv.session && srv.session.session_id === id) sb.rev.value = String(srv.session.revision);
  }
  paintSession();
}

// Swaps the inputs and rebuilds the input pages; inputs the page can't render are refused (the current ones kept).
export function applyInputs(inputs) {
  const before = JSON.parse(JSON.stringify(deck));
  replaceDeck(inputs);
  try { buildSections(); }
  catch (e) {
    replaceDeck(before);
    if (Object.keys(before).length) buildSections();
    throw new Error("This page can't show those inputs (" + e.message + "); kept the current ones.");
  }
}

export async function openSession(id, revision, force) {
  if (!id) return;
  if (srv.dirty && !force && !confirm("Open " + id + "? Unsaved changes to the current inputs will be lost.")) return;
  const s = await api("GET", "/sessions/" + enc(id) + (revision ? "?revision=" + revision : ""));
  applyInputs(s.inputs);
  delete s.inputs;
  srv.session = s; srv.dirty = false; srv.pendingFiles = {}; srv.checked = false;
  sb.name.value = s.name; sb.note.value = "";
  sb.list.value = id;
  setUrl();
  await loadSessionList();
  validateNow();
  say(sb.msg, "Opened " + s.name + ", revision " + s.revision + ".");
}

export async function save(asNew) {
  const s0 = srv.session;
  const name = sb.name.value.trim() || (s0 ? s0.name : "") || "Untitled session";
  const body = { name, inputs: deck, note: sb.note.value.trim() || null };
  if (!asNew && s0) body.session_id = s0.session_id;
  if (s0) { body.files_from_session = s0.session_id; body.files_from_revision = s0.revision; }
  if (Object.keys(srv.pendingFiles).length) body.files = srv.pendingFiles;
  const r = await api("POST", "/sessions", body);
  const s = await api("GET", "/sessions/" + enc(r.session_id) + "?revision=" + r.revision);
  delete s.inputs;
  srv.session = s; srv.dirty = false; srv.pendingFiles = {};
  sb.name.value = s.name; sb.note.value = "";
  sb.list.value = "";
  setUrl();
  await loadSessionList();
  say(sb.msg, "Saved " + s.name + " (" + s.session_id + "), revision " + s.revision + ".");
}

export async function deleteRevision() {
  const id = sb.list.value, rev = +sb.rev.value;
  if (!id || !rev || !confirm("Delete revision " + rev + " of " + id + "? This can't be undone (runs made from it keep their own copy of the inputs).")) return;
  await api("DELETE", "/sessions/" + enc(id) + "?revision=" + rev);
  if (srv.session && srv.session.session_id === id && srv.session.revision === rev) { srv.session = null; srv.dirty = true; setUrl(); }
  else if (srv.session && srv.session.session_id === id) srv.session.revisions = srv.session.revisions.filter((r) => r.revision !== rev);
  await loadSessionList();
  say(sb.msg, "Deleted revision " + rev + " of " + id + ".");
}

export async function deleteWholeSession() {
  const id = sb.list.value;
  if (!id || !confirm("Delete session " + id + " and every revision of it? This can't be undone (runs made from it keep their own copy of the inputs).")) return;
  await api("DELETE", "/sessions/" + enc(id));
  if (srv.session && srv.session.session_id === id) { srv.session = null; srv.dirty = true; setUrl(); }
  sb.list.value = "";
  await loadSessionList();
  say(sb.msg, "Deleted session " + id + ".");
}

export async function exportSession() {
  const s = srv.session;
  if (!s) throw new Error("Save the inputs as a session first: Export saves a saved revision.");
  const doc = await api("GET", "/sessions/" + enc(s.session_id) + "/export?revision=" + s.revision);
  const a = el("a");
  a.href = URL.createObjectURL(new Blob([JSON.stringify(doc, null, 2)], { type: "application/json" }));
  a.download = s.session_id + "-rev" + s.revision + ".json";
  document.body.append(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(a.href), 5000);
  say(sb.msg, "Exported revision " + s.revision + " of " + s.session_id + (srv.dirty ? " (the saved revision: your unsaved changes aren't in it)." : "."));
}

export async function importFile(f) {
  let doc;
  try { doc = JSON.parse(await f.text()); } catch (e) { throw new Error(f.name + " isn't a JSON file."); }
  const r = await api("POST", "/sessions/import", { document: doc });
  await openSession(r.session_id, r.revision);
}

export async function importDeck() {
  const r = await api("POST", "/sessions/import-deck");
  await openSession(r.session_id, r.revision);
}

export async function attachFile(f) {
  const b64 = await new Promise((ok, bad) => {
    const rd = new FileReader();
    rd.onload = () => ok(String(rd.result).split(",")[1] || "");
    rd.onerror = () => bad(rd.error);
    rd.readAsDataURL(f);
  });
  srv.pendingFiles[f.name] = b64;
  srv.dirty = true;
  paintSession();
  say(sb.msg, f.name + " attached: it's stored with the next save, if a file-name field names it.");
}
