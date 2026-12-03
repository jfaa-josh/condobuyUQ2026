// THE PAGE LAYOUT. Reorganizing the GUI = editing this list: the pages (tabs) in order, and what each shows.
// A page is {id, title, lede?, tab?, wide?, top?, groups?, sections?, render?}, drawn in that order: `tab: false` = no
// tab (reached by a link); `wide` = use the whole width; `top` = a panel from pages/ shown first; `groups` = deck
// sections by id under topic titles, ONE shown at a time with a list of them all at the side; `sections` = deck
// sections shown one under another; `render` = a page renderer from pages/. Nothing else hard-codes where things go:
// move a section to another group or page, reorder tabs, or split a page here, and the side list, the check counts,
// the problem links and the Developer page's order follow.

import { renderDeveloper } from "./pages/developer.js";
import { renderResults } from "./pages/results.js";
import { renderRunControls } from "./pages/run.js";
import { renderSessionsPage } from "./pages/sessions.js";
import { renderProgramSettings } from "./pages/settings.js";
import { renderStart } from "./pages/start.js";

export const PAGES = [
  { id: "start", title: "Should you buy the condo, or rent and invest?", tab: false, render: renderStart,
    lede: "Describe the condo and your finances, run the comparison, and see the chance that buying leaves you better off." },
  { id: "sessions", title: "Sessions", wide: true, render: renderSessionsPage,
    lede: "A session is a saved set of inputs. Every save is kept as a new revision, so nothing is overwritten." },
  { id: "inputs", title: "Inputs", wide: true,
    groups: [
      { title: "What to compare", sections: ["scenario"] },
      { title: "The condo and the loan", sections: ["acquisition", "financing", "carrying_costs"] },
      { title: "Renting it out and using it", sections: ["rental_operations", "personal_use"] },
      { title: "Your taxes", sections: ["taxes"] },
      { title: "If you don't buy", sections: ["rent_reference", "capital_markets"] },
      { title: "At the end", sections: ["exit"] },
      { title: "Forecasts (advanced)", sections: ["forecast_models", "derived_latents"] }
    ] },
  { id: "run", title: "Run", top: renderRunControls,
    lede: "Work out every comparison for the open session." },
  { id: "results", title: "Results", wide: true, render: renderResults },
  { id: "settings", title: "Settings", top: renderProgramSettings, sections: ["run"],
    lede: "Things most people never need to change." },
  { id: "developer", title: "Developer", wide: true, render: renderDeveloper,
    lede: "Tools for developers, by input section: re-run one pipeline stage from a saved run, or rebuild a forecast. Then the general tools: examples and default inputs, background jobs, the inputs as JSON, and the API's documentation." }
];

// A page's deck sections, in order.
export const pageSections = (p) => p.groups ? p.groups.flatMap((g) => g.sections) : p.sections || [];
// Every deck section, in the order the pages show them.
export const sectionOrder = () => PAGES.flatMap(pageSections);

export const INPUTS_PAGE = "inputs";
