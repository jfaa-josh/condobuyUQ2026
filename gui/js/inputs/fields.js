// Field renderers: one input per schema field (renderField), plus the small shared editors (number inputs in
// display units, 12-month grids, sum pills, remove buttons). A field is {path, label, kind, type, hint?, more?,
// aliases?, idle?, busy?, ...}: `hint` is one line always shown, `more` opens behind "More", `aliases` are other paths whose
// server errors belong to this field. `idle()` returns why the field doesn't apply now (it's greyed out, its input
// disabled, the reason in place of the hint; its value is kept) or null; `busy()`, the hint while it applies. A value the page rejects is marked with core/invalid.js, never stored.

import { button, el, fileInput } from "../core/dom.js";
import { fmtClosing, fmtHeld, MONTHS, MONTH_KEYS, pct, usd } from "../core/format.js";
import { accept, note, reject } from "../core/invalid.js";
import { deck, get, set } from "../core/state.js";
import { repaints } from "../pages/inputs.js";
import { attachFile, inputFileStatus } from "../pages/sessions.js";

export let uid = 0;

export const KIND_LABELS = { sweep: "compared", fitted: "from data" };

// One line of help, with any longer explanation behind "More".
export function helpText(hint, more) {
  const out = [];
  if (hint) out.push(el("p", "hint", hint));
  if (more) {
    const d = el("details", "more");
    d.append(el("summary", null, "More"), el("p", "hint", more));
    out.push(d);
  }
  return out;
}

export function fieldShell(f) {
  const wrap = el("div", "field" + (f.wide ? " wide" : ""));
  wrap.dataset.paths = JSON.stringify([f.path, ...(f.aliases || [])]);
  const id = "f" + (++uid);
  const top = el("div", "f-top");
  const lab = el(f.type.startsWith("sweep") || ["stub", "custom", "plain"].includes(f.type) ? "span" : "label", "lbl", f.label);
  if (lab.tagName === "LABEL") lab.htmlFor = id; else lab.id = id + "-l";
  top.append(lab, el("span", "kind " + f.kind + (f.kind === "constant" ? " tech" : ""), KIND_LABELS[f.kind] || f.kind), el("code", "f-key tech", f.path));
  wrap.append(top);
  return { wrap, id };
}

function affix(pre, input, post) {
  const a = el("div", "affix");
  if (pre) a.append(el("span", null, pre));
  a.append(input);
  if (post) a.append(el("span", null, post));
  return a;
}

export function renderField(f, onChange) {
  const { wrap, id } = fieldShell(f);
  const err = el("div", "f-err"); err.setAttribute("role", "alert");
  const commit = (v) => { set(f.path, v); onChange(); };

  if (f.type === "plain") {
    wrap.append(el("p", "plain-value", f.text));
  } else if (f.type === "stub") {
    const box = el("div", "vals"); box.setAttribute("aria-labelledby", id + "-l");
    const paint = () => { box.textContent = ""; get(f.path).forEach((v) => box.append(el("span", "pill neutral mono", usd.format(v)))); };
    paint(); wrap._repaint = paint;
    wrap.append(box);
  } else if (f.type === "select" || f.type === "month") {
    const s = el("select"); s.id = id;
    const opts = f.type === "month" ? MONTHS.map((m, i) => [i + 1, m]) : f.options.map((o) => Array.isArray(o) ? o : [o, o]);
    if (f.blank) opts.unshift(["", f.blank]);  // an optional choice: blank is stored as null
    // An option [value, text, true] is shown but can't be picked (e.g. a loan type coming later).
    opts.forEach(([v, t, off]) => { const o = el("option", null, t); o.value = v; o.disabled = !!off; s.append(o); });
    s.value = get(f.path) == null ? "" : get(f.path);
    s.addEventListener("change", () => commit(f.blank && s.value === "" ? null : f.type === "month" || f.numeric ? +s.value : f.bool ? s.value === "true" : s.value));
    wrap.append(s);
  } else if (f.type === "text") {
    const i = el("input"); i.type = "text"; i.id = id; i.value = get(f.path) || ""; i.placeholder = f.placeholder || ""; i.autocomplete = "off";
    i.addEventListener("input", () => commit(i.value.trim()));
    wrap.append(i);
  } else if (f.type === "file") {
    wrap.append(...fileField(f, id, commit));
  } else if (f.type === "custom") {
    f.render(wrap, onChange, err);
  } else if (["number", "money", "percent", "mills"].includes(f.type)) {
    const money = f.type === "money";
    const i = numInput(get(f.path), { min: f.min != null ? f.min : 0, max: f.max, step: f.step || 1, pct: f.type === "percent", money,
      scale: f.type === "mills" ? 1000 : null, allowEmpty: !!f.optional }, commit, err);
    if (f.optional) i.placeholder = "optional";
    i.id = id;
    const post = f.type === "percent" ? "%" : f.type === "mills" ? "mills" : f.unit || null;
    wrap.append(money || post ? affix(money ? "$" : null, i, post) : i);
  } else if (f.type === "sweep") {
    sweepList(f, wrap, id, err, commit);
  } else throw new Error("unknown field type: " + f.type);
  const help = helpText(f.hint, f.more);
  wrap.append(...help, err);
  if (f.idle) idleField(f, wrap, help[0]);
  return wrap;
}

