// Sessions (the inputs store, sessions.py) and the shipped examples (presets.py): the Sessions page (the current session;
// the saved ones, picked from a closed list, then opened or deleted; something new; export and import) and the app bar
// shown on every page (what's open, the problems, Save, Run). What's open has a color everywhere: saved, example or new
// (body data-open). An example opens READ-ONLY: saving makes a new session; only the Developer page writes example
// files. The GUI says "version" for a stored revision (the last few are kept).

import { api, enc } from "../core/api.js";
import { button, el, fileInput, row } from "../core/dom.js";
import { fmtWhen } from "../core/format.js";
import { confirmDialog, nameDialog, pickList } from "../core/pick.js";
import { deck, replaceDeck } from "../core/state.js";
import { toast } from "../core/toast.js";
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
  suggest: "",       // the name Save as offers when no session is open
  pendingFiles: {},  // {filename: base64} attached here, saved with the next save
  checked: false,    // a server check has come back since the inputs were loaded
  errors: [],        // the last server check: [{path, message, preflight?}] (preflight: found when a run was started)
  warnings: [],      // the last server check's warnings (never block): [{path, message}]
  sessions: []
};
export const sb = {};  // Sessions-page elements
export const ab = {};  // app-bar elements

// Runs an action; a failure pops up.
export async function act(fn) {
  try { await fn(); } catch (e) { toast(e.message, true); }
}

// Opens something, goes to Inputs and says so.
export function openAndShow(fn) {
  return act(async () => {
    if (await fn() === false) return;
    location.hash = "#/inputs/scenario";
    toast("Now open: " + openName());
    const chip = document.getElementById("appbar-session");
    chip.classList.remove("flash"); void chip.offsetWidth; chip.classList.add("flash");
  });
}

const openKind = () => srv.session ? "saved" : srv.example ? "example" : "new";
const exampleName = (x) => { const t = x.name.replace(/^Example:\s*/i, ""); return t[0].toUpperCase() + t.slice(1); };
const openName = () => srv.session ? srv.session.name : srv.example ? exampleName(srv.example) : "Untitled";
const isOlder = (s) => s.revision < Math.max(...s.revisions.map((r) => r.revision));

const plural = (n, word) => n + " " + word + (n === 1 ? "" : "s");

// Asks before losing unsaved changes; true = go ahead.
async function okToLose(what) {
  if (!srv.dirty) return true;
  return confirmDialog({ title: what + "?", message: "Your unsaved changes to the current inputs will be lost.", confirm: "Lose the changes", cancel: "Keep editing" });
}

// --- App bar ----------------------------------------------------------------------------------------------------
export function renderAppBar(host) {
  ab.open = el("a", "open-tag"); ab.open.href = "#/sessions"; ab.open.title = "Go to Sessions";
  ab.kind = el("span", "open-kind"); ab.label = el("span", "name");
  ab.open.append(ab.kind, ab.label);
  ab.dirty = el("span", "pill warn", "unsaved changes");
  ab.check = el("button", "pill neutral", "checking…"); ab.check.type = "button";
  ab.check.addEventListener("click", goToNextProblem);
  ab.job = el("a", "pill neutral"); ab.job.href = "#/run"; ab.job.hidden = true; ab.job.setAttribute("role", "status");
  ab.job.addEventListener("click", openJob);
  ab.save = button("Save", () => act(quickSave), "ghost");
  ab.run = button("Run", startRun); ab.run.disabled = true;
  host.append(ab.open, ab.dirty, ab.check, ab.job, ab.save, ab.run);
  paintAppBar();
}

export function paintAppBar() {
  if (!ab.label) return;
  const s = srv.session, n = countProblems(), any = n.fix + n.fill > 0;
  document.body.dataset.open = openKind();
  ab.kind.textContent = srv.example && !s ? "Current session (example)" : "Current session";
  ab.label.textContent = openName();
  ab.dirty.hidden = !srv.dirty;
  ab.check.className = "pill " + (n.fix ? "bad" : !srv.checked ? "neutral" : any ? "warn" : "ok");
  ab.check.textContent = n.fix || (srv.checked && any) ? problemWords(n) : !srv.checked ? "checking…" : "✓ ready to run";
  ab.check.disabled = !any;
  ab.check.title = any ? "Go to the next one" : "";
  ab.save.textContent = s ? "Save" : "Save as…";
  ab.save.disabled = !!s && !srv.dirty;
}

