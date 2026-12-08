// The Start page: where the program opens when no session or example is open. Three ways in: the shipped example, a
// saved session, or blank inputs. (The default inputs are already loaded behind it.)

import { $, button, el, row } from "../core/dom.js";
import { fmtWhen } from "../core/format.js";
import { loadManual } from "./help.js";
import { openAndShow, openBlank, openExample, openSession, srv } from "./sessions.js";

function card(title, text, ...actions) {
  const c = el("div", "panel start-card");
  c.append(el("h2", null, title), el("p", "hint", text), row(...actions));
  return c;
}

// The intro above the cards is the README's intro block (one copy: README.md, rendered by the server).
export function renderStart(host) {
  const intro = el("div", "panel start-intro"), box = el("div", "start-cards"); box.id = "start-cards";
  intro.hidden = true;
  host.append(intro, box);
  loadManual().then((m) => {
    if (!m.intro_html) return;
    intro.innerHTML = m.intro_html;
    intro.querySelectorAll("[id]").forEach((n) => n.removeAttribute("id"));
    const more = el("a", null, "Read the manual →"); more.href = "#/help";
    intro.append(more); intro.hidden = false;
  }).catch(() => {});
}

// Repainted when the lists of sessions and examples load.
export function paintStart() {
  const box = $("#start-cards");
  if (!box) return;
  box.textContent = "";
  const ex = srv.examples[0];
  box.append(card("Look at an example", ex ? ex.description : "No example is available.",
    ...(ex ? [button("Open the example", () => openAndShow(() => openExample(ex.example_id)))] : [])));
  const latest = [...srv.sessions].sort((a, b) => String(b.saved).localeCompare(String(a.saved)))[0];
  const all = el("a", "btn small ghost", "All sessions"); all.href = "#/sessions";
  box.append(latest
    ? card("Continue where you left off", "Your latest: " + latest.name + ", saved " + fmtWhen(latest.saved) + ".",
        button("Open " + latest.name, () => openAndShow(() => openSession(latest.session_id, null))), all)
    : card("Continue where you left off", "Nothing saved yet. Sessions you save will show here."));
  box.append(card("Start blank", "Fill everything in yourself. The program lists what's left as you go.",
    button("Start blank", () => openAndShow(() => openBlank()), "ghost")));
}
