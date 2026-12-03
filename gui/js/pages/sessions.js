// Sessions (the inputs store, sessions.py) and the shipped examples (presets.py): the Sessions page (save the open
// inputs; one list of saved sessions, each opened from its row; the examples; and, folded away, deleting and backups)
// and the app bar shown on every page (what's open · unsaved flag · problems · Save · Run). An example opens READ-ONLY:
// saving makes a new session; only the Developer page writes example files.

import { api, enc } from "../core/api.js";
import { button, el, fileInput, labelled, row, say } from "../core/dom.js";
import { fmtTime } from "../core/format.js";
import { confirmDialog, pickTable } from "../core/pick.js";
import { deck, replaceDeck } from "../core/state.js";
import { blocksSave, check, countProblems, goTo, goToNextProblem, problemWords, validateNow } from "./check.js";
import { paintPresets } from "./developer.js";
import { buildSections } from "./inputs.js";
import { paintRunNames } from "./results.js";
import { openJob, startRun } from "./run.js";
import { paintStart } from "./start.js";

export const srv = {
  boot: null,        // this server process's boot id (GET /api/health), written into the address by setUrl
  session: null,     // the saved revision the inputs came from: {session_id, revision, name, saved, note, files, revisions}
  example: null,     // or the shipped example they came from (read-only): {example_id, name, files}
  examples: [],      // every shipped example: [{example_id, name, description}]
  dirty: false,      // the inputs changed since that revision (or were never saved)
  pendingFiles: {},  // {filename: base64} attached here, saved with the next save
  checked: false,    // a server check has come back since the inputs were loaded
  errors: [],        // the last server check: [{path, message, preflight?}] (preflight: found when a run was started)
  sessions: []
};
export const sb = {};  // Sessions-page elements
export const ab = {};  // app-bar elements

// Runs an action; a failure is reported on the Sessions page.
export async function act(fn) {
  say(sb.msg, "");
  try { await fn(); } catch (e) {
    say(sb.msg, e.message, true);
    if (!(e instanceof RejectedValue)) location.hash = "#/sessions";  // a rejected value is already on screen
  }
}

const plural = (n, word) => n + " " + word + (n === 1 ? "" : "s");

// Asks before losing unsaved changes; true = go ahead.
async function okToLose(what) {
  if (!srv.dirty) return true;
  return confirmDialog({ title: what + "?", message: "Your unsaved changes to the current inputs will be lost.", confirm: "Lose the changes", cancel: "Keep editing" });
}

// --- App bar ----------------------------------------------------------------------------------------------------
export function renderAppBar(host) {
  ab.label = el("span", "name");
  ab.dirty = el("span", "pill warn", "unsaved changes");
  ab.check = el("button", "pill neutral", "checking…"); ab.check.type = "button";
  ab.check.addEventListener("click", goToNextProblem);
  ab.job = el("a", "pill neutral"); ab.job.href = "#/run"; ab.job.hidden = true; ab.job.setAttribute("role", "status");
  ab.job.addEventListener("click", openJob);
  ab.save = button("Save", () => act(quickSave), "ghost");
  ab.run = button("Run", startRun); ab.run.disabled = true;
  host.append(ab.label, ab.dirty, ab.check, ab.job, ab.save, ab.run);
  paintAppBar();
}

export function paintAppBar() {
  if (!ab.label) return;
  const s = srv.session, x = srv.example, n = countProblems(), any = n.fix + n.fill > 0;
  ab.label.textContent = s ? s.name + " · revision " + s.revision : x ? x.name + " · read-only" : "New inputs, not saved yet";
  ab.label.title = s ? s.session_id + ", saved " + fmtTime(s.saved)
    : x ? "A shipped example: saving makes your own copy (the example itself never changes)" : "Not saved as a session yet";
  ab.dirty.hidden = !srv.dirty;
  ab.check.className = "pill " + (n.fix ? "bad" : !srv.checked ? "neutral" : any ? "warn" : "ok");
  ab.check.textContent = n.fix || (srv.checked && any) ? problemWords(n) : !srv.checked ? "checking…" : "✓ ready to run";
  ab.check.disabled = !any;
  ab.check.title = any ? "Go to the next one" : "";
  ab.save.textContent = s ? "Save" : "Save as…";
  ab.save.title = s ? "Save the inputs as a new revision of " + s.name : "Name the inputs and save them as a session";
}

