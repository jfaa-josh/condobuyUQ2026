// Picking several things for one action (deleting sessions or runs): a table with a checkbox on every row, plus the
// usual list gestures on the row itself -- click picks just that row, Ctrl/Cmd+click adds or removes it,
// Shift+click picks the range from the last row clicked. The header checkbox picks every row (or none). Rows marked
// `disabled` can't be picked. `pickList` is that table closed up behind a button, with a search box (a list that may
// grow long). And the pop-ups (modal <dialog>s): the confirmation every delete and every loss of unsaved changes goes
// through, and the one that asks for a name.

import { button, el } from "./dom.js";

// columns: [[header, numeric?, long? (long text wraps)]]; rows: [{id, label, cells: [text | Node], disabled?, title?}]; onChange(ids).
// onRow(id): called after a plain click on a row. Returns {node, picked() (in table order), clear(), only(id), filter(text)}; filter hides the
// rows without the text, and unpicks them (nothing out of sight stays picked).
export function pickTable(columns, rows, onChange, onRow) {
  const picked = new Set();
  let anchor = null;
  const all = el("input"); all.type = "checkbox"; all.setAttribute("aria-label", "Pick every row");
  const wrap = el("div", "tbl-wrap pick"), t = el("table"), thead = el("thead"), hr = el("tr"), tb = el("tbody");
  const th0 = el("th", "pick-box"); th0.append(all); hr.append(th0);
  const cls = ([, num, long]) => [num ? "num" : "", long ? "long" : ""].join(" ").trim() || null;
  columns.forEach((c) => { const th = el("th", cls(c), c[0]); th.scope = "col"; hr.append(th); });
  thead.append(hr);
  const items = rows.map((r, i) => {
    const tr = el("tr"), box = el("input"), c0 = el("td", "pick-box");
    box.type = "checkbox"; box.disabled = !!r.disabled; box.setAttribute("aria-label", "Pick " + (r.label || r.id));
    c0.append(box); tr.append(c0);
    r.cells.forEach((c, j) => { const td = el("td", cls(columns[j])); if (c instanceof Node) td.append(c); else td.textContent = c; tr.append(td); });
    if (r.disabled) tr.classList.add("off");
    if (r.title) tr.title = r.title;
    box.addEventListener("change", () => { set(r, box.checked); anchor = i; paint(); });
    tr.addEventListener("mousedown", (e) => { if (e.shiftKey) e.preventDefault(); });  // no text selection on Shift+click
    tr.addEventListener("click", (e) => {
      if (e.target === box || r.disabled || e.target.closest("a, button")) return;
      let plain = false;
      if (e.shiftKey && anchor != null) {
        if (!(e.ctrlKey || e.metaKey)) picked.clear();
        const [a, b] = anchor < i ? [anchor, i] : [i, anchor];
        for (let k = a; k <= b; k++) set(rows[k], true);
      } else if (e.ctrlKey || e.metaKey) { set(r, !picked.has(r.id)); anchor = i; }
      else { const only = picked.size === 1 && picked.has(r.id); picked.clear(); if (!only) set(r, true); anchor = i; plain = !only; }
      paint();
      if (plain && onRow) onRow(r.id);
    });
    tb.append(tr);
    return { r, tr, box };
  });
  const shown = (r) => !items.find((x) => x.r === r).tr.hidden;
  function set(r, on) { if (r.disabled || (on && !shown(r))) return; if (on) picked.add(r.id); else picked.delete(r.id); }
  function paint() {
    items.forEach(({ r, tr, box }) => { const on = picked.has(r.id); box.checked = on; tr.classList.toggle("picked", on); });
    const n = picked.size, can = rows.filter((r) => !r.disabled && shown(r)).length;
    all.checked = n > 0 && n === can; all.indeterminate = n > 0 && n < can; all.disabled = !can;
    onChange(rows.filter((r) => picked.has(r.id)).map((r) => r.id));
  }
  all.addEventListener("change", () => { picked.clear(); if (all.checked) rows.forEach((r) => set(r, true)); paint(); });
  t.append(thead, tb); wrap.append(t);
  paint();
  return { node: wrap, picked: () => rows.filter((r) => picked.has(r.id)).map((r) => r.id), clear() { picked.clear(); paint(); },
    only(id) { picked.clear(); rows.forEach((r) => { if (r.id === id) set(r, true); }); paint(); },
    filter(text) {
      const q = text.trim().toLowerCase();
      items.forEach(({ r, tr }) => { tr.hidden = !!q && !tr.textContent.toLowerCase().includes(q); if (tr.hidden) picked.delete(r.id); });
      paint();
      return rows.filter(shown).map((r) => r.id);
    } };
}