function idleField(f, wrap, hint) {
  const own = wrap._repaint;
  wrap._repaint = () => {
    if (own) own();
    const why = f.idle();
    wrap.classList.toggle("idle", !!why);
    wrap.querySelectorAll("input, select, button").forEach((n) => { n.disabled = !!why; });
    if (hint) hint.textContent = why || (f.busy ? f.busy() : f.hint);
  };
}

// THE sweep control, the same for every value list compared (user, 2026-12-07): the values picked, one chip each with
// × to remove it, and beside them one way to add another, by `f.editor`:
//   choice  a drop-down of the values not picked yet (f.options: [[value, text]] or a function returning them, so a
//           list defined in another section, managers or plans, stays current);
//   money   whole dollars ($ shown);
//   held    years and months;
//   month   a month and a year ("YYYY-MM").
// At least one value stays. Values are kept in order (options order for a choice, else ascending).
const EDITORS = {
  money: {
    parts: () => { const i = el("input"); i.type = "text"; i.inputMode = "numeric"; i.autocomplete = "off"; i.placeholder = "e.g. 425,000"; i.classList.add("money");
      const a = el("div", "affix"); a.append(el("span", null, "$"), i); return { node: a, inputs: [i] }; },
    read: ([i], f) => { const v = parseNumber(i.value);
      return Number.isInteger(v) && v >= (f.min || 1) ? v : "Enter whole dollars" + (f.min > 1 ? ", at least " + usd.format(f.min) : "") + "."; },
    fmt: (v) => usd.format(v)
  },
  held: {
    parts: () => {
      const y = el("input"), m = el("input");
      [y, m].forEach((i) => { i.type = "number"; i.inputMode = "numeric"; i.step = 1; i.min = 0; });
      y.max = 50; m.max = 11; y.placeholder = "0"; m.placeholder = "0";
      const a = el("div", "affix"); a.append(y, el("span", null, "years"), m, el("span", null, "months"));
      return { node: a, inputs: [y, m] };
    },
    read: ([y, m], f) => {
      const yy = y.value.trim() === "" ? 0 : Number(y.value), mm = m.value.trim() === "" ? 0 : Number(m.value);
      if (!Number.isInteger(yy) || !Number.isInteger(mm) || yy < 0 || mm < 0 || mm > 11) return "Enter whole years, and months from 0 to 11.";
      const v = yy * 12 + mm;
      return v >= (f.min || 1) && v <= (f.max || 600) ? v : "From " + fmtHeld(f.min || 1) + " to " + fmtHeld(f.max || 600) + ".";
    },
    fmt: (v) => fmtHeld(v)
  },
  month: {
    parts: () => {
      const m = el("select"), y = el("input");
      MONTHS.forEach((t, i) => m.append(new Option(t, String(i + 1))));
      m.value = String(new Date().getMonth() + 1);
      y.type = "number"; y.inputMode = "numeric"; y.min = 2000; y.max = 2100; y.step = 1; y.value = new Date().getFullYear();
      const a = el("div", "inline-row"); a.append(m, y);
      return { node: a, inputs: [m, y] };
    },
    read: ([m, y]) => { const yy = Number(y.value);
      return Number.isInteger(yy) && yy >= 2000 && yy <= 2100 ? yy + "-" + String(m.value).padStart(2, "0") : "Enter a year from 2000 to 2100."; },
    fmt: (v) => fmtClosing(v)
  }
};

