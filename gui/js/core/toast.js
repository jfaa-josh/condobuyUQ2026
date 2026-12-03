// A message that pops up under the app bar: what a click just did. It goes away by itself; a failure stays until it's
// dismissed. One at a time (a new one replaces the old).

import { el } from "./dom.js";

let timer = null;

export function toast(text, bad, ms = 4500) {
  let box = document.getElementById("toast");
  if (!box) { box = el("div", "toast"); box.id = "toast"; box.setAttribute("role", "status"); document.body.append(box); }
  clearTimeout(timer);
  const close = el("button", "toast-x", "×"); close.type = "button"; close.setAttribute("aria-label", "Dismiss");
  close.addEventListener("click", () => { box.hidden = true; });
  box.className = "toast" + (bad ? " bad" : ""); box.hidden = false;
  box.replaceChildren(el("span", null, text), close);
  if (!bad) timer = setTimeout(() => { box.hidden = true; }, ms);
}