// Save from the app bar or the card: the open session, or (none yet) ask for a name.
export async function quickSave() { if (srv.session) await save(); else await saveAs(); }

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

const canPickPlace = "showSaveFilePicker" in window;  // Chrome and Edge ask where to put a file; others use Downloads

export function renderSessionsPage(host) {
  // The current session.
  const card = el("div", "open-card");
  sb.kind = el("h2", "open-kind"); sb.name = el("p", "open-name"); sb.when = el("p", "open-when"); sb.note = el("p", "open-when");
  sb.dirty = el("span", "pill warn", "unsaved changes");
  sb.save = button("Save", () => act(quickSave));
  sb.saveAs = button("Save as…", () => act(() => saveAs()), "ghost");
  sb.rename = button("Rename…", () => act(rename), "ghost");
  const actions = row(sb.save, sb.saveAs, sb.rename);
  card.append(sb.kind, sb.name, sb.when, sb.note, actions);

  // Saved sessions: pick from the list, then Open or Delete.
  sb.list = el("div", "pick-row");
  sb.open = button("Open", () => { const [id] = sb.picker.picked(); openAndShow(() => openSession(id, null)); });
  sb.del = button("Delete", () => act(deletePickedSessions), "danger-text");
  sb.older = button("Earlier versions", () => act(toggleOlder), "link"); sb.older.setAttribute("aria-expanded", "false");
  sb.olderList = el("div", "list-older");

  // Something new.
  sb.ex = el("select"); sb.ex.id = "sess-example"; sb.ex.setAttribute("aria-label", "Example");
  sb.ex.addEventListener("change", paintExamplePick);
  sb.exOpen = button("Open", () => openAndShow(() => openExample(sb.ex.value)));
  sb.exText = el("p", "hint");
  const exRow = el("div", "pick-row"); exRow.append(sb.ex, sb.exOpen);
  const blank = button("Start blank", () => openAndShow(() => openBlank()), "ghost");

  // Files.
  sb.export = button("Export current session…", () => act(exportSession), "ghost");
  sb.exportText = el("p", "hint");
  const importIn = fileInput(".json,application/json", (f) => openAndShow(() => importFile(f)));
  const files = el("div", "file-rows");
  files.append(sb.export, sb.exportText, button("Import a session…", () => importIn.click(), "ghost"),
    el("p", "hint", "Pick an exported file from any folder on this computer."), importIn);

  host.append(card, panel("Saved sessions", sb.list, sb.older, sb.olderList),
    panel("Start from an example, or blank", exRow, sb.exText, row(blank)),
    panel("Export and import", el("p", "hint", "To email a session, move it to another computer, or keep a spare copy."), files));
}

export function paintSession() {
  paintAppBar();
  if (!sb.kind) return;
  const s = srv.session, x = srv.example;
  sb.kind.textContent = x && !s ? "Current session (example)" : "Current session";
  sb.name.replaceChildren(openName(), ...(srv.dirty ? [sb.dirty] : []));
  sb.when.textContent = s ? (srv.dirty ? "Last saved " : "Saved ") + fmtWhen(s.saved) + (isOlder(s) ? " · an earlier version" : "")
    : x ? "Read-only. Save as… makes your own copy." : "Not saved yet";
  sb.note.textContent = s && s.note ? s.note : ""; sb.note.hidden = !sb.note.textContent;
  sb.save.hidden = !s; sb.save.disabled = !srv.dirty;
  sb.saveAs.className = "btn small" + (s ? " ghost" : "");
  sb.rename.hidden = !s;
  sb.export.disabled = !s;
  sb.exportText.textContent = !s ? "Save the session first." : canPickPlace ? "You choose the folder." : "The file goes to your browser's Downloads folder.";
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
  paintStart();
  paintRunNames();
  paintSession();
}

