// THE PAGE LAYOUT. Reorganizing the GUI = editing this list: the pages (tabs) in order, and what each shows.
// A page is {id, title, lede, top?, sections?, render?}, drawn in that order: `top` = a panel from pages/ shown
// first; `sections` = deck sections by id (rendered from sections/, with a section nav when there are several);
// `render` = a page renderer from pages/. Nothing else hard-codes where things go: move a section to another page,
// reorder tabs, or split a page here, and the nav, the server-check counts and the error links follow.

import { renderDeveloper } from "./pages/developer.js";
import { renderResults } from "./pages/results.js";
import { renderRunControls } from "./pages/run.js";
import { renderSessionsPage } from "./pages/sessions.js";

export const PAGES = [
  { id: "sessions", title: "Sessions", render: renderSessionsPage,
    lede: "A session is a saved set of inputs (plus the input files they name). Every save is a new revision, so nothing is overwritten; open any session at any revision, start from a shipped example, and back sessions up as files." },
  { id: "inputs", title: "Inputs",
    lede: "The inputs for a run, one section per panel (field-by-field reference: README.md, section 5). Every change is checked by the run's own validators; problems show next to the field. The derived previews are approximate.",
    sections: ["scenario", "forecast_models", "derived_latents", "acquisition", "financing", "carrying_costs",
      "rental_operations", "personal_use", "taxes", "rent_reference", "capital_markets", "exit"] },
  { id: "run", title: "Run", top: renderRunControls, sections: ["run"],
    lede: "Run the open session (results land on the Results page), then below: how the run reports and computes (section 13) and what it will run." },
  { id: "results", title: "Results", render: renderResults,
    lede: "Every plot the code can draw, from any saved run: pick a run, then a plot type, then its saved data (a model, a rent case, a buy scenario, or the whole run), and the plot is drawn on demand (runs save plot data, not pictures). The run's summary and warnings are here too." },
  { id: "developer", title: "Developer", render: renderDeveloper,
    lede: "Tools for developers: re-run one stage from a saved run, save the current inputs as a shipped example or as the default inputs, the server's background jobs, the inputs as JSON, and the API's own documentation." }
];

export const HOME_PAGE = "inputs";
