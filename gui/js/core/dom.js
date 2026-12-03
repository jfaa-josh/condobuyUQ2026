// DOM helpers shared by every module.


export const $ = (s, r) => (r || document).querySelector(s);

export function el(tag, cls, text) {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text != null) e.textContent = text;
  return e;
}

export function table(head, rows) {
  const wrap = el("div", "tbl-wrap"); const t = el("table");
  const tr = el("tr"); head.forEach(([h, num]) => { const th = el("th", num ? "num" : null, h); th.scope = "col"; tr.append(th); });
  const thead = el("thead"); thead.append(tr); t.append(thead);
  const tb = el("tbody"); rows.forEach((r) => tb.append(r)); t.append(tb);
  wrap.append(t); return wrap;
}

export function td(content, cls) { const c = el("td", cls); if (content instanceof Node) c.append(content); else c.textContent = content; return c; }

export function button(text, onClick, cls) {
  const b = el("button", "btn small" + (cls ? " " + cls : ""), text);
  b.type = "button"; b.addEventListener("click", onClick); return b;
}

export function row(...kids) { const r = el("div", "sess-row"); r.append(...kids); return r; }

export function say(node, text, bad) { if (!node) return; node.textContent = text || ""; node.style.color = bad ? "var(--bad)" : ""; }

// A labelled control in the `.field` style (pages that aren't deck sections: sessions, results, developer).
export function labelled(text, control, wide) {
  const f = el("div", "field" + (wide ? " wide" : ""));
  const l = el("label", "lbl", text); l.htmlFor = control.id;
  const top = el("div", "f-top"); top.append(l);
  f.append(top, control); return f;
}

// A hidden file picker: append it somewhere, click() it, and onFile gets the chosen file.
export function fileInput(accept, onFile) {
  const i = el("input"); i.type = "file"; i.accept = accept; i.hidden = true;
  i.addEventListener("change", () => { const f = i.files[0]; i.value = ""; if (f) onFile(f); });
  return i;
}

export const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