// Save from the app bar: a new revision of the open session, or (no session yet) to the Sessions page to name it.
export async function quickSave() {
  if (srv.session) { await save(false); return; }
  refuseRejected();
  location.hash = "#/sessions";
  sb.name.focus();
  say(sb.msg, srv.example ? "Name your copy, then “Save as a new session”." : "Name the inputs, then “Save as a new session”.");
}

// A value the page rejected isn't in the inputs, so a save would quietly store the old one: refuse, and show it.
function refuseRejected() {
  if (!blocksSave()) return;
  const p = check.problems.find((x) => x.input);
  goTo(p.field || p.section, p.input);
  throw new RejectedValue("Not saved: fix " + p.text);
}
class RejectedValue extends Error {}

// --- Sessions page ----------------------------------------------------------------------------------------------
function panel(title, ...kids) {
  const p = el("div", "panel sess");
  p.append(el("h2", "panel-title", title), ...kids);
  return p;
}

export function renderSessionsPage(host) {
  sb.state = el("p", "status-line");
  sb.msg = el("p", "status-line"); sb.msg.setAttribute("role", "status");
  sb.name = el("input"); sb.name.type = "text"; sb.name.id = "sess-name"; sb.name.placeholder = "e.g. Keystone one-bedroom";
  sb.note = el("input"); sb.note.type = "text"; sb.note.id = "sess-note"; sb.note.placeholder = "optional";
  sb.save = button("Save", () => act(() => save(false)));
  sb.saveNew = button("Save as a new session", () => act(() => save(true)), "ghost");
  const names = el("div", "fields"); names.append(labelled("Session name", sb.name), labelled("Note for this revision", sb.note));
  sb.files = el("p", "hint");

  sb.list = el("div", "stack-sm");
  sb.exList = el("div", "stack-sm");
  const blank = button("Start blank", () => act(async () => { if (await openBlank() !== false) location.hash = "#/inputs/scenario"; }), "ghost");

  // Managing: deleting and backups, folded away.
  const manage = el("details", "panel fold");
  sb.export = button("Export the open session…", () => act(exportSession), "ghost");
  const importIn = fileInput(".json,application/json", (f) => act(() => importFile(f)));
  sb.import = button("Import a session file…", () => importIn.click(), "ghost");
  sb.manage = el("div", "stack-sm");
  sb.delPicked = button("Delete selected", () => act(deletePickedSessions), "danger");
  sb.revOf = el("select"); sb.revOf.id = "sess-rev-of"; sb.revOf.addEventListener("change", () => act(pickRevisions));
  sb.rev = el("select"); sb.rev.id = "sess-rev";
  sb.delRev = button("Delete this revision", () => act(deleteRevision), "danger");
  const revs = el("div", "fields"); revs.append(labelled("Session", sb.revOf), labelled("Revision", sb.rev));
  manage.append(el("summary", null, "Manage: back up, import and delete"),
    el("h3", "group-title", "Back up"),
    el("p", "hint", "Export saves the open revision and its files as one file. Import opens such a file as a new session."), row(sb.export, sb.import, importIn),
    el("h3", "group-title", "Delete sessions"),
    el("p", "hint", "Tick sessions, or click rows (Ctrl+click adds one, Shift+click picks a range). Every revision and file of a session goes with it; runs made from it keep their own copy of the inputs."),
    sb.manage, row(sb.delPicked),
    el("h3", "group-title", "Delete one revision"), revs, row(sb.delRev));

  host.append(panel("Open now", sb.state, sb.msg, names, row(sb.save, sb.saveNew), sb.files),
    panel("Saved sessions", sb.list),
    panel("Examples and blank inputs", sb.exList, row(blank)), manage);
}

export function paintSession() {
  paintAppBar();
  if (!sb.state) return;
  const s = srv.session, x = srv.example;
  sb.state.textContent = "";
  if (x && !s) sb.state.append(el("b", null, x.name), ". An example is read-only: save it as a new session to keep your copy.");
  else if (!s) sb.state.append("These inputs aren't saved yet. Give them a name and save them as a new session.");
  else sb.state.append(el("b", null, s.name), " · revision " + s.revision + " · saved " + fmtTime(s.saved) + (s.note ? " · “" + s.note + "”" : ""));
  if (srv.dirty) sb.state.append(" ", el("span", "pill warn", "unsaved changes"));
  sb.save.hidden = !s;
  sb.save.title = s ? "Saves the current inputs as revision " + (Math.max(...s.revisions.map((r) => r.revision)) + 1) + " of " + s.name : "";
  sb.saveNew.classList.toggle("ghost", !!s);
  sb.export.disabled = !s;
  const pend = Object.keys(srv.pendingFiles), have = s ? s.files : x ? x.files : [];
  sb.files.textContent = (have.length ? "Files: " + have.join(", ") + ". " : "") + (pend.length ? "Attached, kept with the next save: " + pend.join(", ") + "." : "");
  sb.files.hidden = !sb.files.textContent;
}

