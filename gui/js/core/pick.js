// Picking several things for one action (deleting sessions or runs): a table with a checkbox on every row, plus the
// usual list gestures on the row itself -- click picks just that row, Ctrl/Cmd+click adds or removes it,
// Shift+click picks the range from the last row clicked. The header checkbox picks every row (or none). Rows marked
// `disabled` can't be picked. And the confirmation pop-up (a modal <dialog>) every delete
// and every loss of unsaved changes goes through.

import { button, el } from "./dom.js";

// columns: [[header, numeric?, long? (long text wraps)]]; rows: [{id, label, cells: [text | Node], disabled?, title?}]; onChange(ids).
// Returns {node, picked() (in table order), clear()}.
export function pickTable(columns, rows, onChange) {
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
      if (e.shiftKey && anchor != null) {
        if (!(e.ctrlKey || e.metaKey)) picked.clear();
        const [a, b] = anchor < i ? [anchor, i] : [i, anchor];
        for (let k = a; k <= b; k++) set(rows[k], true);
      } else if (e.ctrlKey || e.metaKey) { set(r, !picked.has(r.id)); anchor = i; }
      else { const only = picked.size === 1 && picked.has(r.id); picked.clear(); if (!only) set(r, true); anchor = i; }
      paint();
    });
    tb.append(tr);
    return { r, tr, box };
  });
  function set(r, on) { if (r.disabled) return; if (on) picked.add(r.id); else picked.delete(r.id); }
  function paint() {
    items.forEach(({ r, tr, box }) => { const on = picked.has(r.id); box.checked = on; tr.classList.toggle("picked", on); });
    const n = picked.size, can = rows.filter((r) => !r.disabled).length;
    all.checked = n > 0 && n === can; all.indeterminate = n > 0 && n < can; all.disabled = !can;
    onChange(rows.filter((r) => picked.has(r.id)).map((r) => r.id));
  }
  all.addEventListener("change", () => { picked.clear(); if (all.checked) rows.forEach((r) => set(r, true)); paint(); });
  t.append(thead, tb); wrap.append(t);
  paint();
  return { node: wrap, picked: () => rows.filter((r) => picked.has(r.id)).map((r) => r.id), clear() { picked.clear(); paint(); } };
}

// Resolves true only on the confirm button; Cancel, Escape or a click outside resolve false. `items` (what the action
// touches) is listed, the first 12 by name.
export function confirmDialog({ title, message, items = [], confirm = "Delete", cancel: cancelText = "Cancel" }) {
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
    const ok = button(confirm, () => d.close("ok"), "danger-solid");
    const actions = el("div", "sess-row dialog-actions"); actions.append(cancel, ok);
    inner.append(actions); d.append(inner);
    d.addEventListener("click", (e) => { if (e.target === d) d.close("cancel"); });  // the backdrop
    d.addEventListener("close", () => { d.remove(); resolve(d.returnValue === "ok"); });
    document.body.append(d);
    d.showModal();
    cancel.focus();  // the safe choice is the default
  });
}
