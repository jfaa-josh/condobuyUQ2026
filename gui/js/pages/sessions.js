// Sessions (the inputs store, sessions.py) and the shipped examples (presets.py): the Sessions page (save, open any
// revision or an example, delete a revision, pick sessions to delete, input files, export, import) and the app bar shown on every page (what's open ·
// unsaved flag · check status · Save). An example opens READ-ONLY: saving makes a new session; only the Developer
// page writes example files.

import { api, enc } from "../core/api.js";
import { button, el, row, say } from "../core/dom.js";
import { fmtTime } from "../core/format.js";
import { confirmDialog, pickTable } from "../core/pick.js";
import { deck, replaceDeck } from "../core/state.js";
import { validateNow } from "./check.js";
import { paintPresets } from "./developer.js";
import { buildSections } from "./inputs.js";

export const srv = {
  boot: null,        // this server process's boot id (GET /api/health), written into the address by setUrl
  session: null,     // the saved revision the inputs came from: {session_id, revision, name, saved, note, files, revisions}
  example: null,     // or the shipped example they came from (read-only): {example_id, name, files}
  examples: [],      // every shipped example: [{example_id, name, description}]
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
  const s = srv.session, x = srv.example, n = srv.errors.length;
  ab.label.textContent = s ? s.name + " · revision " + s.revision : x ? x.name + " · read-only" : "Unsaved inputs (not a session yet)";
  ab.label.title = s ? s.session_id + ", saved " + fmtTime(s.saved)
    : x ? "A shipped example: saving makes a new session (the example itself never changes)" : "Starts from the default inputs (generic placeholders)";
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
  say(sb.msg, srv.example ? "An example is read-only: name your copy, then “Save as new session”." : "Name the inputs, then “Save as new session”.");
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
  sb.exList = el("select"); sb.exList.setAttribute("aria-label", "Examples");
  sb.exList.addEventListener("change", paintSession);
  sb.exOpen = button("Open example", () => act(() => openExample(sb.exList.value)), "ghost");
  sb.exDesc = el("p", "hint");
  sb.files = el("p", "hint");
  const attachIn = fileInput(".csv,.txt,text/csv", attachFile);
  const importIn = fileInput(".json,application/json", importFile);
  sb.attach = button("Attach input file…", () => attachIn.click(), "ghost");
  sb.export = button("Export…", () => act(exportSession), "ghost");
  sb.import = button("Import…", () => importIn.click(), "ghost");
  sb.msg = el("p", "status-line"); sb.msg.setAttribute("role", "status");
  sb.manage = el("div", "stack-sm");
  sb.delPicked = button("Delete selected", () => act(deletePickedSessions), "danger");
  panel.append(sb.state, sb.msg,
    el("div", "group-title", "Save"), row(sb.name, sb.note), row(sb.save, sb.saveNew),
    el("div", "group-title", "Open a saved session"), row(sb.list, sb.rev), row(sb.open, sb.delRev),
    el("div", "group-title", "Open an example"), row(sb.exList, sb.exOpen), sb.exDesc,
    el("p", "hint", "Examples are complete, realistic inputs that ship with the program. One opens read-only: change anything you like, then “Save as new session” keeps your copy (with the example's input files); the example itself never changes."),
    el("div", "group-title", "Input files & backup"), sb.files,
    el("p", "hint", "The file-name fields (past reassessments and monthly temperatures, both in section 6) name a file; a session stores those files with each revision. To use a new file, attach it here and type its name in the field. Export saves the open revision (inputs + files) as one JSON file; Import opens such a file as a new session."),
    row(sb.attach, sb.export, sb.import),
    el("div", "group-title", "Delete sessions"),
    el("p", "hint", "Tick the sessions to delete (or click a row; Ctrl+click adds or removes one, Shift+click picks a range), then “Delete selected”. A session goes with every revision and its input files; runs made from it keep their own copy of the inputs."),
    sb.manage, row(sb.delPicked));
  host.append(panel);
}

export function paintSession() {
  paintAppBar();
  if (!sb.state) return;
  const s = srv.session, x = srv.example;
  sb.state.textContent = "";
  if (x && !s) sb.state.append("Open: ", el("b", null, x.name), " (read-only: “Save as new session” keeps your copy).");
  else if (!s) sb.state.append("These inputs aren't a saved session yet: they start as the default inputs (generic placeholders to fill in). Fill them in and save, or open a saved session or an example.");
  else sb.state.append("Open: ", el("b", null, s.name), " · ", el("code", null, s.session_id), " · revision " + s.revision + " · saved " + fmtTime(s.saved) + (s.note ? " · “" + s.note + "”" : ""));
  if (srv.dirty) sb.state.append(" ", el("span", "pill warn", "unsaved changes"));
  sb.save.disabled = !s;
  sb.save.title = s ? "Saves the current inputs as revision " + (Math.max(...s.revisions.map((r) => r.revision)) + 1) + " of " + s.session_id : "Nothing to add a revision to yet: save as a new session";
  sb.export.disabled = !s;
  const picked = !!sb.list.value;
  sb.open.disabled = !picked;
  sb.delRev.disabled = !picked || !sb.rev.value;
  const pend = Object.keys(srv.pendingFiles);
  sb.files.textContent = (s ? "Input files in this revision: " + (s.files.length ? s.files.join(", ") : "none")
    : x ? "Input files of this example: " + (x.files.length ? x.files.join(", ") : "none") + " (copied into a new session when you save)"
    : "Input files: attach them here (or put them in workspace/inputs/files)") + (pend.length ? " · attached, saved with the next save: " + pend.join(", ") : "");
  sb.exOpen.disabled = !sb.exList.value;
  const picked_ex = srv.examples.find((e) => e.example_id === sb.exList.value);
  sb.exDesc.textContent = picked_ex ? picked_ex.description : "";
}