// Where the file an input names stands (shown under the file fields).
export function inputFileStatus(name) {
  if (!name) return "";
  if (name in srv.pendingFiles) return "Attached. It's kept with the next save.";
  const have = srv.session ? srv.session.files : srv.example ? srv.example.files : [];
  if (have.includes(name)) return srv.session ? "Saved with this session." : "Comes with this example.";
  return "Not attached yet. Attach it here, or put it in workspace/inputs/files.";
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
  paintSessionList();
  paintSessionTable();
  paintStart();
  paintRunNames();
  const keep = sb.revOf.value || (srv.session && srv.session.session_id);
  sb.revOf.textContent = "";
  if (!srv.sessions.length) sb.revOf.append(new Option("no saved sessions", ""));
  srv.sessions.forEach((x) => sb.revOf.append(new Option(x.name + " (" + plural(x.revisions, "revision") + ")", x.session_id)));
  if (keep && srv.sessions.some((x) => x.session_id === keep)) sb.revOf.value = keep;
  await pickRevisions();
  paintSession();
}

// Every saved session, with Open on its row; "All revisions" lists them, each with its own Open.
function paintSessionList() {
  sb.list.textContent = "";
  if (!srv.sessions.length) { sb.list.append(el("p", "hint", "None yet.")); return; }
  const open = srv.session && srv.session.session_id;
  srv.sessions.forEach((s) => {
    const item = el("div", "list-row"), text = el("div", "list-text"), name = el("b", null, s.name);
    text.append(name, el("span", "hint", plural(s.revisions, "revision") + " · saved " + fmtTime(s.saved)), el("code", "f-key tech", s.session_id));
    if (s.session_id === open) name.append(" ", el("span", "pill ok", "open"));
    const bar = el("div", "list-actions"), older = el("div", "list-older"); older.hidden = true;
    if (s.revisions > 1) {
      const more = button("All revisions", async () => {
        older.hidden = !older.hidden;
        if (older.hidden || older.children.length) return;
        act(async () => {
          const full = await api("GET", "/sessions/" + enc(s.session_id));
          full.revisions.forEach((r) => {
            const line = el("div", "list-row sub"), t = el("div", "list-text");
            t.append(el("span", null, "Revision " + r.revision + (r.note ? " · “" + r.note + "”" : "")), el("span", "hint", "saved " + fmtTime(r.saved)));
            line.append(t, button("Open", () => act(() => openSession(s.session_id, r.revision)), "ghost"));
            older.append(line);
          });
        });
      }, "ghost");
      bar.append(more);
    }
    bar.append(button("Open", () => act(() => openSession(s.session_id, null))));
    item.append(text, bar);
    sb.list.append(item, older);
  });
}

function paintExamples() {
  sb.exList.textContent = "";
  if (!srv.examples.length) sb.exList.append(el("p", "hint", "No examples."));
  srv.examples.forEach((x) => {
    const item = el("div", "list-row"), text = el("div", "list-text"), bar = el("div", "list-actions");
    text.append(el("b", null, x.name), el("span", "hint", x.description));
    bar.append(button("Open", () => act(() => openExample(x.example_id))));
    item.append(text, bar); sb.exList.append(item);
  });
}

// The pick table of every saved session (Manage).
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

