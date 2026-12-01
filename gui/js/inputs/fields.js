// Field renderers: one input per schema field (renderField), plus the small shared editors (number inputs in
// display units, 12-month grids, sum pills, remove buttons).

import { el } from "../core/dom.js";
import { MONTHS, MONTH_KEYS, pct, usd } from "../core/format.js";
import { deck, get, set } from "../core/state.js";

export let uid = 0;

export function fieldShell(f) {
  const wrap = el("div", "field" + (f.wide ? " wide" : ""));
  const id = "f" + (++uid);
  const top = el("div", "f-top");
  const lab = el(f.type.startsWith("sweep") || f.type === "stub" || f.type === "custom" ? "span" : "label", "lbl", f.label);
  if (lab.tagName === "LABEL") lab.htmlFor = id; else lab.id = id + "-l";
  top.append(lab, el("span", "kind " + f.kind, f.kind), el("code", "f-key", f.path));
  wrap.append(top);
  return { wrap, id };
}

export function renderField(f, onChange) {
  const { wrap, id } = fieldShell(f);
  const err = el("div", "f-err");
  const commit = (v) => { set(f.path, v); onChange(); };

  if (f.type === "fixed") {
    const i = el("input"); i.type = "text"; i.id = id; i.readOnly = true; i.value = get(f.path);
    wrap.append(i);
  } else if (f.type === "stub") {
    const box = el("div", "vals"); box.setAttribute("aria-labelledby", id + "-l");
    const paint = () => { box.textContent = ""; get(f.path).forEach((v) => box.append(el("span", "pill neutral mono", usd.format(v)))); };
    paint(); wrap._repaint = paint;
    wrap.append(box);
  } else if (f.type === "select" || f.type === "month") {
    const s = el("select"); s.id = id;
    const opts = f.type === "month" ? MONTHS.map((m, i) => [i + 1, (i + 1) + " · " + m]) : f.options.map((o) => Array.isArray(o) ? o : [o, o]);
    opts.forEach(([v, t]) => { const o = el("option", null, t); o.value = v; s.append(o); });
    s.value = get(f.path);
    s.addEventListener("change", () => commit(f.type === "month" || f.numeric ? +s.value : f.bool ? s.value === "true" : s.value));
    wrap.append(s);
  } else if (f.type === "text") {
    const i = el("input"); i.type = "text"; i.id = id; i.value = get(f.path); i.spellcheck = false;
    i.addEventListener("input", () => {
      if (!i.value.trim()) { err.textContent = "Can't be empty."; return; }
      err.textContent = "";
      commit(i.value.trim());
    });
    wrap.append(i);
  } else if (f.type === "custom") {
    f.render(wrap, onChange, err);
  } else if (f.type === "number" || f.type === "money" || f.type === "percent") {
    const i = el("input"); i.type = "number"; i.id = id; i.inputMode = "decimal";
    const isPct = f.type === "percent";
    i.min = f.min != null ? f.min : 0;
    if (f.max != null) i.max = f.max;
    i.step = f.step || 1;
    const raw = get(f.path);
    i.value = isPct ? +(raw * 100).toFixed(4) : raw;
    i.addEventListener("input", () => {
      const v = parseFloat(i.value);
      if (!Number.isFinite(v)) { err.textContent = "Enter a number."; return; }
      if (v < +i.min || (f.max != null && v > f.max)) { err.textContent = "Must be between " + i.min + " and " + f.max + "."; return; }
      err.textContent = "";
      commit(isPct ? v / 100 : v);
    });
    const pre = f.type === "money" ? "$" : null;
    const post = isPct ? "%" : f.unit || null;
    if (pre || post) {
      const a = el("div", "affix");
      if (pre) a.append(el("span", null, pre));
      a.append(i);
      if (post) a.append(el("span", null, post));
      wrap.append(a);
    } else wrap.append(i);
  } else if (f.type === "sweep-cat") {
    const box = el("div", "chips"); box.setAttribute("role", "group"); box.setAttribute("aria-labelledby", id + "-l");
    f.options.forEach((o) => {
      const c = el("label", "chip");
      const i = el("input"); i.type = "checkbox"; i.value = o; i.checked = get(f.path).includes(o);
      i.addEventListener("change", () => {
        const cur = f.options.filter((x) => box.querySelector('input[value="' + x + '"]').checked);
        if (!cur.length) { i.checked = true; err.textContent = "A sweep needs at least one value."; return; }
        err.textContent = "";
        commit(cur);
      });
      c.append(i, el("span", null, f.labels ? f.labels[o] : String(o)));
      box.append(c);
    });
    wrap.append(box);
  } else if (f.type === "sweep-num") {
    const box = el("div", "vals"); box.setAttribute("aria-labelledby", id + "-l");
    const fmt = (v) => f.money ? usd.format(v) : v + (f.unit ? " " + f.unit : "");
    const add = el("div", "add");
    const inp = el("input"); inp.type = "number"; inp.inputMode = "numeric"; inp.min = f.min; if (f.max) inp.max = f.max; inp.step = f.step;
    inp.placeholder = f.money ? "e.g. 425000" : "add value"; inp.setAttribute("aria-label", "Add a " + f.label.toLowerCase() + " value");
    const btn = el("button", "btn ghost", "Add"); btn.type = "button";
    const paint = () => {
      box.textContent = "";
      get(f.path).forEach((v) => {
        const chip = el("span", "val", fmt(v));
        const x = el("button", null, "×"); x.type = "button"; x.setAttribute("aria-label", "Remove " + fmt(v));
        x.addEventListener("click", () => {
          const cur = get(f.path);
          if (cur.length === 1) { err.textContent = "A sweep needs at least one value."; return; }
          err.textContent = "";
          commit(cur.filter((y) => y !== v)); paint();
        });
        chip.append(x); box.append(chip);
      });
    };
    const doAdd = () => {
      const v = parseFloat(inp.value);
      if (!Number.isFinite(v) || v < f.min || (f.max && v > f.max)) { err.textContent = "Enter a number" + (f.max ? " from " + f.min + " to " + f.max : " of at least " + f.min) + "."; return; }
      const cur = get(f.path);
      if (cur.includes(v)) { err.textContent = fmt(v) + " is already in the sweep."; return; }
      err.textContent = ""; inp.value = "";
      commit([...cur, v].sort((a, b) => a - b)); paint();
    };
    btn.addEventListener("click", doAdd);
    inp.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); doAdd(); } });
    add.append(inp, btn);
    paint();
    wrap.append(box, add);
  }
  if (f.hint) wrap.append(el("p", "hint", f.hint));
  wrap.append(err);
  return wrap;
}

