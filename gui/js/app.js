// Boot and navigation. The page is a thin client of the local API server (run/serve.py): it builds every page from
// layout.js, loads the tax data and the starting inputs (the URL's ?session= or ?example=, else the default inputs, behind
// the Start page), and shows one page at a time: #/<page>[/<section id>]. The address's session or example is reopened only while the same
// server process runs: the address carries the server's boot id (&boot=, sessions.js setUrl), and an address without
// the current one (a restart, an old bookmark, the browser's autocomplete) starts fresh at the default inputs with a
// note (user, 2026-12-02).

import { api } from "./core/api.js";
import { $, el, say } from "./core/dom.js";
import { replaceDeck, setChangeHandler, setInvalidHandler } from "./core/state.js";
import { setTaxData } from "./inputs/tax.js";
import { setForecastFits } from "./sections/s02_forecast_models.js";
import { loadSettings } from "./pages/settings.js";
import { INPUTS_PAGE, PAGES } from "./layout.js";
import { invalidInputsChanged, validateNow } from "./pages/check.js";
import { loadJobs } from "./pages/developer.js";
import { applyTech, buildSections, refresh, renderSectionsPage, showSection } from "./pages/inputs.js";
import { loadResultsLists } from "./pages/results.js";
import { resumeJob } from "./pages/run.js";
import { loadExampleList, loadSessionList, openExample, openSession, renderAppBar, sb, srv } from "./pages/sessions.js";

export function buildShell() {
  const tabs = $("#tabs"), pages = $("#pages");
  PAGES.forEach((p) => {
    if (p.tab !== false) { const a = el("a", "tab", p.title); a.href = "#/" + p.id; a.dataset.page = p.id; tabs.append(a); }
    const page = el("section", "page" + (p.wide ? " wide" : "")); page.id = "page-" + p.id; page.dataset.page = p.id; page.hidden = true;
    page.setAttribute("aria-labelledby", "t-" + p.id);
    const head = el("div", "page-head"), h = el("h1", null, p.title); h.id = "t-" + p.id;
    head.append(h);
    if (p.lede) head.append(el("p", "lede", p.lede));
    page.append(head);
    if (p.top) { const box = el("div", "panel"); p.top(box); page.append(box); }
    if (p.sections || p.groups) renderSectionsPage(p, page);
    if (p.render) p.render(page);
    pages.append(page);
  });
  renderAppBar($("#appbar-session"));
}

export function showPage(id) {
  document.querySelectorAll(".page").forEach((pg) => { pg.hidden = pg.dataset.page !== id; });
  document.querySelectorAll(".tab").forEach((t) => { if (t.dataset.page === id) t.setAttribute("aria-current", "page"); else t.removeAttribute("aria-current"); });
}

export function route() {
  const m = location.hash.match(/^#\/([\w-]+)(?:\/([\w-]+))?/);
  const page = m && PAGES.some((p) => p.id === m[1]) ? m[1] : srv.session || srv.example ? INPUTS_PAGE : "start";
  showPage(page);
  const target = m && m[2] ? document.getElementById(m[2]) : null;
  if (showSection(page, m && m[2])) window.scrollTo(0, 0);
  else if (target) target.scrollIntoView({ block: "start" }); else window.scrollTo(0, 0);
}

// A one-off message above the pages, with a link to the Sessions page and a dismiss button.
function notice(text) {
  const box = el("div", "panel notice"); box.setAttribute("role", "status");
  const link = el("a", "btn small ghost", "Sessions"); link.href = "#/sessions";
  const close = el("button", "btn small ghost", "Dismiss"); close.type = "button";
  close.addEventListener("click", () => box.remove());
  box.append(el("p", null, text), link, close);
  $("#pages").prepend(box);
}

export async function boot() {
  buildShell();
  applyTech();
  setChangeHandler(refresh);
  setInvalidHandler(invalidInputsChanged);
  // Sticky things (the app bar, the Inputs side list, headings jumped to) sit below the app bar, whatever its height.
  new ResizeObserver(() => document.documentElement.style.setProperty("--bar", $(".appbar").offsetHeight + "px")).observe($(".appbar"));
  window.addEventListener("hashchange", route);
  window.addEventListener("beforeunload", (e) => { if (srv.dirty) { e.preventDefault(); e.returnValue = ""; } });
  route();
  try {
    setTaxData(await api("GET", "/jurisdictions"));
    setForecastFits(await api("GET", "/forecast-fits"));
    loadSettings().catch(() => {});
    srv.boot = (await api("GET", "/health")).boot_id;
    const q = new URLSearchParams(location.search);
    let opened = false;
    if ((q.get("session") || q.get("example")) && q.get("boot") !== srv.boot) {
      history.replaceState(null, "", location.pathname + location.hash);
      q.delete("session"); q.delete("example"); q.delete("boot");
      notice("The program has been restarted since this session was opened, so it started with the default inputs. Your saved sessions are on the Sessions page.");
    }
    loadExampleList().catch((e) => say(sb.msg, e.message, true));
    if (q.get("session")) {
      try { await openSession(q.get("session"), +q.get("revision") || null, true); opened = true; }
      catch (e) { say(sb.msg, "Couldn't open the session in the address (" + e.message + "); showing the default inputs.", true); }
    } else if (q.get("example")) {
      try { await openExample(q.get("example"), true); opened = true; }
      catch (e) { say(sb.msg, "Couldn't open the example in the address (" + e.message + "); showing the default inputs.", true); }
    }
    if (!opened) {
      replaceDeck((await api("GET", "/defaults")).inputs);
      buildSections();
      validateNow();
      loadSessionList().catch((e) => say(sb.msg, e.message, true));
    }
  } catch (e) {
    const box = el("div", "panel");
    box.append(el("p", "status-line", "The page couldn't load its inputs from the server: " + e.message));
    $("#pages").prepend(box);
    return;
  }
  route();
  loadResultsLists().catch((e) => say($("#v-msg"), e.message, true));
  resumeJob().catch(() => {});
  loadJobs().catch(() => {});
}

boot();