function sweepList(f, wrap, id, err, commit) {
  const box = el("div", "vals"); box.setAttribute("role", "group"); box.setAttribute("aria-labelledby", id + "-l");
  const add = el("div", "add");
  const options = () => (typeof f.options === "function" ? f.options() : f.options || []).map((o) => Array.isArray(o) ? o : [o, String(o)]);
  const textOf = (v) => { if (f.fmt) return f.fmt(v); if (f.editor !== "choice") return EDITORS[f.editor].fmt(v); const o = options().find(([x]) => x === v); return o ? o[1] : String(v); };
  const order = (vals) => f.editor === "choice" ? options().map(([x]) => x).filter((x) => vals.includes(x)).concat(vals.filter((x) => !options().some(([o]) => o === x)))
    : [...vals].sort((a, b) => a < b ? -1 : a > b ? 1 : 0);
  const btn = el("button", "btn ghost small", "Add"); btn.type = "button";
  let read;
  if (f.editor === "choice") {
    const sel = el("select"); sel.setAttribute("aria-label", "Add to " + f.label.toLowerCase());
    read = () => sel.value === "" ? "Pick one to add." : options().find(([x]) => String(x) === sel.value)[0];
    add.append(sel);  // a pick adds at once: no Add button (user, 2026-12-07)
    add._paint = () => {
      const left = options().filter(([x]) => !get(f.path).includes(x));
      sel.textContent = "";
      sel.append(new Option(left.length ? "— add another —" : "all added", ""));
      left.forEach(([x, t]) => sel.append(new Option(t, String(x))));
      sel.disabled = !left.length;
    };
    sel.addEventListener("change", () => { if (sel.value !== "") doAdd(); });
  } else {
    const ed = EDITORS[f.editor], parts = ed.parts();
    parts.inputs[0].setAttribute("aria-label", "Add to " + f.label.toLowerCase());
    read = () => ed.read(parts.inputs, f);
    add.append(parts.node, btn);
    parts.inputs.forEach((i) => i.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); doAdd(); } }));
    add._clear = () => parts.inputs.forEach((i) => { if (i.tagName === "INPUT" && f.editor !== "month") i.value = ""; });
  }
  function paint() {
    box.textContent = "";
    get(f.path).forEach((v) => {
      const chip = el("span", "val", textOf(v));
      const x = el("button", null, "×"); x.type = "button"; x.setAttribute("aria-label", "Remove " + textOf(v));
      x.addEventListener("click", () => {
        const cur = get(f.path);
        if (cur.length === 1) { note(err, "Keep at least one: add the new one first."); return; }
        note(err, "");
        commit(cur.filter((y) => y !== v)); paint();
      });
      chip.append(x); box.append(chip);
    });
    if (add._paint) add._paint();
  }
  function doAdd() {
    const v = read();
    if (typeof v === "string" && (f.editor !== "choice" && f.editor !== "month" || v.endsWith("."))) { note(err, v); return; }
    const cur = get(f.path);
    if (cur.includes(v)) { note(err, textOf(v) + " is already listed."); return; }
    note(err, ""); if (add._clear) add._clear();
    // The default inputs' placeholder (0) makes way for the first real value.
    commit(order([...cur.filter((y) => !(typeof y === "number" && y <= 0)), v])); paint();
  }
  btn.addEventListener("click", doAdd);
  paint(); repaints.push(paint);
  wrap.append(box, add);
}

// An input file: its name, a button to attach one from this computer, and where the named file stands.
function fileField(f, id, commit) {
  const i = el("input"); i.type = "text"; i.id = id; i.value = get(f.path) || ""; i.spellcheck = false;
  i.placeholder = f.optional ? "none (optional)" : "attach a file";
  const status = el("p", "status-line");
  const paint = () => { status.textContent = inputFileStatus(get(f.path)); };
  i.addEventListener("input", () => { commit(i.value.trim()); paint(); });
  const pick = fileInput(".csv,.txt,text/csv", async (file) => {
    try { await attachFile(file); } catch (e) { status.textContent = "Couldn't read " + file.name + ": " + e.message; return; }
    i.value = file.name; commit(file.name); paint();
  });
  const bar = el("div", "inline-row");
  bar.append(i, button("Attach file…", () => pick.click(), "ghost"), pick);
  repaints.push(paint); paint();
  return [bar, status];
}