// The closed list of saved sessions, newest first, with Open and Delete for what's picked.
function paintSessionList() {
  const open = srv.session && srv.session.session_id, many = (n) => plural(n, "session") + " picked";
  sb.list.textContent = ""; closeOlder();
  if (!srv.sessions.length) { sb.picker = null; sb.older.hidden = true; sb.list.append(el("p", "hint", "None yet.")); return; }
  sb.picker = pickList([["Name", false, true], ["Saved"]],
    srv.sessions.map((s) => {
      const name = el("span", null, s.name);
      if (s.session_id === open) name.append(" ", el("span", "pill ok", "open now"));
      if (s.note) name.append(el("span", "hint block", s.note));
      return { id: s.session_id, label: s.name, cells: [name, fmtWhen(s.saved)] };
    }), paintPicked, { placeholder: "Choose a session…", many, label: "Saved sessions" });
  sb.list.append(sb.picker.node, sb.open, sb.del);
}

function paintPicked(ids) {
  sb.open.disabled = ids.length !== 1;
  sb.del.disabled = !ids.length;
  sb.del.textContent = ids.length > 1 ? "Delete (" + ids.length + ")" : "Delete";
  const s = ids.length === 1 && srv.sessions.find((x) => x.session_id === ids[0]);
  closeOlder();
  sb.older.hidden = !(s && s.revisions > 1);
}

function closeOlder() { sb.olderList.hidden = true; sb.olderList.textContent = ""; sb.older.setAttribute("aria-expanded", "false"); }

// The picked session's earlier versions, each with its own Open.
async function toggleOlder() {
  if (!sb.olderList.hidden) { closeOlder(); return; }
  const [id] = sb.picker.picked(), full = await api("GET", "/sessions/" + enc(id));
  if (sb.picker.picked()[0] !== id) return;  // another was picked while this one loaded
  sb.olderList.textContent = "";
  full.revisions.slice(1).forEach((r) => {
    const line = el("div", "list-row sub");
    line.append(el("div", "list-text", "Version " + r.revision + " · saved " + fmtWhen(r.saved)),
      button("Open", () => openAndShow(() => openSession(id, r.revision)), "ghost"));
    sb.olderList.append(line);
  });
  sb.olderList.hidden = false; sb.older.setAttribute("aria-expanded", "true");
}

function paintExamples() {
  sb.ex.textContent = "";
  if (srv.examples.length !== 1) sb.ex.append(new Option(srv.examples.length ? "Choose an example…" : "No examples", ""));
  srv.examples.forEach((x) => sb.ex.append(new Option(exampleName(x), x.example_id)));
  paintExamplePick();
}

function paintExamplePick() {
  const x = srv.examples.find((e) => e.example_id === sb.ex.value);
  sb.exOpen.disabled = !x;
  sb.exText.textContent = x ? x.description : "";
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
  if (s.note === "saved for a run") s.note = null;  // what Run used to write there
  srv.session = s; srv.example = null; srv.suggest = s.name;
  await opened();
  return true;
}

// Opens a shipped example as read-only inputs (nothing is saved until Save as).
export async function openExample(id, force) {
  if (!id) return false;
  if (!force && !(await okToLose("Open this example"))) return false;
  const x = await api("GET", "/examples/" + enc(id));
  applyInputs(x.inputs);
  srv.session = null; srv.example = { example_id: x.example_id, name: x.name, files: x.files };
  srv.suggest = exampleName(x) + " (my copy)";
  await opened();
  return true;
}

// Back to the default inputs (blank placeholders).
export async function openBlank(force) {
  if (!force && !(await okToLose("Start with blank inputs"))) return false;
  applyInputs((await api("GET", "/defaults")).inputs);
  srv.session = null; srv.example = null;
  srv.suggest = "";
  await opened();
  return true;
}

// Saves the inputs: a new version of the open session, or (asNew = {name, note}) a new session.
export async function save(asNew) {
  refuseRejected();
  const s0 = srv.session, d = asNew || { name: s0.name, note: s0.note };
  const body = { name: d.name, note: d.note || null, inputs: deck };
  if (!asNew) body.session_id = s0.session_id;
  if (s0) { body.files_from_session = s0.session_id; body.files_from_revision = s0.revision; }
  else if (srv.example) body.files_from_example = srv.example.example_id;
  if (Object.keys(srv.pendingFiles).length) body.files = srv.pendingFiles;
  const r = await api("POST", "/sessions", body);
  const s = await api("GET", "/sessions/" + enc(r.session_id) + "?revision=" + r.revision);
  delete s.inputs;
  srv.session = s; srv.example = null; srv.dirty = false; srv.pendingFiles = {}; srv.suggest = s.name;
  setUrl();
  await loadSessionList();
  toast("Saved: " + s.name);
}