// The revisions of the session picked under "Delete one revision".
export async function pickRevisions() {
  const id = sb.revOf.value;
  sb.rev.textContent = "";
  sb.delRev.disabled = !id;
  if (!id) return;
  const s = await api("GET", "/sessions/" + enc(id));
  if (id !== sb.revOf.value) return;  // a newer choice won while this one loaded
  s.revisions.forEach((r) => sb.rev.append(new Option("revision " + r.revision + " · " + fmtTime(r.saved) + (r.note ? " · " + r.note : ""), r.revision)));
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

// What's open changed: forget the old checks and attached files, and look again.
async function opened() {
  srv.dirty = false; srv.pendingFiles = {}; srv.checked = false; srv.errors = [];
  setUrl();
  buildSections();  // now that srv says what's open (the file fields show where each file stands)
  await loadSessionList();
  validateNow();
}

// The open* functions return false when the user chose to keep their unsaved changes.
export async function openSession(id, revision, force) {
  if (!id) return false;
  if (!force && !(await okToLose("Open this session"))) return false;
  const s = await api("GET", "/sessions/" + enc(id) + (revision ? "?revision=" + revision : ""));
  applyInputs(s.inputs);
  delete s.inputs;
  srv.session = s; srv.example = null;
  sb.name.value = s.name; sb.note.value = "";
  await opened();
  say(sb.msg, "Opened " + s.name + ", revision " + s.revision + ".");
  return true;
}

// Opens a shipped example as read-only inputs (nothing is saved until "Save as a new session").
export async function openExample(id, force) {
  if (!id) return false;
  if (!force && !(await okToLose("Open this example"))) return false;
  const x = await api("GET", "/examples/" + enc(id));
  applyInputs(x.inputs);
  srv.session = null; srv.example = { example_id: x.example_id, name: x.name, files: x.files };
  sb.name.value = x.name.replace(/^Example:\s*/i, "") + " (my copy)"; sb.note.value = "";
  await opened();
  say(sb.msg, "Opened " + x.name + ".");
  return true;
}

// Back to the default inputs (blank placeholders).
export async function openBlank(force) {
  if (!force && !(await okToLose("Start with blank inputs"))) return false;
  applyInputs((await api("GET", "/defaults")).inputs);
  srv.session = null; srv.example = null;
  sb.name.value = ""; sb.note.value = "";
  await opened();
  say(sb.msg, "Started with blank inputs.");
  return true;
}

export async function save(asNew) {
  refuseRejected();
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
  setUrl();
  await loadSessionList();
  say(sb.msg, "Saved " + s.name + ", revision " + s.revision + ".");
}

export async function deleteRevision() {
  const id = sb.revOf.value, rev = +sb.rev.value, s = srv.sessions.find((x) => x.session_id === id);
  if (!id || !rev) return;
  const ok = await confirmDialog({ title: "Delete revision " + rev + " of " + (s ? s.name : id) + "?",
    message: "This can't be undone. Runs made from it keep their own copy of the inputs.", confirm: "Delete the revision" });
  if (!ok) return;
  await api("DELETE", "/sessions/" + enc(id) + "?revision=" + rev);
  if (srv.session && srv.session.session_id === id && srv.session.revision === rev) { srv.session = null; srv.dirty = true; setUrl(); }
  else if (srv.session && srv.session.session_id === id) srv.session.revisions = srv.session.revisions.filter((r) => r.revision !== rev);
  await loadSessionList();
  say(sb.msg, "Deleted revision " + rev + " of " + (s ? s.name : id) + ".");
}

export async function deletePickedSessions() {
  const ids = sb.picker ? sb.picker.picked() : [];
  if (!ids.length) return;
  const many = ids.length === 1 ? "session" : ids.length + " sessions";
  const items = ids.map((id) => { const s = srv.sessions.find((x) => x.session_id === id); return s ? s.name + " · " + id + " · " + plural(s.revisions, "revision") : id; });
  const openGoes = srv.session && ids.includes(srv.session.session_id);
  const ok = await confirmDialog({ title: "Delete " + many + "?",
    message: "Each goes with every revision and its input files. This can't be undone. Runs made from them keep their own copy of the inputs."
      + (openGoes ? " The open session is one of them: its inputs stay on screen, unsaved." : ""),
    items, confirm: "Delete " + many });
  if (!ok) return;
  const r = await api("POST", "/sessions/delete", { session_ids: ids });
  if (openGoes) { srv.session = null; srv.dirty = true; setUrl(); }
  await loadSessionList();
  say(sb.msg, "Deleted " + plural(r.deleted, "session") + " (" + plural(r.deleted_revisions, "revision") + ").");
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
  say(sb.msg, "Exported revision " + s.revision + " of " + s.name + (srv.dirty ? " (the saved revision: your unsaved changes aren't in it)." : "."));
}

export async function importFile(f) {
  if (!(await okToLose("Import " + f.name))) return;
  let doc;
  try { doc = JSON.parse(await f.text()); } catch (e) { throw new Error(f.name + " isn't a session file."); }
  const r = await api("POST", "/sessions/import", { document: doc });
  await openSession(r.session_id, r.revision, true);
}

export async function loadExampleList() {
  srv.examples = (await api("GET", "/examples")).examples;
  paintExamples();
  paintStart();
  paintSession();
  paintPresets();
}

// Keeps a file chosen at a file field; it's stored with the next save.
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
}