// "1,250", "$1,250" -> 1250; anything else that isn't a number -> NaN.
export function parseNumber(text) {
  const t = String(text).replace(/[,$\s]/g, "");
  return t === "" ? NaN : Number(t);
}

export const withCommas = (v) => v == null || v === "" ? "" : (+v).toLocaleString("en-US", { maximumFractionDigits: 6 });

// The message for a number outside its limits (either may be missing).
export function rangeMessage(min, max) {
  if (min != null && max != null) return "must be between " + withCommas(min) + " and " + withCommas(max) + ".";
  if (min != null) return min === 0 ? "can't be negative." : "must be at least " + withCommas(min) + ".";
  return "must be at most " + withCommas(max) + ".";
}

// A number input that validates in DISPLAY units (percent fields show 0-100, `scale` fields value × scale, money
// fields commas) and reports problems in `err`.
export function numInput(value, opts, onValid, err) {
  const i = el("input"), factor = opts.pct ? 100 : opts.scale || 1;
  i.inputMode = "decimal";
  if (opts.money) { i.type = "text"; i.classList.add("money"); i.autocomplete = "off"; }
  else {
    i.type = "number"; i.step = opts.step || "any";
    if (opts.min != null) i.min = opts.min;
    if (opts.max != null) i.max = opts.max;
  }
  const shown = value == null ? "" : +(value * factor).toFixed(6);
  i.value = opts.money ? withCommas(shown) : shown;
  if (opts.label) i.setAttribute("aria-label", opts.label);
  const say = (t) => opts.label ? opts.label + ": " + t : t[0].toUpperCase() + t.slice(1);
  i.addEventListener("input", () => {
    if (opts.allowEmpty && i.value.trim() === "" && !i.validity.badInput) { accept(i, err); onValid(null); return; }
    const v = parseNumber(i.value);
    if (!Number.isFinite(v)) { reject(i, err, say("enter a number.")); return; }
    if ((opts.min != null && v < opts.min) || (opts.max != null && v > opts.max)) { reject(i, err, say(rangeMessage(opts.min, opts.max))); return; }
    accept(i, err);
    onValid(factor === 1 ? v : +(v / factor).toFixed(10));
  });
  if (opts.money) i.addEventListener("blur", () => { const v = parseNumber(i.value); if (Number.isFinite(v) && !i._rejected) i.value = withCommas(v); });
  return i;
}

// 12 small inputs, one per month, editing obj[jan..dec] in place.
export function monthGrid(obj, opts, onChange, err) {
  const g = el("div", "month-grid");
  MONTH_KEYS.forEach((m, i) => {
    const cell = el("label", "mcell");
    cell.append(el("span", null, MONTHS[i]),
      numInput(obj[m], { min: 0, max: opts.maxFn ? opts.maxFn(i) : opts.max, step: opts.step || 1, money: opts.money, label: ((opts.what || "") + " " + MONTHS[i]).trim() },
        (v) => { obj[m] = v; onChange(); }, err));
    g.append(cell);
  });
  return g;
}

export function sumPill(total, target, what) {
  const ok = Math.abs(total - target) < 1e-6;
  return el("span", "pill " + (ok ? "ok" : "bad"), what + " add up to " + pct(total, 1) + (ok ? "" : " · must be " + pct(target, 0)));
}

export function removeButton(label, onClick) {
  const b = el("button", "icon-btn", "×"); b.type = "button"; b.setAttribute("aria-label", label);
  b.addEventListener("click", onClick);
  return b;
}

// A 12-month money grid editing deck[opts.section || "personal_use"][key] in place, with a running yearly total
// underneath. Also used by section 10's lease cost.
export function personalMonthMap(key, opts) {
  return (wrap, onChange, err) => {
    const obj = deck[opts.section || "personal_use"][key];
    const total = el("div", "ids");
    const paintTotal = () => {
      total.textContent = "";
      total.append(el("span", "pill neutral", opts.total(MONTH_KEYS.reduce((a, m) => a + (obj[m] || 0), 0))));
    };
    wrap.append(monthGrid(obj, { max: opts.max, step: opts.step, what: opts.what, money: true }, () => { paintTotal(); onChange(); }, err), total);
    paintTotal();
  };
}