// Asks for a name, then saves a new session. False = cancelled.
export async function saveAs(title = "Save as a new session", confirm = "Save") {
  refuseRejected();
  // A new session is named after the property's street address when there is one (user, 2026-12-07).
  const address = String((deck.property || {}).address || "").trim();
  const d = await nameDialog({ title, confirm, name: srv.session ? srv.session.name + " (copy)" : address || srv.suggest, note: (srv.session && srv.session.note) || "" });
  if (!d) return false;
  await save(d);
  return true;
}

// Renames the open session (its saved inputs, and any unsaved changes, stay as they are).
async function rename() {
  const s = srv.session, d = await nameDialog({ title: "Rename the session", name: s.name, note: s.note || "", confirm: "Rename" });
  if (!d) return;
  await api("PATCH", "/sessions/" + enc(s.session_id), { name: d.name, note: d.note || null });
  s.name = d.name; s.note = d.note || null; srv.suggest = s.name;
  await loadSessionList();
  toast("Renamed: " + s.name);
}

export async function deletePickedSessions() {
  const ids = sb.picker ? sb.picker.picked() : [];
  if (!ids.length) return;
  const named = ids.map((id) => srv.sessions.find((x) => x.session_id === id)), one = ids.length === 1;
  const openGoes = srv.session && ids.includes(srv.session.session_id);
  const ok = await confirmDialog({ title: one ? "Delete " + named[0].name + "?" : "Delete " + ids.length + " sessions?",
    message: "This can't be undone. Runs made from " + (one ? "it" : "them") + " stay on Results."
      + (openGoes ? (one ? " It's open now:" : " One is open now:") + " its inputs stay on screen, unsaved." : ""),
    items: one ? [] : named.map((s) => s.name + ", saved " + fmtWhen(s.saved)), confirm: "Delete" });
  if (!ok) return;
  sb.del.disabled = sb.open.disabled = true; sb.del.textContent = "Deleting…";  // it compacts the database: a few seconds
  let files = {};
  try {
    // The open inputs stay on screen, so keep the files they name for the next save.
    if (openGoes) files = (await api("GET", "/sessions/" + enc(srv.session.session_id) + "/export?revision=" + srv.session.revision)).files;
    await api("POST", "/sessions/delete", { session_ids: ids });
  } catch (e) { paintPicked(ids); throw e; }
  if (srv.session && ids.includes(srv.session.session_id)) {
    srv.pendingFiles = { ...files, ...srv.pendingFiles };
    srv.session = null; srv.dirty = true; setUrl();
  }
  await loadSessionList();
  toast(one ? "Deleted: " + named[0].name : "Deleted " + plural(ids.length, "session"));
}

// Exports the open session as one file. Chrome and Edge ask where to put it (before anything is fetched: the browser
// only allows that window right after a click); other browsers put it in Downloads.
export async function exportSession() {
  const s = srv.session;
  if (srv.dirty && !(await confirmDialog({ title: "Save your changes first?", message: "An export holds what's saved.", confirm: "Save and export", safe: true }))) return;
  if (srv.dirty) refuseRejected();
  const filename = (s.name.replace(/[^\w -]+/g, "").trim() || s.session_id) + ".json";
  let place = null;
  if (canPickPlace) {
    try { place = await window.showSaveFilePicker({ suggestedName: filename, types: [{ description: "Session file", accept: { "application/json": [".json"] } }] }); }
    catch (e) { if (e.name === "AbortError") return; throw e; }
  }
  if (srv.dirty) await save();
  const doc = await api("GET", "/sessions/" + enc(srv.session.session_id) + "/export?revision=" + srv.session.revision);
  const text = JSON.stringify(doc, null, 2);
  if (place) { const w = await place.createWritable(); await w.write(text); await w.close(); toast("Exported: " + place.name); return; }
  const a = el("a");
  a.href = URL.createObjectURL(new Blob([text], { type: "application/json" })); a.download = filename;
  document.body.append(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(a.href), 5000);
  toast("Exported to your Downloads folder: " + filename);
}

export async function importFile(f) {
  if (!(await okToLose("Import " + f.name))) return false;
  let doc;
  try { doc = JSON.parse(await f.text()); } catch (e) { throw new Error(f.name + " isn't an exported session."); }
  const r = await api("POST", "/sessions/import", { document: doc });
  return openSession(r.session_id, r.revision, true);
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