// A pickTable behind a closed button that says what's picked. A plain click picks one row and closes the list;
// ticks, Ctrl+click and Shift+click pick several and leave it open. Same arguments, plus {placeholder, many(n)}.
export function pickList(columns, rows, onChange, { placeholder, many, label }) {
  const node = el("div", "chooser"), head = el("button", "chooser-btn"), text = el("span"), drop = el("div", "chooser-drop");
  head.type = "button"; head.setAttribute("aria-expanded", "false"); head.setAttribute("aria-label", label); head.append(text, el("span", "chooser-arrow", "▾"));
  const find = el("input"); find.type = "search"; find.placeholder = "Type to search"; find.setAttribute("aria-label", "Search");
  drop.hidden = true;
  const tbl = pickTable(columns, rows, (ids) => {
    text.textContent = !ids.length ? placeholder : ids.length === 1 ? (rows.find((r) => r.id === ids[0]).label) : many(ids.length);
    head.setAttribute("aria-label", label + ": " + text.textContent);
    node.classList.toggle("has", ids.length > 0);
    onChange(ids);
  }, () => show(false));
  function show(on) {
    if (drop.hidden === !on) return;
    drop.hidden = !on; head.setAttribute("aria-expanded", String(on)); node.classList.toggle("open", on);
    if (on) { document.addEventListener("mousedown", outside); find.focus(); } else { document.removeEventListener("mousedown", outside); if (node.contains(document.activeElement)) head.focus(); }
  }
  const outside = (e) => { if (!node.isConnected || !node.contains(e.target)) show(false); };
  head.addEventListener("click", () => show(drop.hidden));
  head.addEventListener("keydown", (e) => { if (e.key === "ArrowDown") { e.preventDefault(); show(true); } });
  node.addEventListener("keydown", (e) => { if (e.key === "Escape" && !drop.hidden) { e.stopPropagation(); show(false); } });
  find.addEventListener("input", () => tbl.filter(find.value));
  find.addEventListener("keydown", (e) => { if (e.key !== "Enter") return; e.preventDefault(); const ids = tbl.filter(find.value); if (ids.length) { tbl.only(ids[0]); show(false); } });
  drop.append(find, tbl.node, el("p", "hint", "Tick boxes to pick several."));
  node.append(head, drop);
  return { node, picked: tbl.picked, clear: tbl.clear, only: tbl.only };
}

// Asks for a name and an optional note. Resolves {name, note}, or null when cancelled.
export function nameDialog({ title, name = "", note = "", confirm = "Save" }) {
  return new Promise((resolve) => {
    const d = el("dialog", "dialog"), form = el("form", "dialog-in");
    form.method = "dialog";
    const field = (id, text, value, hint) => {
      const i = el("input"), f = el("div", "field"), l = el("label", "lbl", text);
      i.type = "text"; i.id = id; i.value = value; i.placeholder = hint; l.htmlFor = id; f.append(l, i); form.append(f);
      return i;
    };
    form.append(el("h3", null, title));
    const n = field("dlg-name", "Name", name, "e.g. Keystone one-bedroom"), t = field("dlg-note", "Note (optional)", note, "e.g. with the lower price");
    const cancel = button("Cancel", () => d.close("cancel"), "ghost"), ok = el("button", "btn small", confirm);
    ok.type = "submit"; ok.value = "ok";
    const can = () => { ok.disabled = !n.value.trim(); }; n.addEventListener("input", can); can();
    const actions = el("div", "sess-row dialog-actions"); actions.append(cancel, ok);
    form.append(actions); d.append(form);
    d.addEventListener("close", () => { d.remove(); resolve(d.returnValue === "ok" ? { name: n.value.trim(), note: t.value.trim() } : null); });
    document.body.append(d);
    d.showModal();
    n.focus(); n.select();
  });
}

// Resolves true only on the confirm button; Cancel, Escape or a click outside resolve false. `items` (what the action
// touches) is listed, the first 12 by name.
export function confirmDialog({ title, message, items = [], confirm = "Delete", cancel: cancelText = "Cancel", safe = false }) {
  return new Promise((resolve) => {
    const d = el("dialog", "dialog"), inner = el("div", "dialog-in");
    inner.append(el("h3", null, title));
    if (message) inner.append(el("p", null, message));
    if (items.length) {
      const ul = el("ul", "dialog-list");
      items.slice(0, 12).forEach((x) => ul.append(el("li", null, x)));
      if (items.length > 12) ul.append(el("li", "hint", "… and " + (items.length - 12) + " more"));
      inner.append(ul);
    }
    const cancel = button(cancelText, () => d.close("cancel"), "ghost");
    const ok = button(confirm, () => d.close("ok"), safe ? "" : "danger-solid");  // safe: nothing is lost
    const actions = el("div", "sess-row dialog-actions"); actions.append(cancel, ok);
    inner.append(actions); d.append(inner);
    d.addEventListener("click", (e) => { if (e.target === d) d.close("cancel"); });  // the backdrop
    d.addEventListener("close", () => { d.remove(); resolve(d.returnValue === "ok"); });
    document.body.append(d);
    d.showModal();
    (safe ? ok : cancel).focus();  // the safe choice is the default
  });
}