// A number input that validates in DISPLAY units (percent fields show 0-100) and reports problems in `err`.
export function numInput(value, opts, onValid, err) {
  const i = el("input"); i.type = "number"; i.inputMode = "decimal"; i.step = opts.step || "any";
  if (opts.min != null) i.min = opts.min;
  if (opts.max != null) i.max = opts.max;
  i.value = value == null ? "" : (opts.pct ? +(value * 100).toFixed(4) : value);
  if (opts.label) i.setAttribute("aria-label", opts.label);
  i.addEventListener("input", () => {
    if (i.value === "" && opts.allowEmpty) { err.textContent = ""; onValid(null); return; }
    const v = parseFloat(i.value);
    if (!Number.isFinite(v)) { err.textContent = (opts.label || "Value") + ": enter a number."; return; }
    if ((opts.min != null && v < opts.min) || (opts.max != null && v > opts.max)) {
      err.textContent = (opts.label || "Value") + " must be between " + opts.min + " and " + opts.max + "."; return;
    }
    err.textContent = "";
    onValid(opts.pct ? v / 100 : v);
  });
  return i;
}

// 12 small inputs, one per month, editing obj[jan..dec] in place.
export function monthGrid(obj, opts, onChange, err) {
  const g = el("div", "month-grid");
  MONTH_KEYS.forEach((m, i) => {
    const cell = el("label", "mcell");
    cell.append(el("span", null, MONTHS[i]),
      numInput(obj[m], { min: 0, max: opts.maxFn ? opts.maxFn(i) : opts.max, step: opts.step || 1, label: (opts.what || "") + " " + MONTHS[i] },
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

// A 12-month grid editing deck[opts.section || "personal_use"][key] in place, with a running yearly total
// underneath. Also used by section 10's lease cost.
export function personalMonthMap(key, opts) {
  return (wrap, onChange, err) => {
    const obj = deck[opts.section || "personal_use"][key];
    const total = el("div", "ids");
    const paintTotal = () => {
      total.textContent = "";
      total.append(el("span", "pill neutral", opts.total(MONTH_KEYS.reduce((a, m) => a + (obj[m] || 0), 0))));
    };
    wrap.append(monthGrid(obj, { maxFn: opts.maxFn, max: opts.max, step: opts.step, what: opts.what }, () => { paintTotal(); onChange(); }, err), total);
    paintTotal();
  };
}