// The open session or example in the address, with the server's boot id: a reload reopens it only while this server
// process runs (app.js boot).
export function setUrl() {
  const boot = srv.boot ? "&boot=" + enc(srv.boot) : "";
  const q = srv.session ? "?session=" + enc(srv.session.session_id) + "&revision=" + srv.session.revision + boot
    : srv.example ? "?example=" + enc(srv.example.example_id) + boot : "";
  history.replaceState(null, "", location.pathname + q + location.hash);
}

export async function loadSessionList() {
  srv.sessions = (await api("GET", "/sessions")).sessions;
  const keep = sb.list.value || (srv.session && srv.session.session_id);
  sb.list.textContent = "";
  if (!srv.sessions.length) sb.list.append(new Option("no saved sessions", ""));
  srv.sessions.forEach((x) => sb.list.append(new Option(x.name + " · " + x.session_id + " · " + x.revisions + (x.revisions === 1 ? " revision" : " revisions"), x.session_id)));
  if (keep && srv.sessions.some((x) => x.session_id === keep)) sb.list.value = keep;
  paintSessionTable();
  await pickSession();
}

// The pick table of every saved session (Delete sessions).
export function paintSessionTable() {
  sb.manage.textContent = "";
  const paintButton = (ids) => { sb.delPicked.disabled = !ids.length; sb.delPicked.textContent = ids.length ? "Delete selected (" + ids.length + ")" : "Delete selected"; };
  if (!srv.sessions.length) { sb.picker = null; paintButton([]); sb.manage.append(el("p", "hint", "No saved sessions.")); return; }
  const open = srv.session && srv.session.session_id;
  sb.picker = pickTable([["Name"], ["Session"], ["Revisions", true], ["Last saved"]],
    srv.sessions.map((s) => ({ id: s.session_id, label: s.name,
      cells: [s.session_id === open ? s.name + " (open)" : s.name, s.session_id, String(s.revisions), fmtTime(s.saved)] })),
    paintButton);
  sb.manage.append(sb.picker.node);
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
  srv.session = s; srv.example = null; srv.dirty = false; srv.pendingFiles = {}; srv.checked = false;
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
  else if (srv.example) body.files_from_example = srv.example.example_id;
  if (Object.keys(srv.pendingFiles).length) body.files = srv.pendingFiles;
  const r = await api("POST", "/sessions", body);
  const s = await api("GET", "/sessions/" + enc(r.session_id) + "?revision=" + r.revision);
  delete s.inputs;
  srv.session = s; srv.example = null; srv.dirty = false; srv.pendingFiles = {};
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

export async function deletePickedSessions() {
  const ids = sb.picker ? sb.picker.picked() : [];
  if (!ids.length) return;
  const n = ids.length, many = n === 1 ? "session" : n + " sessions";
  const items = ids.map((id) => { const s = srv.sessions.find((x) => x.session_id === id);
    return s ? s.name + " · " + id + " · " + s.revisions + (s.revisions === 1 ? " revision" : " revisions") : id; });
  const openGoes = srv.session && ids.includes(srv.session.session_id);
  const ok = await confirmDialog({ title: "Delete " + many + "?",
    message: "Each goes with every revision and its input files. This can't be undone. Runs made from them keep their own copy of the inputs."
      + (openGoes ? " The open session is one of them: its inputs stay on screen, unsaved." : ""),
    items, confirm: "Delete " + many });
  if (!ok) return;
  const r = await api("POST", "/sessions/delete", { session_ids: ids });
  if (openGoes) { srv.session = null; srv.dirty = true; setUrl(); }
  if (ids.includes(sb.list.value)) sb.list.value = "";
  await loadSessionList();
  say(sb.msg, "Deleted " + (r.deleted === 1 ? "1 session" : r.deleted + " sessions") + " (" + r.deleted_revisions + (r.deleted_revisions === 1 ? " revision)." : " revisions)."));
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

export async function loadExampleList() {
  srv.examples = (await api("GET", "/examples")).examples;
  const keep = sb.exList.value || (srv.example && srv.example.example_id);
  sb.exList.textContent = "";
  if (!srv.examples.length) sb.exList.append(new Option("no examples", ""));
  srv.examples.forEach((x) => sb.exList.append(new Option(x.name, x.example_id)));
  if (keep && srv.examples.some((x) => x.example_id === keep)) sb.exList.value = keep;
  paintSession();
  paintPresets();
}

// Opens a shipped example as read-only inputs (nothing is saved until "Save as new session").
export async function openExample(id, force) {
  if (!id) return;
  if (srv.dirty && !force && !confirm("Open this example? Unsaved changes to the current inputs will be lost.")) return;
  const x = await api("GET", "/examples/" + enc(id));
  applyInputs(x.inputs);
  srv.session = null; srv.example = { example_id: x.example_id, name: x.name, files: x.files };
  srv.dirty = false; srv.pendingFiles = {}; srv.checked = false;
  sb.name.value = x.name.replace(/^Example:\s*/i, "") + " (my copy)"; sb.note.value = "";
  sb.list.value = ""; sb.exList.value = id;
  setUrl();
  await pickSession();
  validateNow();
  say(sb.msg, "Opened " + x.name + " (read-only).");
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
