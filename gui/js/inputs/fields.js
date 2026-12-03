// Field renderers: one input per schema field (renderField), plus the small shared editors (number inputs in
// display units, 12-month grids, sum pills, remove buttons). A field is {path, label, kind, type, hint?, more?,
// aliases?, ...}: `hint` is one line always shown, `more` opens behind "More", `aliases` are other paths whose
// server errors belong to this field. A value the page rejects is marked with core/invalid.js, never stored.

import { button, el, fileInput } from "../core/dom.js";
import { MONTHS, MONTH_KEYS, pct, usd } from "../core/format.js";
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
    opts.forEach(([v, t]) => { const o = el("option", null, t); o.value = v; s.append(o); });
    s.value = get(f.path);
    s.addEventListener("change", () => commit(f.type === "month" || f.numeric ? +s.value : f.bool ? s.value === "true" : s.value));
    wrap.append(s);
  } else if (f.type === "file") {
    wrap.append(...fileField(f, id, commit));
  } else if (f.type === "custom") {
    f.render(wrap, onChange, err);
  } else if (["number", "money", "percent", "mills"].includes(f.type)) {
    const money = f.type === "money";
    const i = numInput(get(f.path), { min: f.min != null ? f.min : 0, max: f.max, step: f.step || 1, pct: f.type === "percent", money,
      scale: f.type === "mills" ? 1000 : null }, commit, err);
    i.id = id;
    const post = f.type === "percent" ? "%" : f.type === "mills" ? "mills" : f.unit || null;
    wrap.append(money || post ? affix(money ? "$" : null, i, post) : i);
  } else if (f.type === "sweep-cat") {
    const box = el("div", "chips"); box.setAttribute("role", "group"); box.setAttribute("aria-labelledby", id + "-l");
    f.options.forEach((o) => {
      const c = el("label", "chip");
      const i = el("input"); i.type = "checkbox"; i.value = o; i.checked = get(f.path).includes(o);
      i.addEventListener("change", () => {
        const cur = f.options.filter((x) => box.querySelector('input[value="' + x + '"]').checked);
        if (!cur.length) { i.checked = true; note(err, "Keep at least one value."); return; }
        note(err, "");
        commit(cur);
      });
      c.append(i, el("span", null, f.labels ? f.labels[o] : String(o)));
      box.append(c);
    });
    wrap.append(box);
  } else if (f.type === "sweep-num") {
    sweepNumbers(f, wrap, id, err, commit);
  } else throw new Error("unknown field type: " + f.type);
  wrap.append(...helpText(f.hint, f.more), err);
  return wrap;
}

// A list of numbers to compare: one removable chip each, and a box to add another.
function sweepNumbers(f, wrap, id, err, commit) {
  const box = el("div", "vals"); box.setAttribute("aria-labelledby", id + "-l");
  const fmt = (v) => f.money ? usd.format(v) : v + (f.unit ? " " + (v === 1 ? f.unit.replace(/s$/, "") : f.unit) : "");
  const add = el("div", "add");
  const inp = el("input"); inp.type = "text"; inp.inputMode = "decimal"; inp.autocomplete = "off";
  inp.placeholder = f.money ? "e.g. 425,000" : "add a value"; inp.setAttribute("aria-label", "Add a value: " + f.label.toLowerCase());
  const btn = el("button", "btn ghost", "Add"); btn.type = "button";
  const paint = () => {
    box.textContent = "";
    get(f.path).forEach((v) => {
      const chip = el("span", "val", fmt(v));
      const x = el("button", null, "×"); x.type = "button"; x.setAttribute("aria-label", "Remove " + fmt(v));
      x.addEventListener("click", () => {
        const cur = get(f.path);
        if (cur.length === 1) { note(err, "Keep at least one value: add the new one first."); return; }
        note(err, "");
        commit(cur.filter((y) => y !== v)); paint();
      });
      chip.append(x); box.append(chip);
    });
  };
  const doAdd = () => {
    const v = parseNumber(inp.value);
    if (!Number.isFinite(v) || v < f.min || (f.max && v > f.max)) { note(err, "Enter a number" + (f.max ? " from " + f.min + " to " + f.max : " of at least " + f.min) + "."); return; }
    const cur = get(f.path);
    if (cur.includes(v)) { note(err, fmt(v) + " is already listed."); return; }
    note(err, ""); inp.value = "";
    // The default inputs' placeholder (0) makes way for the first real value.
    commit([...cur.filter((y) => y >= f.min), v].sort((a, b) => a - b)); paint();
  };
  btn.addEventListener("click", doAdd);
  inp.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); doAdd(); } });
  add.append(inp, btn);
  paint();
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
