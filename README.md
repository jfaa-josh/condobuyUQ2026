# Upshot — User Manual

<!-- intro -->
### Know the odds before you buy.

Most buy-or-don't calculators hand you one number built on one guess about the future. Upshot gives you the odds.
It forecasts home prices, markets, rents and costs as ranges fitted to decades of real data, and carries that
uncertainty through every dollar: the loan, property tax and HOA dues, rental income and management fees,
depreciation, income taxes, and the tax bill when you sell.

The answer: the chance that buying leaves you wealthier than your alternative, how much it could win or lose by,
and what drives the risk.

Built by a former NASA engineer and an award-winning real estate agent and investor.

**How it works:** describe the property and what you'd do instead → pick the values to compare → run, and read
the odds.
<!-- /intro -->

---

Upshot (the code's name: condobuyUQ2026) answers one question with its uncertainty attached:

> **Should I buy this property, or do something else with the money?**

"Something else" is your choice (see [4.1](#41-scenario-every-sweep-lives-here)): **rent a place and invest the
cash** (the default), or **just invest the cash**; comparing two properties is planned. The property can be a rental
(short-term, run by a manager or by you) or only for your own use, and part of the price can be a gift or a 0%
loan. The shipped example is a condo in Keystone, CO.

For each scenario you define (closing date, holding time, price, tax home state, rental manager, how much you use
the place, ...) it computes the distribution of

    ΔW = W_buy − W_other

your wealth at the sale if you buy, minus your wealth on the other side. (The code and the saved columns call the
other side "rent", from the original buy-vs-rent question: `W_rent`, `p_buy_beats_rent`.) It reports **P(buying
wins)** = P(ΔW > 0), ΔW's median and uncertainty bands, the expected wealth of each side, and **what drives the
uncertainty**. Everything is computed in closed form (no Monte Carlo sampling): a handful of fitted random
processes drive every uncertain input, and the math carries that uncertainty through to ΔW.

> **Status.** The model is complete end to end. The shipped example's inputs are partly real data and partly
> **illustrative values** (its notes say which); replace them with your own before trusting any result. This is a
> decision aid, not financial or tax advice (see [Disclaimer](#10-disclaimer)).

---

## Contents

1. [Quick start](#1-quick-start)
2. [Using the GUI](#2-using-the-gui)
3. [Validation: what's checked](#3-validation-whats-checked)
4. [Input reference](#4-input-reference)
5. [Methodology](#5-methodology)
6. [Reading the results](#6-reading-the-results)
7. [Assumptions and implementation choices](#7-assumptions-and-implementation-choices)
8. [Known limitations and planned refinements](#8-known-limitations-and-planned-refinements)
9. [How-to recipes](#9-how-to-recipes)
10. [Disclaimer](#10-disclaimer)

**Advanced** (setting up, where things are kept, changing the code):

11. [Setup in detail](#11-setup-in-detail)
12. [Data, storage and reproducibility](#12-data-storage-and-reproducibility)
13. [For developers](#13-for-developers)

---

## 1. Quick start

Requirements: [uv](https://docs.astral.sh/uv/) (it installs the pinned Python, 3.14.x, and every dependency) and
a modern web browser.

```bash
uv sync                                  # create the virtual environment
uv run python run/serve.py               # start the local server, then open http://127.0.0.1:8000/
```

In the browser:

1. The **Start page** offers three ways in: **open the example** (Example: condo in Summit County, CO),
   **continue** your latest saved session, or **start blank**.
2. On the **Inputs** tab, fill in one section at a time (the list at the left shows them all; Back and Next are at
   the bottom). Every change is checked at once: amber counts are blanks left to fill in, red counts are mistakes
   to fix. **Go to the next one** takes you to each.
3. Click **Save as...** in the bar at the top, name the inputs, and click **Save** (an example's
   copy keeps the example's files).
4. Click **Run** in the bar at the top. It shows the time as it runs; a couple of dozen comparisons take about a
   minute.
5. Click **Run done · see results** (or open the **Results** tab). The answer is at the top, then every plot.

A run needs some files in the *workspace* (fitted forecast models, their raw data, and your input files). A
fresh clone has none of them: download the forecast data with each model's **Download and fit** button (Inputs,
Forecast models; see [11.3](#113-the-forecast-data-download-once-then-keep-it-current)), and see
[Setup in detail](#11-setup-in-detail) for the rest. If anything is missing, the run refuses to start and lists
exactly what to fix.

---

## 2. Using the GUI

Start the server with `uv run python run/serve.py` (`--port 8001` for another port) and open
http://127.0.0.1:8000/. The server only listens on your own computer. The page needs the server running.

### 2.1 The bar at the top (every page)

It stays in view as you scroll.

- **Current session:** what's open, in a color used on every page: green = a saved session, blue = an example, gray =
  "Untitled" (blank inputs, not saved yet). Click it to go to Sessions.
- **unsaved changes:** you've edited since the last save. Opening something else, or leaving the page, asks first.
- **The checks:** "ready to run", or how many inputs are left to fill in (amber) or need fixing (red). Click it to go
  to the next one.
- **Save** saves the open session (off when nothing changed). **Save as...** asks for a name, then saves a new session.
- **Run** saves any changes (asking for a name first if the inputs were never saved) and runs. While it runs, the bar shows the time; when it's done, it links to the results.
- **The logo, name and subtitle** (top left) go back to the Start page. The subtitle follows the comparison picked under
  What to compare ("Buy, or rent and invest?", "Buy, or just invest?").

### 2.2 Sessions

A **session** is a saved set of inputs plus the files they name.

- **Current session:** a colored card with what's open and when it was saved. **Save**, **Save as...** (a new session;
  asks for a name and an optional note) and **Rename...** (the name and note only; the inputs don't change).
- **Saved sessions:** click the box to open the list, type to search, and pick one. Then **Open** or **Delete** it. To
  delete several, tick their boxes (Ctrl+click and Shift+click work too). Deleting asks first and is permanent. Runs
  made from a deleted session stay on Results. If the open session is deleted, its inputs stay on screen, unsaved.
- **Earlier versions** (shows when the picked session has any): each save, including the one Run makes, keeps the
  previous version. **The last 5 versions are kept, counting the current one**; a new save deletes the oldest. Open an
  earlier version to look at it or go back to it: saving it makes it the newest. Runs keep their own copy of their
  inputs, so they never depend on an old version.
- **Start from an example, or blank:** an example (see [2.8](#28-default-inputs-and-examples)) opens **read-only**. Edit
  anything, but saving makes a **new session**, with the example's files; the example never changes.
- **Export and import:** to email a session, move it to another computer, or keep a spare copy. **Export** saves the open
  session and its files as one file (if there are unsaved changes, it offers to save them first). In Chrome and Edge
  you choose the folder; in other browsers it goes to Downloads. **Import** opens such a file, from any folder, as a
  new session.

Opening anything takes you to Inputs, and a message says what's now open.

The address bar records what's open (`?session=…&revision=…&boot=…` or `?example=…`), so a reload reopens it while
the server keeps running. After the server restarts, that address opens the default inputs ("Untitled") instead.
(`boot` identifies the server run that wrote the address.)

Saving doesn't need finished inputs (drafts are fine). The one exception: a value the page itself rejects, such as a
blank number or one out of range, was never stored. Save and Run wait until you fix it (see
[Validation](#3-validation-whats-checked)).

### 2.3 Inputs

One section at a time. The list at the left groups them by topic and shows each one's counts; on a narrow screen
it's a menu at the top. These are the same sections as in the [Input reference](#4-input-reference):

| In the GUI | Reference | In the GUI | Reference |
|---|---|---|---|
| What to compare | [4.1](#41-scenario-every-sweep-lives-here) | Taxes | [4.9](#49-taxes) |
| Property information | [4.1b](#41b-property-information) | Cost of renting instead | [4.10](#410-rent-reference) |
| Purchase and cash | [4.4](#44-acquisition) | Investing the cash instead | [4.11](#411-capital-markets) |
| Mortgage | [4.5](#45-financing) | Selling the property | [4.12](#412-exit) |
| Ongoing costs | [4.6](#46-carrying-costs) | Forecast models | [4.2](#42-forecast-models-the-three-founding-processes) |
| Renting it out | [4.7](#47-rental-operations) | What drives each cost | [4.3](#43-derived-latents) |
| Using it yourself | [4.8](#48-personal-use) | How results are calculated (Settings tab) | [4.13](#413-run-on-the-settings-tab) |

- Each field has a one-line hint; **More** has the rest. A **compared** badge marks the inputs that take several
  values. They all work the same way: the values picked are chips (× removes one; at least one stays), and beside them
  is one way to add another: a list of what isn't picked yet (tax home states, plans, the gift's payback, managers;
  picking one adds it), or a box and **Add** for whole dollars (the price), years and months (the time until you
  sell), or a month and year (the closing date).
- **Switches** under What to compare turn whole parts on and off; each sits just above the choice it hides, so a
  toggle shows what goes and comes back: with **Rental property** off, Renting it out and
  the manager choice are hidden; with **Gift or 0% loan** off, its amount and its payback choice are hidden; with
  **Investing only** picked, Cost of renting instead and the other-lodging costs are hidden. A hidden section's place
  in the list disappears, and Back and Next skip it. Hidden inputs keep their values, unused.
- **Show technical names** (under the list) adds each field's name in the code and its kind. Your browser remembers
  the choice.
- **Quick check**, at the end of most sections, shows key numbers worked out from your entries. They're approximate:
  the run does the real math. **Show the details** opens the longer tables (the Mortgage section shows its table
  open: it's the whole check).
- The property's fixed facts (the street address, where it is, the listing sheet, the assessor's values by year and
  the tax rates, the HOA dues and the once-a-year charge's month, the heating type) are entered once, under
  **Property information**, and used everywhere they're needed. Its property-tax part starts with a short note on
  how the tax is worked out, and its quick check shows the state's rules applied to the value at closing.
- The street address names things: each run's label starts with it (the Results run list), and a new session is
  offered it as its name.
- Property-tax rates are entered in mills, as on the bill (38.219). The inputs store the fraction (0.038219).
- **Warnings** (amber, under a field and above Run) never block a run: today, a personal-use plan that could make you
  a resident of the property's state ([4.9](#49-taxes)).
- Forecast models also shows how current each model's data is, with a button to download newer data (see
  [11.3](#113-the-forecast-data-download-once-then-keep-it-current)).

### 2.4 Run

- It says how many ways of buying, and of the other side, the inputs produce. Run time grows with the ways of
  buying. Any warnings are listed above **Run**; they don't stop it.
- **Run** (here or in the bar at the top) saves changed inputs first (inputs never saved before need a name), then
  runs them in the background. It's off while any input needs attention; **Show me** goes to the next one.
  The server also checks the files a run needs, and lists anything missing at its field.
- With automatic forecast updates on (Settings tab), the run first downloads newer data for any out-of-date
  forecast model not already checked in the last 12 hours.
- **Show the log** follows the run. Runs go one at a time; a page reload keeps watching a running one.

### 2.5 Results

Pick a **run** (newest first). Then, from top to bottom:

- **The answer:** which side is more likely to win, buying's best chance, and one row per comparison with the chance
  that buying wins, the typical gain or loss, and its likely range (see [6.1](#61-the-answer-results-tab)). A
  **residency?** badge marks a comparison whose own nights could make you a resident of the property's state. The
  summary plot is under it. **Show all columns** has every saved number.
- **Warnings** about this run, closed until you click them.
- **Plots:** pick the question, then the plot, then the closing date, holding time, price, manager, plan and so on. Only choices this run
  has are listed. A plot is drawn when you first view it. Pick "All runs" to look across runs, including stage
  re-runs.
- **Manage** (closed until you click it): tick runs and **Delete selected**.
  - A run goes with its results, models and plot data. A run in progress can't be deleted until it finishes.
  - A **stage re-run** is a run of its own, deleted only when you pick it: it holds copies of everything it used. If
    the run it came from is gone, "From" says "(source deleted)".
  - It also shows the disk space taken by the database and the plot pictures (see
    [Data, storage and reproducibility](#12-data-storage-and-reproducibility)).

### 2.6 Settings

Things most people never need to change.

- **Program settings** apply to every session and aren't saved in one (they live in `workspace/settings.json`):
  - **Keep the forecast data up to date automatically** (on by default): updates out-of-date forecast data when the
    program starts and before each run; see [11.3](#113-the-forecast-data-download-once-then-keep-it-current).
- **How results are calculated**: the ranges shown, the precision, and when to warn
  ([4.13](#413-run-on-the-settings-tab)). These are inputs like any other: saved with each session and checked the
  same way.

### 2.7 Developer

One panel per input section, in the order the Inputs and Settings tabs show them (the inputs themselves stay there),
holding that section's developer tools:

- **Re-run one stage**: pick a saved run at the top of the page; each section offers its own pipeline stages (a
  build stage, or a case stage for one scenario), re-run into a new "stage re-run" with the same inputs, models and
  upstream results, so a stage can be checked in isolation. (ΔW is under How results are calculated; the loan and
  tax classification is under Using it yourself.)
- **Forecast models**: **Rebuild now** for each founding fit runs its build script (a live download)
  whether or not its data is out of date, with the script's log.

Then the general tools:

- **Examples & default inputs**: the only place the shipped files are written (see [2.8](#28-default-inputs-and-examples)),
  each from the inputs currently open: **Save as a new example** (a new id; an existing id is refused), **Update an
  existing example** (type its id to confirm; its notes are kept), **Replace the default inputs** (type `default` to
  confirm).
- **Background jobs** of this server process, **the inputs as JSON**, and a link to the interactive API docs
  (`/docs`).

### 2.8 Default inputs and examples

Two kinds of inputs ship with the program, tracked in git next to the code (not in your workspace):

- **The default inputs** (`src/condobuyuq2026/defaults/default_inputs.yaml`): the blank inputs the GUI starts with. Every input
  field is present with a generic placeholder (zeros, blanks, one generic manager/plan/source/bill), except
  section 13 (`run`), whose values are the real recommended settings. Its only purpose is to give you a complete,
  empty form; running it means nothing.
- **Examples** (`src/condobuyuq2026/examples/<id>/example.yaml` + `files/`): complete, realistic inputs to learn from
  or start from, each with a name, a description, `notes` (where its values came from) and its input files. Today:
  **Example: condo in Summit County, CO** (`summit_county_condo`).
- Both are stored in the current inputs format (version 4, 2026-12-07). Older saved sessions, exported files and runs
  are converted when they're opened (see [12](#12-data-storage-and-reproducibility)).

Both are YAML files in the same format a session stores (the inputs without the `{kind, value}` wrappers), so they
can also be read and edited by hand. Normal use never changes them: examples open read-only, and only the
Developer tab's dedicated actions write them. After changing one, commit it with git. Your own sessions live in the
workspace database instead.

### 2.9 Help and the Start page

- **The Start page** opens with a short introduction to the program (the "Know the odds before you buy" block at the
  top of this manual), then the three ways in.
- **Help** (a tab) is this manual, rendered from `README.md` each time the page loads, so it's never out of date. One
  section shows at a time, with the contents at the left; the Advanced sections (setup, storage, developers) are
  listed last. The search box lists every heading whose text mentions what you type. Links inside the manual work.
- Each input section has a **Help** link (top right) that opens its part of the input reference ([4](#4-input-reference)).

---

## 3. Validation: what's checked

Validation makes sure the inputs are **valid** (complete, of the right type, within limits, consistent with each
other), so a run doesn't fail halfway. It does **not** judge whether your numbers are **sensible**: garbage in,
garbage out. Four layers, from earliest to latest:

1. **Instant checks in the browser.** A value the page can't accept (a blank number, text, out of range) gets a red
   outline and a message. It isn't stored: the inputs keep the last good value. So that nothing runs or saves with a
   value you don't see, **Save and Run are blocked** until it's fixed.
2. **Input validation** (`input_deck.validate_deck`, the single source of truth): runs on every edit in the GUI
   and again before any run. It checks:
   - **types and limits**: numbers are numbers, fractions are in range, months are 1–12, whole numbers where
     needed, probabilities in (0, 1);
   - **completeness**: every field present, all 12 months listed, at least one included rental source, at least
     one manager and plan;
   - **consistency between fields**: sweep names exist in the managers and plans lists; no sweep repeats a value;
     every `latent` names a real latent; the states have tax data (the property's state needs property-tax data,
     and its county and town must exist there); derived-latent weights' squares add up to ≤ 1; the outer band lies
     outside the report band; size-scenario probabilities and utility weights add up to 1. Inputs that a switch
     turns off ([4.1](#41-scenario-every-sweep-lives-here)) aren't checked, except one: with **Rental property**
     off, the utilities calibration can't be `history` (it needs the rental history).

   Every problem is shown in plain words under its field, counted in the section list and on the page tab, and
   listed at the top of the page (each links to its field; hover for the exact message). A blank that hasn't been
   filled in counts as **left to fill in** (amber); anything else is **to fix** (red). Both block Run, not Save. Some
   checks can't run until a blank is filled in, so more may appear as you go. The Input reference ([section 4](#4-input-reference)) gives each field's
   limits.
3. **Preflight**, when a run is started: everything in layer 2 plus the **workspace files** a run needs: the three
   fitted forecast models and their raw data exist, and the input files the inputs name exist and have the right
   columns. If anything fails, the run doesn't start and every problem is listed at its field.
4. **Checks during the run**: a few conditions can only be found mid-computation (e.g. your cash exceeding the price
   plus closing costs, i.e. a negative loan; gas heating, which isn't supported yet). They stop the run with a
   message, and the run is marked failed.

**Warnings** don't block anything. Layer 2 gives three today. **Down payment**: below the usual lender minimum
for a loan your comparisons can have ([4.5](#45-financing)). **Main home**: `main_home` on with a plan of fewer than
183 nights a year there. **Residency**: a personal-use plan with at least as many nights
a year as the property state's residency limit (Colorado: 183), while your tax home state is a different one. That
state may treat you as a resident, and its income tax would then apply to all your income. The run doesn't change
your choice or skip the comparison; it says so under the field and above Run, and marks those results
**residency?** (summary column `residency_doubtful`). Check with a tax adviser.

Separately, a finished run lists **warnings** (stale forecast data, poor forecast-model coverage, a heavy
special-assessment tail, tax and ΔW flags): notes about the results, not validation (see
[6.2](#62-warnings)).

---

## 4. Input reference

Every input, section by section: what to enter, its units and limits, and how the model uses it. The GUI shows a
short hint for each field; this is the full reference. The GUI uses plainer section names
([2.3](#23-inputs) has the list); "section N" below means 4.N. Money is in USD. **Closing-date dollars** means dollars
as of the closing month. Limits listed here are enforced: a value outside them shows an error at its field and
blocks a run.

### 4.0 Conventions

- **Kinds.** A scalar input is a **constant** (one value) or a **sweep** (a list of values; each becomes its own
  scenarios). Sweeps are deliberately few, all in section 1: `purchase_price`, `horizon_months`, `closing_date`,
  `residency_state`, `gift_or_loan_repaid_at_sale`, `rental_manager`, `personal_use_plan`. Everything else has one
  value per run. A sweep may not list the same value twice.
- **Switches.** Three section 1 constants decide which parts of the model run at all: `comparison`,
  `rental_property` and `gift_or_loan`. An input that a switch turns off keeps its value but isn't used or checked.
- **Compound inputs** in section 6 have their own shapes: `market_value` (a stair-step schedule), `hoa_dues_annual`
  (known value + growth), `insurance_annual` and `maintenance_annual` (guess + growth), `special_assessment`
  (frequency × size), `utilities` (three categories).
- **No hand-entered probability distributions.** Uncertainty comes from the fitted random processes (sections 2–3),
  from fits to your own rental data (section 7), and from the special-assessment model (section 6). Everything
  else is a value you know or estimate.
- **Growth.** Every cost or price that changes over time names a **latent**: a founding process (`general`,
  `home_price`, `market`) or a derived latent (`construction_cost`, `insurance`, `maintenance`, `adr`, `utilities`),
  by its key. The latent's fitted process supplies both the expected growth and how its uncertainty widens over
  the horizon; no growth rate or spread is entered anywhere. Fields: section 6's `growth.latent` (HOA, insurance,
  maintenance, special assessments, utilities) and `market_value.latent`; `rental_operations.adr_growth_latent`,
  `personal_use.alternate_lodging_growth_latent`, `rent_reference.lease_growth_latent`.
- **Two-part costs.** Purchase closing costs and selling costs are `fixed_fees + percent_of_price × price`: a dollar
  amount that doesn't scale with price plus a fraction that does.
- **Derived, never entered:** the loan amount, the loan occupancy class, the tax use class, the sale month (= the
  closing date + the holding time), and each month's rentable nights.
- **Example values** in the shipped example are labeled as examples or placeholders; replace them with your own.

### 4.1 Scenario (every sweep lives here)

What buying is compared with, three switches, and every sweep. The full run is the cross product closing_date ×
horizon_months × residency_state × purchase_price × gift_or_loan_repaid_at_sale (only with the gift or loan on) ×
rental_manager (only with the rental on) × personal_use_plan. Watch the count: each way of buying takes about the
same run time (the Run tab shows the count).

| Field | Kind | Enter | Notes |
|---|---|---|---|
| `comparison` | constant | `rent_and_invest` or `invest_only` | **The other side** of every comparison. `rent_and_invest`: you rent a comparable place (section 10) and invest your own cash (section 11); if you buy, you pay for other lodging when you're not in the property (section 8). `invest_only`: you only invest the cash; there is no lease and no other lodging on either side, so the comparison is the property against the investments alone. Comparing two properties (`another_property`) is planned; the GUI shows it greyed out. |
| `rental_property` | constant | `true` / `false` | **Rent it out** when you're not using it. Off: no rental income, no manager, the property is a second home for the loan (or your main home, with `main_home` on) and personal-use for taxes; section 7 and `rental_manager` are unused. |
| `main_home` | constant | `true` / `false` | **Your main home**: you'd live there most of the year. It needs the property's state among the tax home states (a run won't start otherwise), and applies only to the comparisons whose tax home is that state (a Florida tax home can't have a Colorado main home). Such a comparison gets a main-home loan (the lowest rate and down payment, [4.5](#45-financing)), deducts loan points at once, and can use the home-sale exclusion (§121) at the sale. A plan with fewer than 183 nights a year there is warned about: a lender, or the IRS, may not accept it as your main home. Off (the default): a second home or an investment, as before. |
| `gift_or_loan` | constant | `true` / `false` | **A gift or 0% loan** toward the purchase (from family, say). Off: `acquisition.gift_or_loan` and `gift_or_loan_repaid_at_sale` are unused (counted as 0). |
| `purchase_price` | sweep | whole USD > 0 | The real purchase-price input. |
| `horizon_months` | sweep | whole months, 1–600 (the GUI takes years and months) | The holding time, from closing to the sale. **Both sides always cash out at the end, and both are taxed** (not a toggle): you sell the property, the other side sells its portfolio. Taxing both is what makes the comparison fair; otherwise the side that never realizes its gains looks better. A time that isn't whole years ends with a **short final year** ([5.3](#53-scenarios)). The models are built out to the longest time, rounded up to whole years. |
| `closing_date` | sweep | `"YYYY-MM"`, 2000–2100 | **Timestep 0 of every projection**: scenario month 0 is the closing month and the holding time counts from it. The real calendar month matters because the model is seasonal and calendar-based: month-keyed inputs (rental occupancy and rates, personal-use days, utilities, alternate lodging, the lease) line up with calendar months from here; tax years and reassessments are calendar years (holding year n = closing year + n − 1); the HOA's once-a-year charge lands in its billing month (`property.hoa_association_month`); the lease steps up on closing anniversaries; and dollar figures from other years are restated to closing-date dollars. Several dates are compared side by side; the date-dependent models are built once per date ([5.3](#53-scenarios)). Figures that don't belong to one comparison (the GUI's quick checks) use the first date. |
| `residency_state` | sweep | a state with tax data (today `CO`, `FL`) | Your **tax home state** (where you're a resident for income tax), on both sides alike: its income tax (Florida: none). Warned about, never changed: a plan that reaches the property state's residency limit ([3](#3-validation-whats-checked)). |
| `gift_or_loan_repaid_at_sale` | sweep | `true` / `false` | With `gift_or_loan` on. `true`: the full amount (0% interest, so just the amount) comes out of the sale proceeds. `false`: it's never repaid within the model (a gift, forgiven, or repaid later from other money). Buy side only, so listing both doubles the ways of buying but not the other side. |
| `rental_manager` | sweep | names from section 7's `managers` | With `rental_property` on. Each name is its own set of ways of buying (not of the other side). Only the fees and the loan class change with the manager; occupancy and nightly rates come from all included rental sources either way. `self` (manage it yourself) is always there. |
| `personal_use_plan` | sweep | names from section 8's `plans` | Each name is its own set of ways of buying. A plan changes your rented nights, the tax use class (the §280A 14-day / 10% line; each scenario's classification records how many personal days you have left before crossing it) and utilities. Alternate lodging is the same for every plan. |

### 4.1b Property information

The property's fixed facts, entered once and used wherever they're needed (`property` in the inputs).

| Field | Enter | Notes |
|---|---|---|
| `state`, `county`, `municipality` | keys from the tax data (today `CO`, `summit`, `keystone`); county and town may be blank | Where the property is: the tax layers (federal always applies) and the property-tax mechanic. The GUI lists only states with property-tax data, then that state's counties and towns. Under `rent_and_invest` the other side's comparable place is assumed to be here too. |
| `address` | text, **required**, ≤ 120 characters | The street address and unit (the state, county and town are the fields above). It names your runs (a run's label starts with it, shown in the Results run list) and is the name offered when you save a new session. Nothing is worked out from it. |
| `property_type` | `condo`, `townhouse`, `house`, `other`, or blank | Records only today. |
| `bedrooms`, `bathrooms`, `square_feet`, `year_built` | numbers, optional | Records only: kept with the inputs; nothing is worked out from them yet. |
| `percent_improved` | percent, 0–100 | "% Improved" from the property/listing sheet: the building's share of the value (vs land). Only the building depreciates, so the depreciable basis = percent_improved% × (price + purchase closing costs). A condo sheet typically shows 100. If a sheet shows land and improvement values instead, enter improvement ÷ (land + improvement) × 100. |
| `assessor_values` | a table of `{year, value}`, at least one row | The county assessor's value by reassessment: `year` = the year it took effect (Colorado: odd years), `value` = the **actual value** on the notice of valuation, USD > 0. That's the assessor's estimate of market value, **not** the much smaller "assessed value" on the same notice (the tax step works that out) and not the sale price. The latest row at or before the closing year is the **value at closing**; it must still be in effect then (a closing after the next reassessment needs that year's row: the run refuses otherwise, for every closing date). Earlier rows are optional and fit the forecast to this property ([4.6](#46-carrying-costs)). Rows after the closing year aren't used. The GUI marks the row at closing and keeps a warning under the table naming the next reassessment year. |
| `mill_levy.local`, `mill_levy.school` | fractions (the GUI takes mills: 38.219 → 0.038219) | This property's tax rates, from its bill: every local levy except the school district's, and the school district's. |
| `hoa_annual_dues`, `hoa_annual_association_dues` | USD ≥ 0 | Today's HOA dues per year (the monthly dues × 12) and the once-a-year charge. 0 without an HOA. How they grow is section 6. |
| `hoa_association_month` | `jan` … `dec` | The month the once-a-year charge is paid (it was always January before 2026-12-07); the dues per year are spread evenly over the months. The GUI shows it only when there is a once-a-year charge. |
| `heating_type` | 0–4 | 0 included in the HOA, 1 electric resistance, 2 cold-climate heat pump, 3 heat pump with electric backup, 4 gas (not supported yet: a run stops). The rest of the heating inputs are in section 6's utilities. |

### 4.2 Forecast models (the three founding processes)

Each entry names a fitted model (`model_name`), saved by its `run/manual/build_*.py` script as
`workspace/models/<model_name>/fit.json` with its raw data in `workspace/data/raw/<model_name>.csv`. The standard
fits are `bls_cpi_all_nsa`, `fred_denver_homes` and `yfinance_spx`; updating one rewrites it in place, and the GUI
shows the months of data it holds and whether it's out of date (see
[11.3](#113-the-forecast-data-download-once-then-keep-it-current)). The fit's parameters come from the data, not from
your inputs. The GUI's picker lists the fits in your workspace. How the fits work is in [5.2](#52-the-random-processes).

| Field | What it is | Used for |
|---|---|---|
| `general` | US CPI-U, all items, not seasonally adjusted (BLS series CUUR0000SA0): general inflation. It does NOT cover Summit-County-specific costs (see `home_price`) or this property's own cost drivers (those are derived latents). | Inflation-like growth (through derived latents); restating dollars from other years (rental ADRs, utility bills) to closing-date dollars. |
| `home_price` | S&P/Case-Shiller Denver-metro home price index, NSA (FRED `DNXRNSA`). A metro index, not Summit County or Keystone (no mountain-resort index exists; the best available proxy). | Growing the purchase price to the sale price (section 12); the trend behind the assessor's market value (section 6). |
| `market` | S&P 500 **price** index (`^GSPC`, Yahoo Finance): the other side's opportunity-cost engine. Price return only; dividends are added separately (section 11). | The invested portfolio and the difference fund. |

### 4.3 Derived latents

Growth drivers that aren't founding processes. Each is a weighted blend `{market: a, home_price: b, general: c}`:

    X_t = a·market_t + b·home_price_t + c·general_t + sqrt(1 − a² − b² − c²)·own_t

Limits: each weight a number (normally 0 to 1); **a² + b² + c² ≤ 1**. The shortfall is X's own, independent share.
How they're built is in [5.2](#52-the-random-processes). **The weights are reasoned placeholders**, not fitted;
fitting them to your own rental and utility history (with plots) is a planned refinement.

| Latent | Grows |
|---|---|
| `construction_cost` | HOA dues and special-assessment sizes (construction and repair costs) |
| `insurance` | insurance (and sets how uncertain its starting guess is) |
| `maintenance` | maintenance (and sets how uncertain its starting guess is) |
| `adr` | the nightly rate (secular pricing power; its level and seasonal shape come from the rental sources), and by default the lease and alternate lodging: the same rental market |
| `utilities` | the utility bills (every category, add-ons included; their level and seasonal shape come from section 6) |

**Assumption:** the three founding processes are treated as uncorrelated with one another (see
[Limitations](#8-known-limitations-and-planned-refinements)).

### 4.4 Acquisition

| Field | Enter | Notes |
|---|---|---|
| `purchase_closing_costs.fixed_fees` | USD ≥ 0 | Buy-side costs that don't scale with price: title insurance, escrow, recording, attorney fees. ("Purchase" keeps it distinct from section 12's selling costs.) |
| `purchase_closing_costs.percent_of_price` | fraction, 0 ≤ x < 1 (0.015 = 1.5%) | Costs that scale with price, such as any transfer tax. Loan points are entered under [4.5](#45-financing). No property-tax proration credit is modeled (see [Assumptions](#7-assumptions-and-implementation-choices)). |
| `purchase_closing_costs.agent_fee_percent_of_price` | fraction, 0 ≤ x < 1 (0.025 = 2.5%) | **Your agent's fee**, when you pay your own (buyer's) agent; 0 when the seller pays it. Since 2024 buyers often agree this pay directly. Added to the closing costs, so it's part of the loan math and of the tax basis (it lowers the taxable gain at the sale, and the building's share is depreciated), which is how an agent's fee is treated. |
| `personal_cash_at_closing` | USD ≥ 0 | **Your own** money toward closing (the down payment, not the gift or loan). This is also exactly what the other side invests: your own cash wouldn't disappear if you didn't buy. |
| `gift_or_loan` | USD ≥ 0 | With `scenario.gift_or_loan` on: money toward closing at no interest (a gift, or a 0% loan from family). It lowers the mortgage. Whether it's repaid at the sale is a section 1 sweep. Never invested on the other side (it exists only to fund a purchase). Off: counted as 0. |
| `initial_furnishing` | USD ≥ 0 | One-time setup cost (furnishing), a cash outlay at closing; not depreciated (too small to be worth the complexity). The other side has no furnishing cost. |

(The building's share of the value, `percent_improved`, is in [4.1b](#41b-property-information).)

Derived: closing costs = fixed fees + (percent of price + agent's fee) × price; total cash outlay = personal cash +
gift or loan; **loan = (price + closing costs − total cash outlay) / (1 − points)**: the points are paid out of the
loan, so it grows to cover them (it can't be negative: a run stops if your cash exceeds price plus closing costs).
A down payment (1 − loan / price) below the lender's usual minimum ([4.5](#45-financing)) is warned about under
`personal_cash_at_closing`.

### 4.5 Financing

**The loan type** (the lender's occupancy class) is derived, not entered (the tax code's own classification is the
tax use class, decided by day counts). For each comparison:
- `primary_residence` (main home) only with `scenario.main_home` on **and** a tax home state equal to the
  property's state. A Florida tax home never gets a Colorado main-home loan, however many nights you spend there.
- Otherwise, not rented out (`rental_property` off): `second_home`.
- Otherwise, rented through a company (`managed_by: company`): `investment`.
- Otherwise, managed yourself: `self_managed_rental_loan` (`second_home` or `investment`; ask your lender).

**The kind of loan** (`loan_product`) is chosen once for every comparison:
- `fixed`: an ordinary fixed-rate loan at the loan type's rate.
- `interest_only`: interest only for `interest_only.years`, then principal and interest over the rest of the term
  (a higher payment). Rate: the loan type's rate + `interest_only.rate_premium`.
- `dscr`: an investor loan qualified on the rental's income instead of yours, at `dscr.rate`. Only for a rental: a
  comparison that's your main home (or a property that isn't rented out) gets `fixed` instead; a run won't start if
  no comparison can have a DSCR loan. The results warn when the first year's expected rent is below
  `dscr.min_ratio` × (principal and interest + property tax + insurance + HOA dues), the lender's usual test.
- An adjustable rate (ARM) and refinancing are not modeled (the Mortgage page shows them greyed out).

`non_warrantable_premium` is added to every rate. Results show each comparison's loan (e.g. "investment loan ·
fixed-rate · 7.25%").

**Points** (a fraction of the loan) are paid at closing out of the loan (so the loan grows: [4.4](#44-acquisition));
they aren't a closing cost and aren't in the tax basis. They're deducted as mortgage interest: all in the first year
for your main home; otherwise spread evenly over the term, with what's left deducted at the sale.

**Mortgage insurance (PMI)**, fixed-rate loans only: when the loan is more than 80% of the price,
`pmi_annual_rate` × the loan a year, charged monthly until the balance falls to 78% of the price (the automatic
cancellation point). Interest-only and DSCR loans need 20% down, so they don't carry it. Its tax: the rental share is
a rental expense; the personal share is an itemized deduction from 2026 (the 2025 law, OBBBA), reduced by 10% for
each $1,000 of income over $100,000.

**Down payment.** A down payment below the usual lender minimum is warned about, never refused (lenders differ):

| Loan | Main home | Second home | Investment |
|---|---|---|---|
| Fixed-rate | 3% | 10% | 15% |
| Interest-only, DSCR | 20% | 20% | 20% |

| Field | Enter | Notes |
|---|---|---|
| `mortgage_rate.primary_residence`, `.second_home`, `.investment` | annual fraction, 0 ≤ x < 1 | One rate per loan type; confirm with a real lender. An investment rate is typically 0.5–1 point over a second-home rate. The GUI shows only the rates your comparisons use. |
| `self_managed_rental_loan` | `second_home` or `investment` | The loan type for a rental you manage yourself. A lender may call even a self-managed rental an investment if it's rented much of the year. |
| `loan_product` | `fixed`, `interest_only` or `dscr` | The kind of loan, above. |
| `interest_only.years` | whole years, 1 to term − 1 | With `interest_only`: how long the payment is interest only. |
| `interest_only.rate_premium` | annual fraction, 0 ≤ x < 1 | With `interest_only`: added to the loan type's rate. |
| `dscr.rate` | annual fraction, 0 ≤ x < 1 | With `dscr`: the loan's rate (replaces the loan type's rate). |
| `dscr.interest_only_years` | whole years, 0 to term − 1 | With `dscr`: an interest-only start (0 = none). |
| `dscr.min_ratio` | number, 0 ≤ x < 10 (typically 1.0–1.25) | With `dscr`: the lender's rent-to-payment minimum, for the warning above. |
| `points` | fraction of the loan, 0–0.2 (0.01 = 1 point) | Paid at closing to buy down the rate (enter the rate you get with them). |
| `pmi_annual_rate` | annual fraction, 0 ≤ x < 0.1 (0.005 = 0.5%) | Mortgage insurance, above. Typically 0.3–1.5% a year, depending on your credit and down payment. The GUI greys it out, saying why, when no comparison would pay it (every loan 80% of the price or less, or an interest-only or DSCR loan); the value is kept. |
| `non_warrantable_premium` | fraction, 0 ≤ x < 1 | Added on top of the rate if the property is a condo in a project that isn't warrantable (Fannie/Freddie-eligible); 0 if it is (the common case; confirm with the HOA or a lender). |
| `loan_term_years` | whole years, 1–50 | Amortized monthly; the balance left at the horizon is paid off at the sale. |

### 4.6 Carrying costs

Each cost is built once per run into a saved projection that every scenario looks up, so an edit takes effect on
the next run. All are in closing-date dollars and grown by a named latent. **No floors or clamps**: each projection
is a genuine lognormal (costs can fall). The taxes stage deducts these costs at their **expected (mean)** values;
plots show medians and bands.

#### Property tax

The tax **mechanic** comes from the property state's tax data, not from your inputs. For Colorado (from 2026,
HB24B-1001): each component's assessed value = (market value − its value reduction) × its assessment rate, and tax
= assessed value × that component's mill levy; **local**: 6.8% after subtracting the lesser of 10% of value or
$70,000; **school**: 7.05% of full value. The classification is residential: no current Colorado law ties it to
rental activity (HB24-1299 and SB24-033 both died in 2024). Only the combined total reaches a scenario.

**No closing-day proration credit is modeled.** In a real Colorado closing, a year's property tax is billed the
following year, so the seller usually credits the buyer for the seller's share of the year up to closing (which
would reduce your cash at closing). The model instead charges a full 12 months of property tax from the closing
month on, with nothing netted against acquisition costs. Deliberately accepted (a reasonable rolling annual
estimate); revisit only if exact closing-day cash timing matters.

**`market_value`** is the **county assessor's** value for tax purposes: not the sale-price projection (which grows
the purchase price continuously with `home_price`), but a stair-step that changes only at reassessments.
"Reassessment" means the **effective date** a new value takes effect for taxes (always a January), not the window of
market data behind it:
- From closing until the next reassessment the value is **exactly the value at closing** (`initial_price` below):
  the row of `property.assessor_values` in effect at closing, known, never estimated.
- The next reassessment is that row's year + `reassessment_frequency_years` (closing October 2026 with the 2025
  value in effect: January 2027). It used to be a separate input, `first_reassessment_year`; it now follows from the
  table, per closing date.
- Then a new value every `reassessment_frequency_years`.
- The averaging window isn't an input: it's always the **first 18 months** of the cycle-long period ending at the
  reassessment (a 2-year cycle effective January 2025 averages January 2023–June 2024). The part of the window
  before closing uses real Denver-index history; the part after uses the latent's projection, so a window that's
  80% history carries only ~20% of a fully projected window's uncertainty.
- **Calibration:** the Denver-metro index supplies the trend and its uncertainty; a least-squares **line** (slope +
  intercept) converts Denver index levels into this property's dollars, fitted to its known reassessments. Every
  saved number is in dollars. The known points are the rows of `property.assessor_values` up to the value at
  closing, each with its averaging window (from its year and the cycle length); with only one point the line is a plain proportional scaling,
  with two it passes through both, with more it's a real least-squares fit. The current period always reproduces
  `initial_price` exactly, never re-derived from the line.

| Field | Enter | Notes |
|---|---|---|
| `market_value.reassessment_frequency_years` | whole years, 1–10 | Colorado: 2. |
| `market_value.latent` | a latent | The trend for later reassessments (normally `home_price`). |
| `property.assessor_values` ([4.1b](#41b-property-information)) | a table `{year, value}` | The assessor's actual values by the year each took effect: the one in effect at closing (`initial_price`) plus any past ones. With only one row the forecast is a plain scaling of the index. |
| `property.mill_levy.local`, `.school` | fractions of **assessed** value ≥ 0 | The parcel's own levies, one per component of the state's model (Colorado: local, school), stored as plain fractions: 38.219 mills = 0.038219 (the GUI asks for mills and converts). Copy them from the parcel's tax bill or assessor page: levies are set per tax area (the county, school district, fire, water/sanitation and metro districts covering the parcel), so they differ within one town. Local = every levy except the school district's. The Town of Keystone itself levies 0 mills. |

#### HOA dues (`hoa_dues_annual`, known value + growth)

| Field | Enter | Notes |
|---|---|---|
| `property.hoa_annual_dues` ([4.1b](#41b-property-information)) | USD/year ≥ 0 | Today's regular (monthly-billed) dues, annualized, exactly as billed: not a guess. |
| `property.hoa_annual_association_dues` | USD/year ≥ 0 | Today's once-a-year charge (e.g. a board-set capital-reserve line item); 0 if there is none. |
| `property.hoa_association_month` | `jan` … `dec` | The month that charge is paid. |
| `growth.latent` | a latent | Normally `construction_cost`. |

Both are real values, so there's **no uncertainty at closing**; they're combined into one starting value grown as a
single draw of the latent (so the annual charge shares the same growth and uncertainty). No separate spread (it would
wrongly be nonzero at closing) and no "dues only go up" floor (it would make a censored, non-lognormal shape). Shown as
a monthly stair-step: 11 flat payments plus a taller payment in the billing month carrying the once-a-year charge.

#### Special assessments (`special_assessment`, frequency × size)

A special assessment is a rare, lumpy, one-off bill (a new roof, siding, a reserve shortfall):
- **How many:** N ~ Poisson(`annual_rate` × horizon years).
- **How big:** each one is one of the `size_scenarios`, picked independently each time.

They're **excluded from every carrying-cost total** (the monthly total, its band, and the taxes stage's deductible
expenses): smearing a rare large bill into a smooth average would hide exactly the risk it represents. They get their
own plots and are applied as a **tail-risk overlay on ΔW**: the summary reports the chance buying wins both without and with
them. **To turn them off, set `annual_rate: 0`** (there's no separate switch).

| Field | Enter | Notes |
|---|---|---|
| `annual_rate` | expected assessments per year ≥ 0 | Source it from the HOA's reserve study; higher for older buildings or an underfunded reserve. 0.05 ≈ one every 20 years. |
| `size_scenarios` | a list of `{label, amount_today_usd, probability}` | Possible sizes of ONE assessment in today's dollars; `probability` is the chance it's that size given that one happens, so they must add up to exactly 1. Amounts ≥ 0, labels unique. |
| `growth.latent` | a latent, or `none` | Grows each size from today's dollars to the payment month's dollars along the latent's **median** path (normally `construction_cost`: assessments pay for construction work). `none` keeps today's dollars. |
| `timing` | `uniform` or `worst_case_year1` | When they're paid. `uniform`: any month of the horizon equally likely; sizes use the average growth multiplier over the horizon. `worst_case_year1`: all paid at closing (no size growth yet, but the longest time for that cash to have earned market returns instead: the worst case for the ΔW overlay). |
| `k_max` | whole number ≥ 1 | The most assessments counted. The chance of MORE than k_max is **folded into** the k_max outcome ("k_max or more"), which keeps probabilities summing to 100% but slightly understates the cost in those rare cases (4 assessments counted as 3). The run warns when that folded-in chance exceeds section 13's `special_assessment_tail` (default 1%); then raise k_max. |

#### Insurance and maintenance (`insurance_annual`, `maintenance_annual`, guess + growth)

| Field | Enter | Notes |
|---|---|---|
| `insurance_annual.initial_guess_premium` | USD/year > 0 | Your best guess at the current annual premium of a short-term-rental-rated policy (not a standard homeowner's policy). |
| `insurance_annual.growth.latent` | a latent | Normally `insurance`. |
| `maintenance_annual.initial_guess_mean` | USD/year > 0 | Your best guess at today's annual maintenance. A rule of thumb like ~1% of the price is a fine way to pick it, but enter dollars (a fraction of the price would tie it to each scenario's price). |
| `maintenance_annual.growth.latent` | a latent | Normally `maintenance`. |

Because these are guesses, each also carries a **constant level uncertainty** equal to its latent's long-run
(stationary) variance, σ²τ/2: uncertainty about today's level, not compounding with the horizon. On top of that comes
the latent's growth. No floors: premiums and costs can fall.

#### Utilities (`utilities`, three categories)

The observed average bill is split into three kinds of cost:
1. **Flat:** independent of temperature and occupancy (service charges, trash, TV/internet).
2. **Occupancy-driven:** scales with occupied days, not temperature (non-heating electric and gas, water).
3. **Heating:** scales with occupancy **and** temperature, through heating degree-days (HDD: how far the day's average
   outdoor temperature sits below the **balance point**, the outdoor temperature at which the heat comes on). Occupied
   and vacant days each have their own thermostat setpoint (vacant = freeze protection).

- **Balance point = setpoint − a gains offset.** The unit's own non-heating electricity (lights, appliances, fridge)
  ends up as heat indoors, so the heat comes on only below the setpoint minus that offset. The offset is **not an
  input**: it's calibrated from your own numbers (the electric bill's flat and occupancy-driven parts are the gains;
  the cost per degree-day gives the heat loss), separately for occupied days (all electric gains) and vacant days (flat
  electric gains only). The calibrated values are saved with the utilities model and shown on its
  `utilities_year1_breakdown` plot. This needs electric heating (types 1–3).
- Months averaging near the balance point still have colder days that need heat, so expected HDD per day treats daily
  average temperatures as normally spread around the month's average (`daily_temperature_std_f`): a month averaging
  exactly the balance point heats on about half its days.
- **Calibration:** the three categories are sized so that, under `calibration_occupied_days_by_month`, one year of
  bills (before growth) adds up to exactly 12 × the observed bill. Each month's cost = flat + cost per occupied day ×
  occupied days + cost per heating degree-day × that month's heating weight + `additional_flat_monthly`, grown by the
  latent. Months are real calendar months anchored to the closing month.
- **History vs forecast:** the bills and the calibration occupancy are HISTORY: they teach the model what a vacant day
  and an occupied day cost in each calendar month (saved as daily costs in closing-date dollars). The FORECAST is
  separate: each scenario multiplies those daily costs by its **own** predicted days (occupied = expected rented nights,
  capped at the nights you leave available, + that scenario's personal-use nights; vacant = the rest of the month),
  grown by the latent. So a different personal-use plan changes utilities without refitting anything.

| Field | Enter | Notes |
|---|---|---|
| `bills` | a list of `{label, include, kind, year, average_monthly_cost}` | Whatever you know: one entry per year of real bills, or an estimate if you have none (or both). `include: false` keeps an entry but leaves it out. `kind`: `history` (real bills for THIS unit) or `estimate` (a manager's or neighbor's figure, a guess). `average_monthly_cost` = that year's annual total ÷ 12, in that year's dollars. Each entry is restated to closing-date dollars with the `general` CPI (like rental ADRs), then the included ones are averaged: that one average is what the categories are calibrated to. The spread between entries is shown in the utilities model, not added as uncertainty. With `calibration_occupied_days_by_month: history`, history bills should come from the same years as the rental history sources (the run warns if not). |
| `calibration_occupied_days_by_month` | `history`, `plan`, or a 12-month map | The occupancy the bills were run up under. `history`: the **previous owner's** real occupancy, rented + owner nights per month, averaged over the included history sources that give `owner_nights_by_month` (not allowed with `rental_property` off). `plan`: the fallback when there's no record: assume they used it like you will (rented + your nights under the **first** personal-use plan). Or a map of occupied days, e.g. `{jan: 25, feb: 22, …, dec: 24}`. |
| `components.<utility>` | `{weight, occupancy_fraction}` for electric, gas, water, sewer, trash, internet | `weight`: share of the observed bill (all weights add up to 1; 0 for anything the HOA covers or the previous owner didn't pay). `occupancy_fraction` (0–1): share of that utility's **non-heating** cost that scales with occupied days; the rest is flat (0 = fully flat, e.g. trash; 1 = fully occupancy-driven). |
| `property.heating_type` ([4.1b](#41b-property-information)) | 0–4 | 0 = HOA/common heat (no heating on your bill); 1 = electric resistance (baseboard/wall/radiant), efficiency (COP) 1.0; 2 = cold-climate heat pump, seasonal COP 2.0; 3 = standard heat pump with resistance backup, COP 1.5; 4 = gas furnace/boiler (+ 5% of the electric bill for the blower fan) — **not supported yet** (the gains-offset calibration would need a gas-to-electric price ratio; a run stops with an error). |
| `heating_share` | fraction, 0 ≤ x < 1 | Share of the **heating fuel's** own bill that is space heating (electric for types 1–3, gas for 4), stated **as if heated by electric resistance** for types 1–3 (heat pumps scale it down by their COP automatically). 0.55 is an engineering estimate for a resistance-heated condo at ~9,000 ft; gas-heated units typically run higher (~0.7–0.8). A rough check from real bills: 1 − (a no-heating summer month's electric bill ÷ the year's average monthly electric bill). Ignored for type 0. |
| `occupied_setpoint_f` | °F | Thermostat on occupied days. |
| `vacant_setpoint_f` | °F, ≤ occupied | Thermostat on vacant days (freeze protection). |
| `daily_temperature_std_f` | °F > 0 | An estimate of the standard deviation of daily **average** temperatures within a month (day-to-day weather swings, not the day/night swing). Only shapes the shoulder months. NOAA monthly heating degree-day normals would remove this assumption (a possible refinement). |
| `additional_flat_monthly` | a list of `{label, amount_usd}` | New monthly flat costs the previous owner didn't pay or that weren't in the observed bill (e.g. `{label: guest_internet, amount_usd: 60}`). Added on top of the calibrated bill, so they intentionally raise the total. Grown like everything else. |
| `seasonal_data_source` | a file name (**required**) | CSV `month, avg_temp_f`, exactly 12 rows `jan`…`dec` in order (checked): each month's average of its average daily high and low at the property. Used directly as each month's average temperature for degree-days. A saved session stores it (attach a new one on the Sessions tab). |
| `growth.latent` | a latent | Normally `utilities`; applied to every category, add-ons included. |

### 4.7 Rental operations

Only with `scenario.rental_property` on (otherwise this whole section is unused, the GUI hides it, and every month
has no rented nights). Predicts the unit's short-term-rental revenue: monthly gross = nights rented × average nightly rate (ADR) × ADR growth;
**net rental income = gross × (1 − channel commission) × (1 − management fee)** for the scenario's manager.

- **You enter raw data, not a prior.** Occupancy and ADR are fitted per calendar month from your `sources` (how:
  [5.4](#54-the-stages-in-order)); the `rental_prior` plots show the fit against each source.
- **Your own use isn't entered here.** Occupancy is a rate of nights **available** to rent, so predictions apply it to
  the nights YOU leave available under the scenario's personal-use plan (section 8): rented nights = occupancy × (days
  in month − your nights). Deck-wide figures (the fit report, the manager comparison) use the first plan.
- **Lodging tax is excluded on purpose:** enter every number **before** lodging tax, as owner statements and manager
  projections report them. Lodging taxes (state + county + town sales/lodging taxes) are charged to the guest on top of
  the rate and remitted by the manager or booking platform, so they never reduce your income (if you self-manage you
  register and remit them yourself, but it's still the guest's money). The tax data lists them for reference
  (Keystone: 8.375% in total; see the Taxes section's preview).
- **Tax use class** (derived): from the year's rented days (the **median** predicted rented nights) and your personal
  days: rented ≤ 14 days → `personal_use` (rental income is tax-free); otherwise personal use > 14 days **or** > 10% of
  rented days → `mixed_use` (deductions capped at rental income, no loss allowed); otherwise `rental` (a pure rental:
  a loss is passive unless you materially participate, see section 9). Thresholds come from the federal tax data.
  Independent of the loan occupancy class.

**`managers`** — a list, one entry per way the rental could be run (each property manager you're considering, or
yourself); `scenario.rental_manager` picks which ones the run compares. The first entry is always the built-in
**`self`** (manage it yourself: `managed_by: self`, no management fee; only its booking-site fees are yours to set).
It can't be renamed or removed; inputs saved before 2026-12-07 get it when they're opened.

| Field | Enter | Notes |
|---|---|---|
| `name` | lowercase letters, digits, `_` | Part of each scenario's name; unique. |
| `managed_by` | `self` or `company` | Sets the loan type when the property isn't your main home (company → investment; self → `financing.self_managed_rental_loan`). |
| `channel_commission_fraction` | fraction, 0 ≤ x < 1 | Booking-channel commissions (Airbnb/VRBO/travel-agent fees) as a fraction of **gross**, if the manager passes them through; taken off first; 0 if the manager's fee already includes them. |
| `mgmt_fee_fraction` | fraction, 0 ≤ x < 1 | The manager's fee as a fraction of revenue **after** commissions; covers cleaning and platform costs too (no separate line items). 0.25 = the manager keeps 25%; a 50/50 owner split is 0.50. |

Only the fees and the loan class change with the manager. Occupancy and ADR come from **all** included sources,
whichever manager runs it (the model can't know one manager would book more nights than another). The
`manager_comparison` plot shows what each source implies under each manager's fees.

**`sources`** — a list of every piece of rental data you have (owner statements, manager projections, market
figures); no limit and no fixed types.

| Field | Enter | Notes |
|---|---|---|
| `label` | any name | Shown on the fit plots. |
| `include` | `true` / `false` | `false` keeps the entry but leaves it out of the fit (handy for "what if I ignore the manager's projection?"). At least one source must be included. |
| `kind` | `history` / `estimate` | `history` = what actually happened at THIS unit in one year (e.g. an owner statement). `estimate` = anything else (a manager's projection, a regional figure). Enter each year of history once: monthly if you have it, otherwise annual. |
| `year` | a whole year | ADR is restated from that year's dollars to closing-date dollars with the `general` CPI. |
| `resolution` | `annual` / `monthly` | `annual`: `occupancy`, `adr` (one value each for the year); spread over the months by the monthly sources' average seasonal pattern. `monthly`: `months: {jan: {occupancy, adr}, …, dec: {…}}` (all 12). |
| `occupancy` | fraction 0–1 | **Nights rented ÷ nights available** (nights in the period minus the owner's own nights). E.g. 86 nights rented, 33 owner nights in a 365-night year: 86 ÷ (365 − 33) = 0.259. If a source only gives nights rented, divide by the nights it assumed available (365 for a full year with no owner use). |
| `adr` | USD per night > 0, or null | Gross rental revenue ÷ nights rented, **before lodging tax and before fees**. A month with occupancy 0 has no ADR: write null. Got a range (e.g. "occupancy 30–45%")? Convert it to one value yourself (e.g. the midpoint): the fit measures disagreement **between** sources, not within one. |
| `owner_nights_by_month` | optional, history only; 12 months of whole nights | The owner's own nights that year. Not used for revenue (your use comes from section 8); used to work out how many nights the unit was occupied when that year's utility bills were measured. |
| `manager` | optional, a `managers` name | Whose statement or projection this is. Not used by the fit; it only marks the source on the manager comparison (e.g. "Vail's real year at Vail's fees vs company_b's projection at company_b's fees"). |

| Field | Enter | Notes |
|---|---|---|
| `occupancy_adr_correlation` | −1 to 1 | How a year's occupancy surprise moves with its ADR surprise (a big snow year raising both = positive). Default 0 = independent: there's too little history to estimate it reliably (the history sources' own estimate is reported with the fit for reference). |
| `adr_growth_latent` | a latent | Grows ADR over the horizon (normally `adr`); ADR's level and seasonal pattern come from the sources. |

### 4.8 Personal use

Plain estimates about **your own** use of the place (buy side only). Nothing here is fitted; both inputs are your
judgement, used exactly as entered.

**`plans`** — a list of named plans; `scenario.personal_use_plan` picks which ones the run compares. Add, edit or
remove plans freely.

| Field | Enter | Notes |
|---|---|---|
| `name` | lowercase letters, digits, `_` | Part of each scenario's name; unique. |
| `personal_use_days_by_month` | 12 months of whole nights, 0 to the days in the month (February = 28) | Nights per calendar month YOU stay in the unit, the same every year of the horizon. Friends/family stays that aren't rented count here too (no separate field; small effect). |

How a plan is used: **rental cap** (nights available to rent = days in month − your nights, so more personal use =
fewer rented nights); **tax use class** (the year's personal days vs rented days; more than 14 days or 10% of rented
days → mixed_use: this can change your taxes; each scenario's classification records its headroom, the personal days
you could add before crossing the line, negative = already over); **utilities** (occupied days = expected rented
nights + your nights). The **first** plan is also the default wherever one occupancy is needed for deck-wide figures:
the rental fit report, the manager comparison, utilities' `plan` calibration fallback.

| Field | Enter | Notes |
|---|---|---|
| `alternate_lodging_cost_by_month` | USD per calendar month ≥ 0, all 12 months | Only with `comparison: rent_and_invest`. What YOU will pay each month for lodging elsewhere (buy side only) to get the access you want while your own unit is rented out, in closing-date dollars. **Each month's amount is charged in full, every month, as entered:** the model does NOT prorate it by your personal-use plan or by bookings, so work out the real cost and enter that. Examples: a full-month lease elsewhere, even though you still stay in the unit a night or two → the full lease price; lodging for about half the month → about half the monthly price; nights booked a few at a time → nights × the nightly rate; nowhere else → 0. Short-term or flexible lodging usually costs more per night than section 10's lease. A personal cost: **not tax-deductible** and not part of the carrying-cost totals. Plotted per scenario (`monthly_projection`, lodging). The other side pays for its own place instead (section 10). |
| `alternate_lodging_growth_latent` | a latent | Grows the amounts monthly (default `adr`: the same short-term-rental market as your own nightly rate, so they rise and fall together). The amounts themselves are treated as known; the uncertainty comes from the latent. |

### 4.9 Taxes

How the property changes your household's income taxes, year by year and at the sale: each year your whole federal +
state return is computed **twice**, without and with the property, and the difference is the property's effect. That
captures bracket jumps (e.g. a sale year pushing you into a higher bracket), the 0/15/20% capital-gain rates, the 3.8%
net investment income tax, itemizing vs the standard deduction, and the SALT cap, all automatically.

**The law vs your facts:** tax **law** (brackets, rates, caps, depreciation periods, property-tax mechanics, local
taxes) isn't entered here; it lives in sourced data files (`src/condobuyuq2026/jurisdictions/data/`), one per level,
and the property's `state`, `county` and `municipality` ([4.1b](#41b-property-information)) pick which apply, with
your tax home state (`scenario.residency_state`). Each names a data folder: state → `<STATE>/state.yaml`, county →
`<STATE>/<county>/county.yaml`, municipality → `<STATE>/<county>/<municipality>/municipality.yaml`. This section holds
only facts about your household and how the property is rented.

**Tax residency is yours to decide, not the model's.** The tax home state you pick is used as given. If a
personal-use plan has you in the property at least as many nights a year as the property state's statutory
residency limit (`statutory_residency_days` in its data file; Colorado: 183), that state may treat you as a resident.
The program warns ([3](#3-validation-whats-checked)) and badges those results, but never switches your tax home or
drops the comparison: residency also turns on domicile, which the model can't know.

**Disclaimer:** directional, not a filing. Simplifications: federal brackets, deductions and thresholds held at 2026
values (in today's dollars, like `household_agi`), except rules already set by year in the data (the SALT cap
schedule, Colorado's 2027+ rates); scenario years treated as calendar tax years; no other investment income assumed for
the 3.8% tax; state additions/subtractions that don't involve this property ignored.

| Field | Enter | Notes |
|---|---|---|
| `filing_status` | `mfj` | Married filing jointly, the only status the federal tables cover. |
| `household_agi` | USD/year ≥ 0 | Adjusted gross income from everything **except** this property (wages, business, other investments), held flat in today's dollars. The property's rental income and sale gain are added on top to find which brackets they land in. |
| `other_itemized_deductions` | USD/year ≥ 0 | Itemized deductions you'd have **without** the property, other than state/local taxes (e.g. your main home's mortgage interest, charitable gifts). Decides each year whether itemizing beats the standard deduction, with and without the property. |
| `other_salt_paid` | USD/year ≥ 0 | State and local taxes you already pay **without** the property (your main home's property tax, state income tax on your other income; for a Florida resident, the Florida home's property tax). They share the SALT cap with the property's personal-share property tax. |
| `average_guest_stay_nights` | nights > 0 | Your expected average booking length once you own it. **≤ 7 nights:** not a "rental activity" for the passive-loss rules, so a pure-rental loss is passive unless you materially participate; longer stays are a rental activity (passive, with a $25,000 allowance that phases out between $100k and $150k of income). **≤ 30 nights:** "transient" use, so the building depreciates over 39 years (nonresidential), not 27.5. Keystone ski stays are typically a few nights, so any value ≤ 7 gives the same result. Thresholds come from the federal tax data. |
| `owner_materially_participates` | `true` / `false` | Whether you materially participate in running the rental (e.g. more than 500 hours a year, or at least 100 hours and more than anyone else, managers and cleaners included). With a full-service manager (`managed_by: company`) essentially always false. Only matters in the `rental` class with stays ≤ 7 nights: true lets a rental loss offset your other income now; false suspends it until the sale. |

### 4.10 Rent reference

Only with `comparison: rent_and_invest` (unused, and hidden in the GUI, with `invest_only`). What the other side
pays to rent a comparable place instead: the direct, ongoing alternative to owning (the buy side has its property
plus alternate lodging; the other side has this).

| Field | Enter | Notes |
|---|---|---|
| `lease_cost_by_month` | USD per calendar month ≥ 0, all 12 months | What you'd pay to rent a comparable place nearby, in closing-date dollars. Any arrangement works because you enter each month: a 12-month lease → its rent every month; month to month → each month's price (often higher in ski season); a winter seasonal lease only → its rent in those months, 0 the rest. **Enter it all-in:** rent plus anything the lease doesn't include that you'd pay because you rent (utilities, parking, fees, renter's insurance); no separate fields. A refundable security deposit isn't a cost: leave it out. **Charged in full every month as entered** (no proration, like alternate lodging). **Not tax-deductible** (federal or Colorado). Plotted per rent case (`monthly_projection`, lease). |
| `lease_growth_latent` | a latent | Default `adr` (the same rental market as your unit's nightly rate, so your rent and your ADR rise and fall together). **Rent goes up once a year**, like a lease renewal: year 1 (the 12 months from closing) is exactly your amounts; at each closing anniversary every month steps up by the latent's growth so far, then holds for 12 months. Your month-to-month pattern is kept; only its level rises. The amounts themselves carry no uncertainty of their own. |

### 4.11 Capital markets

The other side (whether it also rents a place or only invests) keeps your own cash instead of buying, and invests it: split at closing between a market account and
a cash account, held to the horizon with **no rebalancing**, then sold. Cash earns interest and the market holdings pay
dividends; both are taxed every year and reinvested after tax; the market account's gain is taxed at the sale. All taxes
use the same household engine and jurisdiction data as section 9, with your tax home state. The same allocation, cash
yield and dividends also apply to the ΔW **difference fund** (the monthly spending gap, invested by whichever household
spends less). The market's price growth comes from `forecast_models.market`.

| Field | Enter | Notes |
|---|---|---|
| `initial_investment` | (nothing) | A pointer only: the amount is `acquisition.personal_cash_at_closing` — your own cash, never the gift or loan (it wouldn't exist to invest if you didn't buy). |
| `allocation` | `{market, cash}`, fractions ≥ 0 adding up to 1 | How the investment is split at closing. Each account then grows on its own. |
| `cash_yield` | annual fraction ≥ 0 (0.04 = 4%) | Held constant. Interest is taxed every year as ordinary income; the rest stays in cash. |
| `dividends.paying_fraction` | fraction 0–1 | Share of the market account that pays dividends (1 = everything pays at `yield`). |
| `dividends.yield` | annual fraction ≥ 0 | Dividend yield of the holdings that pay. The S&P 500's has been roughly 1.2–1.5% in recent years; check a current figure for your own holdings. Each year's dividends = paying_fraction × yield × the market account's value, taxed as **qualified** dividends (long-term capital-gain rates + the 3.8% tax; ordinary rates in Colorado), reinvested after tax (added to the cost basis, so not taxed again at the sale). |

### 4.12 Exit

At the sale **both** sides realize a taxable event: the property is sold (recapture and capital gains taxed through
section 9) and the other side's portfolio is sold (its gain taxed in section 11). Taxing the portfolio's sale too, not
letting its gains sit unrealized, is what makes ΔW fair.

This section is the buy side's money at the sale, as a distribution (the mirror of the after-tax portfolio):
**net equity = sale price − selling costs − mortgage payoff − gift or loan (if on and repaid) − sale tax**. The sale
price is the purchase price grown by `home_price` to the sale month, with its full uncertainty band; the sale tax is worked out at
every price across the band (so the bands and mean are exact). The sale-tax rules (two parts by rental share, recapture,
short- vs long-term, ordinary losses) are in [5.4](#54-the-stages-in-order). The sale month is the closing
date plus the holding time (not entered).

| Field | Enter | Notes |
|---|---|---|
| `selling_costs.fixed_fees` | USD ≥ 0 | Seller-side title, escrow and similar costs that don't scale with price. |
| `selling_costs.percent_of_price` | fraction, 0 ≤ x < 1 | Commission plus other costs that scale with the sale price. **Transfer fees:** Colorado's constitution (TABOR, Art. X §20(8)(a)) prohibits new or higher real-estate transfer taxes, so the Town of Keystone and Summit County have none; the state documentary fee is 1 cent per $100 (about $40 on $400k). A **private** transfer fee can still be set by recorded covenants on a particular property (e.g. Silverthorne's 1%): check the unit's title commitment and covenants and add any such fee here. |

### 4.13 Run (on the Settings tab)

How the run reports its results and how precisely it computes them. Nothing here describes the property or your
finances: changing it never changes what is modeled. The model builds project as far as the longest
`scenario.horizon_months` (rounded up to whole years), so there's no separate horizon setting. Every run is saved (see
[Data, storage and reproducibility](#12-data-storage-and-reproducibility)).

| Field | Enter (default) | Notes |
|---|---|---|
| `report_quantiles` | ≥ 2 strictly increasing probabilities in (0, 1) (0.1, 0.5, 0.9) | The **first and last** set every reported band (the "10%–90%" bands on every plot and summary, ΔW's included). The median is always reported on its own, so values in between change nothing today. Kept as a list for now; it may become a two-value band. |
| `outer_band.lo`, `outer_band.hi` | probabilities (0.01, 0.99) | The wide reference band: dashed lines and whiskers on every plot (including the forecast-model scripts' plots) and ΔW's outer band. Must lie outside the report band (lo below its first value, hi above its last). |
| `solver.exit_price_integration_points` | whole number ≥ 5 (40) | Net equity at the sale averages the sale tax over every possible sale price with a Gauss-Hermite rule of this many points. The tax has kinks (loss vs gain, brackets), so it's averaged, not straight-lined. |
| `solver.delta_w_moment_grouping_months` | whole months ≥ 1 (12) | ΔW's mean and spread are always exact. Its **shape** (skewness, tail weight) comes from exact 3rd and 4th moments after each item's months are grouped into blocks this long (12 = yearly, 3 = quarterly, 1 = none). Cost grows with the 4th power of the piece count: quarterly takes ~250× longer than yearly over 10 years; monthly is impractical beyond a couple of years. |
| `solver.cornish_fisher.z_range` | standard deviations > check_z (6) | How far into the tails ΔW's distribution is traced (quantile = mean + sd × a polynomial in the normal quantile z, from the four moments). |
| `solver.cornish_fisher.grid_points` | whole number ≥ 101 (4801) | Points on that trace; finer = smoother probabilities and plots. |
| `solver.cornish_fisher.check_z` | 0 < x < z_range (3.5) | The expansion must increase over ± this range; if it doesn't, the run flags ΔW's tail quantiles as unreliable (and forces it increasing). |
| `warning_thresholds.special_assessment_tail` | probability in (0, 1) (0.01) | The run warns when the chance of more than `k_max` special assessments exceeds this. |
| `warning_thresholds.forecast_band_coverage` | tolerance in (0, 1) (0.10 = 10 points) | Each run checks each founding model against its own data: how often what actually happened fell inside the model's report band, for the training points and at each horizon in use (`forecast_fit_check`, `forecast_horizon_check` plots). It should match the band's width (80% for 10–90%); off by more than this, the run warns. |

The solver defaults are accurate to well under a dollar or a tenth of a percentage point for this model; raise them to
check that a result doesn't move, lower them only to save time.

---

## 5. Methodology

### 5.1 The comparison

**Two sides over the same holding time:**

- **Buy:** buy the property (your cash + a gift or 0% loan if switched on + a mortgage), rent it out if
  `rental_property` is on, pay carrying costs (and, under `rent_and_invest`, your alternate lodging), and **sell it
  at the end**.
- **The other side** (`scenario.comparison`): don't buy; invest your own cash (`acquisition.personal_cash_at_closing`)
  in a market/cash portfolio, and **sell the portfolio at the end**. Under `rent_and_invest` it also pays a lease
  (section 10); under `invest_only` it doesn't, and the buy side has no alternate lodging: the property against the
  investments alone. (Internally the other side is the "rent" case and its wealth `W_rent`, whichever it is.)

**Both sides always liquidate and pay tax at the end** (not a setting): taxing the portfolio's gains as well as the
property's is what makes the comparison apples-to-apples. Every comparison module is a switch on which flows enter
D below, so a new kind of comparison (another property, say) is a new module, not a restructure.

**Budget matching.** Both households have the same income and invest whatever they don't spend, so savings you'd
make either way cancel out of ΔW exactly. Only the **monthly spending gap** matters:

    D = mortgage payment + carrying costs + alternate lodging + the property's income-tax effect
        + initial furnishing (at closing) − net rental income − lease

(alternate lodging and the lease only under `rent_and_invest`; net rental income only with `rental_property` on)

Whichever household spends less in a month invests the difference in the same portfolio as the other side. That
signed **difference fund** belongs to whichever household is ahead: its interest, dividends and gains are taxed on
that household's return each year (with the property on the owner's return, with the portfolio on the other's),
draw-downs sell lots first-in-first-out, and it's sold and taxed at the end. So

    ΔW = net equity at the sale  −  the other side's portfolio after tax  −  the difference fund after tax (signed)

### 5.2 The random processes

**Forward uncertainty propagation, not Bayesian inference.** Every uncertain quantity is a formula in a few shared
random processes; their uncertainty is carried forward to ΔW. Nothing is updated from observations.

**Three founding processes**, fitted from real monthly data:

| Process | Data | Drives |
|---|---|---|
| `general` | US CPI-U, all items, NSA (BLS) | inflation-like costs; restating old dollars to closing-date dollars |
| `home_price` | S&P/Case-Shiller Denver-metro HPI, NSA (FRED `DNXRNSA`) | the sale price; the assessor's market value |
| `market` | S&P 500 price index (`^GSPC`, Yahoo Finance) | the invested portfolio and the difference fund |

Each is modeled on its **annual growth rate**, a_t = log(index_t / index_{t−12}), as a **mean-reverting
Ornstein-Uhlenbeck (OU) process**: the rate starts at its latest value and drifts toward its long-run average,
with a fitted persistence τ (months) and volatility. The fit regresses a_{t+12} on a_t (non-overlapping annual
steps, so overlapping windows don't bias it): long-run rate i∞ = α/(1−β), τ = −12/ln β, monthly persistence
φ = β^{1/12}, and the volatility from the residual variance. The rate is Gaussian at every step; cumulative log
growth is therefore Gaussian too, so every grown quantity is **lognormal**. Projections step monthly (each month
applies the monthly equivalent of the annual rate) and use the **exact integrated-OU variance**, so the spread of
cumulative growth widens correctly with the horizon. (The `forecast_monthly_rate` plot shows the annualized rate's
own path; `forecast_term_structure` shows the index level.)

The fits depend only on the data, never on your inputs. Every run copies them into its results and checks each
against its own history: the share of real outcomes inside the model's report band, for the training points and
at each horizon in use (`forecast_fit_check`, `forecast_horizon_check` plots; a warning when coverage is off by
more than `run.warning_thresholds.forecast_band_coverage`).

**Derived latents** are growth drivers that aren't founding processes, each a weighted blend:

    X_t = a·market_t + b·home_price_t + c·general_t + sqrt(1 − a² − b² − c²)·own_t

They depend on your inputs only through the weights. Each run builds X as a **moment-matched OU process**: its
starting and long-run rates are exactly the weighted sums of the founding processes', and its volatility and
persistence match the blend's variance curve. In ΔW's correlation structure, X moves with each founding process in
proportion to its weight, and the remaining share 1 − (a² + b² + c²) of its movements is its own, independent of
everything else. The founding processes are treated as **uncorrelated** with one another (see
[Limitations](#8-known-limitations-and-planned-refinements)).

**Priors and calibrated models** (carrying costs, rental occupancy/ADR, utilities) combine your inputs with these
latents, in dollars. They're rebuilt every run, so they depend on your inputs (and on the scenario where noted).

### 5.3 Scenarios

Your sweeps expand into **buy scenarios** (one per combination). Each needs a case of **the other side** (the
"rent case") for the same comparison, closing date, holding time and tax home state; buy scenarios that share those
and the same total cash outlay share one. Each scenario is named after its values, e.g.
`buy_h10y_c2026-10_p375000_FL_vail_properties_ski_and_summer` (holding time `10y`, `1y6m` or `6m`; `_loan_kept` when
the gift or loan isn't repaid; no manager when the property isn't rented out). Runs from before 2026-12-07 keep their
old names (`buy_h10y_p375000_FL_..._plan`).

- **Several closing dates.** The models that depend on the closing date (the assessor's value, the carrying-cost
  projections, the rental fit and the manager comparison: everything anchored to the closing month or restated to
  closing-date dollars) are built once per date and saved under the date (`c2026-10/...`); the forecast fits and
  everything else are built once per run. With one date nothing is prefixed, as before.
- **A holding time that isn't whole years** ends with a **short final year**: holding year n covers months
  12(n−1)+1 … min(12n, the sale month). Monthly flows (rent, HOA, utilities, the mortgage) simply stop at the sale;
  amounts stated per year (insurance, maintenance, property tax, depreciation) are prorated by the months held; that
  year's income tax is paid at the sale month. The sale itself happens at the exact month.

### 5.4 The stages, in order

A run first builds the models (founding fits copied in → forecast checks, derived latents, rental priors →
manager comparison, carrying-cost priors; the rental ones only with `rental_property` on). The closing-date
dependent ones (rental priors, manager comparison, carrying-cost priors) are built once per closing date
([5.3](#53-scenarios)). Then for each scenario it runs its case of the other side once (the lease, only under
`rent_and_invest`; the portfolio and its taxes) and the buy stages below (alternate lodging only under
`rent_and_invest`; rental operations give no rented nights with the rental off), and finally the summary across
scenarios.

**Acquisition.** Closing costs = fixed fees + (fraction + agent's fee) × price. Total cash outlay = your cash + the
gift or loan (0 when switched off). Loan = (price + closing costs − cash outlay) / (1 − points). Furnishing is a
separate cash cost at closing.

**Classification.** *Main home* (`main_home` on and the tax home is the property's state), *loan type* and *kind of
loan* ([4.5](#45-financing)). *Tax use class* (IRC §280A, thresholds from the federal
data): rented ≤ 14 days a year → `personal_use` (rental income is tax-free); else personal days > max(14, 10% of
rented days) → `mixed_use`; else `rental`. Rented days use the **median** predicted rented nights (a threshold
rule); the result records your **headroom**, the personal days you could add before crossing into `mixed_use`.

**Financing.** The rate for the loan type and kind of loan (+ non-warrantable premium), amortized monthly over the
loan term (interest only first, for those loans); PMI while the balance is above 78% of the price; the points'
deduction schedule; the balance left at the horizon is paid off at the sale. Flags: a down payment below the
lender's minimum. The mortgage flow in ΔW is the payment plus PMI.

**Carrying costs.** Each cost is a saved projection (monthly or yearly periods, each with its known value,
projected median and growth uncertainty) that scenarios look up:
- *Property tax.* The assessor's value is a **stair-step**: exactly `initial_price` until the next reassessment,
  then a new value each cycle (Colorado: every 2 years, effective January). Each value is the average of the
  Denver index over the first 18 months of the 2-year window ending at it (real data before closing, projected
  after; one shared draw per window), converted to Keystone dollars by a **least-squares line** through the known
  reassessments (the current cycle comes from `initial_price`; with no history file, the line is a plain
  proportional scaling). Tax = the state's mechanic (Colorado 2026: local 6.8% of value after subtracting the
  lesser of 10% or $70,000, school 7.05% of full value) × the parcel's mill levies.
- *HOA.* Dues + annual charge, combined and grown as one lognormal draw of `construction_cost`; no uncertainty at
  closing; shown as a monthly stair-step with the annual charge in January.
- *Insurance, maintenance.* Your guess, with a **constant** level uncertainty equal to the latent's stationary
  variance (σ²τ/2: uncertainty about today's level, not compounding), plus the latent's growth.
- *Utilities* (three categories). Your bills (each restated to closing-date dollars with CPI; included ones
  averaged; treated as known) are split into **flat** (service charges), **occupancy-driven** (per occupied day)
  and **heating** (heating degree-days). Heating: each day type has a setpoint (occupied / vacant); the **balance
  point** = setpoint − an internal-gains offset that is **calibrated** from your own bill (the non-heating electric
  is the gains; the cost per degree-day is the heat loss), so it isn't an input. Expected degree-days treat daily
  temperatures as normal around each month's average (spread `daily_temperature_std_f`). Calibration makes one
  year under the calibration occupancy reproduce 12 × the bill exactly; the model then saves **daily costs** per
  calendar month (a vacant day, an occupied day), and each scenario multiplies by **its own** expected occupied
  days (expected rented nights + its personal-use plan) and vacant days, grown by `utilities`. Heat pumps scale
  heating by their efficiency (COP 2.0 cold-climate, 1.5 standard; resistance 1.0). Gas heating isn't supported
  yet.
- *Special assessments.* N ~ Poisson(annual rate × horizon); each assessment's size is one of your scenarios
  (independently), grown along the latent's median path from today's dollars to the payment month (`uniform`:
  the average over the horizon; `worst_case_year1`: paid at closing). The exact distribution of the total over
  0…k_max assessments (P(N > k_max) folded into k_max, with a warning above the threshold). **Excluded from every
  carrying-cost total and tax deduction** and applied as an overlay on ΔW.
- The **total carrying cost** per month (special assessments excluded) is moment-matched to a lognormal. Monthly
  bills sum within a year; annual estimates are looked up once per year.

**Rental operations.**
- *The priors* (fitted from your sources, per calendar month): ADRs restated to closing-date dollars with CPI;
  annual sources spread over the months by the monthly sources' average seasonal pattern; occupancy's mean and
  standard deviation across all included observations (zeros included), ADR's across booked months only, each
  moment-matched to a lognormal (a month that's 0 in every source is a hard 0; a month with one observation
  borrows the pooled spread, with a warning). The spread is treated as **year-to-year** variation (a fresh shock
  each year, shared by that year's months), and the uncertainty in the fitted typical value (spread/√n) as
  **persistent**. The median is set so the mean equals your sources' average.
- *Per scenario:* nights available = days in month − your personal-use nights; rented nights = min(occupancy
  rate × available, available), with exact capped-lognormal moments; ADR grown by `adr`; gross revenue by moment
  matching; net = gross × (1 − commission) × (1 − management fee). One occupancy/ADR prior serves every manager:
  only fees and the loan class change.

**Personal use.** Alternate lodging, each month as entered, grown monthly by its latent (a personal cost: not
deductible, not a carrying cost).

**Taxes (buy side).** For each holding year, your household's whole federal + state return is computed **with and
without** the property; the difference is the property's effect. So bracket jumps, capital-gain stacking (0/15/20%),
the 3.8% net investment income tax, itemizing vs the standard deduction and the SALT cap (with its phase-down) all
come out of the tax tables. Details:
- Shared costs are split by r = rented / (rented + personal) days (vacant days don't count).
- `rental`: depreciation (the depreciable basis = (price + closing costs) × percent improved, over **39 years** if
  the average stay is ≤ 30 nights (transient), else 27.5) and r × (interest + property tax + operating costs) and
  fees are deducted. A loss is **passive** (suspended until the sale) unless the average stay is ≤ 7 nights and you
  materially participate; stays > 7 nights make it a rental activity with the $25,000 allowance (phased out over
  $100k–$150k of income). The personal share of mortgage interest isn't deductible; of property tax, it's an
  itemized (SALT) deduction. Mortgage interest includes the loan points' deduction; PMI is split like interest
  (personal share: an itemized deduction from 2026, phased out over $100k of income; see [4.5](#45-financing)).
- `mixed_use`: deductions capped at rental income in the §280A order (interest/taxes and fees, then operating
  costs, then depreciation); the excess carries forward and is **lost at the sale**.
- `personal_use`: rental income excluded; interest and property tax are itemized deductions.
- Colorado: residents pay on all income; nonresidents on the Colorado share (rental income and the sale).
  Colorado's 2027+ graduated rates are applied by year.
- Every tax is a **point estimate on expected (mean) values** (see [Limitations](#8-known-limitations-and-planned-refinements)).

**Exit (the sale).** Sale price = purchase price grown by `home_price` (lognormal; the assessor's stair-step is a
separate thing). Net equity = sale price − selling costs − mortgage payoff − gift or loan (if on and repaid) − sale tax.
Sale tax (IRS Pub. 527: the unit is two properties, split by r): the rental part's gain up to the depreciation
taken is **recapture** (ordinary rates capped at 25%), the rest long-term; held ≤ 12 months, the whole gain is
short-term; the §121 exclusion only for your main home (`main_home`) held long enough. A **loss**: the personal part isn't
deductible; the rental part is an ordinary loss (§1231), so a loss-making sale can *save* tax. Suspended passive
losses are released at the sale; §280A carryforwards are lost. Net equity rises with the price, so its bands are
**exact** (each band price with its own tax); its mean and spread use a Gauss-Hermite rule over the price
(`run.solver.exit_price_integration_points`).

**Rent reference.** Each month's lease as entered, stepping up once a year by its latent. Rent isn't deductible.

**Capital markets (the other side).** Your own cash, split market/cash at closing, held without rebalancing. Cash
grows at `cash_yield` (interest taxed yearly as ordinary income). The market account grows with `market`'s price
growth plus dividends (paying fraction × yield, taxed yearly as qualified dividends, after-tax amount reinvested
and added to the cost basis). At the horizon it's sold; the gain's tax is computed at the expected value and its
effective rate applied to the whole distribution. The market value is a sum of lots, matched to a lognormal
(Fenton-Wilkinson). Investment income isn't property-source income: a nonresident of the property state pays it
nothing; the tax home state taxes it.

**ΔW.** Every random piece of ΔW (revenue, lease, lodging, each carrying cost, the sale, the portfolio, the
difference fund's flows) is written as a signed lognormal term on shared standard-normal factors: each founding
process's monthly increments, each derived latent's own share, and item noise (revenue's year-to-year and level
shocks; each carrying cost's level). Then:
- the **mean and variance are exact**;
- the **skewness and kurtosis** come from exact 3rd and 4th moments after each item's months are grouped into
  blocks (`run.solver.delta_w_moment_grouping_months`, default a year);
- **quantiles and P(ΔW > 0)** come from the four moments by the **Cornish-Fisher expansion**, traced on a grid
  (`run.solver.cornish_fisher`), with a flag if the expansion isn't monotone over the checked range;
- the **variance breakdown** gives each factor group's first-order share, scaled to the exact variance;
- the **special-assessment overlay**: each possible special-assessment total, compounded to the horizon at the
  market's expected growth (with dividends; pre-tax), weighted by its probability:
  P(ΔW_total > 0) = Σ_k P(N = k) · P(ΔW > A_k).

---

## 6. Reading the results

### 6.1 The answer (Results tab)

One row per comparison. Values that are the same in every row are listed once above the table.

| Column | Meaning | Saved as |
|---|---|---|
| Chance buying wins | P(ΔW > 0), special assessments left out | `p_buy_beats_rent` |
| With special assessments | the same with them added (missing if they're off) | `p_buy_beats_rent_with_special_assessments` |
| Typical gain or loss | the middle outcome of ΔW: how much wealthier buying leaves you than the other side, after tax | `delta_w_median` |
| Likely range | ΔW's low and high ends (the percentages follow `report_quantiles`) | `delta_w_p10`, `delta_w_p90` |

**Show all columns** adds the rest of what the run saved:

| Saved as | Meaning |
|---|---|
| `scenario`, `reference_id` | the scenario's label in the code, and which case of the other side it's compared with |
| `comparison`, `closing_date`, `horizon_months`, ... | the scenario's own swept values (blank where a switch is off) |
| `loan` | the comparison's loan: type · kind · rate (e.g. "investment loan · fixed-rate · 7.25%") |
| `residency_doubtful` | the plan's own nights reach the property state's residency limit while your tax home is elsewhere (the **residency?** badge; [4.9](#49-taxes)) |
| `delta_w_mean`, `delta_w_sd` | ΔW's average and standard deviation |
| `w_buy_expected`, `w_rent_expected` | each side's expected wealth at the sale (`rent` = the other side) |
| `fund_holder_at_sale` | which household holds the difference fund at the end (`rent` = buying cost more overall) |
| `top_variance_source`, `top_variance_share` | the biggest driver of ΔW's uncertainty and its share |

### 6.2 Warnings

Shown per run on the Results tab: stale forecast data, forecast models whose band coverage is off, rental-fit
notes (e.g. a month with one observation), utilities notes, a special-assessment tail above the threshold, tax
flags, ΔW flags (e.g. Cornish-Fisher not monotone), loan flags (a down payment below the lender's minimum; a
DSCR loan whose rent doesn't cover the payment), and the tax-residency notes from the inputs check (with several
closing dates, each warning is listed once).

### 6.3 Plot types

Bands are the report band (e.g. 10–90%) and the dashed outer band (e.g. 1–99%), with the median.

| Question | Plot in the GUI | Plot type in the code |
|---|---|---|
| Should I buy? | How much better or worse buying turns out (ΔW) | `delta_w_distribution` |
| | Chance that buying wins, every comparison | `run_summary` |
| | Where your wealth ends up: buying and renting | `delta_w_components` |
| | What makes the answer uncertain | `delta_w_variance_breakdown` |
| | The monthly spending gap, and what it grows to (the difference fund) | `delta_w_difference_fund` |
| | If you rent: your investments | `portfolio` |
| Costs | All ongoing costs | `total_carrying_costs` |
| | Insurance, maintenance and utilities | `carrying_cost_projection` |
| | HOA dues; Property tax | `hoa_dues`; `property_tax` |
| | Special assessments: total cost; how many | `special_assessment_cost`; `special_assessment_count` |
| | Utilities in year 1 | `utilities_year1_breakdown` |
| Rental income | Rental income and what's taken out of it | `net_rental_income` |
| | Month by month: nights, rates, rent, lodging (and the lease, for renting) | `monthly_projection` |
| | The rental fit against your data | `rental_prior` |
| | What you keep under each manager | `manager_comparison` |
| Taxes and the sale | The property's effect on your taxes | `tax_effects_by_year` |
| | From sale price to what you keep | `sale_proceeds` |
| Model checks | Forecast against its own history; Past forecasts against what happened | `forecast_fit_check`; `forecast_horizon_check` |
| | Forecast level; Forecast growth rate (from a forecast's build script) | `forecast_term_structure`; `forecast_monthly_rate` |
| | What drives each cost | `derived_latent_model` |
| | Insurance, maintenance and utilities models | `prior_periods_projection` |
| | HOA dues and assessor's value models | `prior_periods_stairstep` |
| | Assessor's value: the fit to this property; before and after the fit | `market_value_calibration`; `market_value_correction` |

---

## 7. Assumptions and implementation choices

**The comparison**
- Both branches liquidate and are taxed at the horizon. Equal incomes; budget matching (only the spending gap
  matters); savings both households make anyway are assumed taxed alike.
- The other side invests only **your own cash**, never the gift or loan (it exists only to fund a purchase).
- Lodging tax is excluded (guest-paid pass-through): enter rental figures before it.
- Alternate lodging and the lease are charged in full as entered (no proration); the lease rises once a year.
- No closing-day property-tax proration credit; furnishing isn't depreciated.

**Uncertainty**
- Every uncertainty comes from the fitted processes, from fits to your rental data, or from the special-assessment
  model; known values (HOA dues, bills, leases, lodging) carry no uncertainty of their own at closing.
- Founding processes: OU on annual log growth; mutually uncorrelated. Derived latents: weighted blends,
  moment-matched; their own share independent.
- No floors or clamps on any cost: every projection is a genuine lognormal (costs can fall).
- Rental: one occupancy/ADR prior for every manager; a month's spread is year-to-year variation; the fitted
  level's uncertainty is persistent; occupancy and ADR surprises correlate by your input (default 0).
- Utilities' occupancy and rental revenue's occupancy aren't correlated in the model.

**Taxes**
- With-minus-without on your whole return; married filing jointly; federal brackets and thresholds at 2026 values
  (in today's dollars, like your AGI), except year-specific rules already in the data (the SALT cap schedule,
  Colorado 2027+ rates); scenario years are calendar tax years; no other investment income for the 3.8% tax.
- Every tax is computed on **expected (mean)** values; carrying costs are deducted at their means.
- Depreciation 39 years for transient (≤ 30-night average stay) use; passive status by the 7-night test plus
  material participation; §280A carryforwards and suspended rules as in [5.4](#54-the-stages-in-order).
- Property-tax classification is residential (no current Colorado law ties it to rental activity).
- A capital loss on the portfolio or fund is taxed $0 (the $3,000/year deduction isn't modeled).

**Numerics (named approximations)**
- Fenton-Wilkinson: sums of lognormals matched to a lognormal by moments.
- Independent-increments covariance over time (exact for a random walk; an approximation for OU growth).
- Cornish-Fisher quantiles from four moments (ΔW only); higher moments on month-grouped terms.
- Capped occupancy matched back to a lognormal by moments.
- Inside ΔW, the sale's net equity is linearized (the band secant); the exit stage's own bands are exact.
- The difference fund's holder and market/cash split come from the expected path.

---

## 8. Known limitations and planned refinements

- **Short-horizon risk is understated.** At a 1-year horizon all three founding models' 80% bands cover only
  ~61–66% of history (spread ~1.7× too narrow), and the market model is too narrow at every horizon and starts
  "hot" (its latest annual rate ~14%). Cause: the projection integrates the trailing-12-month rate as if it were
  instantaneous. A random-walk market model is the candidate fix. The forecast check plots show this.
- **Founding processes assumed uncorrelated.** History (1987–2026): home price–market +0.27, general–market +0.08,
  general–home price −0.01. Using them would narrow ΔW's spread (the sale price and the portfolio partly cancel) and tie the `adr` latent more
  to the stock market.
- **Placeholders.** Derived-latent weights and most example inputs are reasoned guesses; fitting weights to your
  own rental/utility history is planned.
- **Closed form vs simulation.** A Monte Carlo cross-check of ΔW (to measure the approximations above) is planned.
- **Special assessments:** their tax treatment (an improvement assessment usually adds to the cost basis; a
  repair-type one may be deductible on a rental) and the overlay's pre-tax compounding are open; the number of
  assessments is assumed independent of ΔW.
- **Utilities:** gas heating (type 4) needs a gas-to-electric price ratio; the normal daily-temperature spread
  could be replaced by NOAA heating degree-day normals.
- **Rental:** a hurdle model (the chance a month earns nothing) isn't built; a bias shared by every source can't
  be detected.
- **Prior updating** with your post-purchase observations (and "hold vs sell from today") is deferred.
- A run whose server process is killed stays marked "running" in the database.
- **Comparing with another property** is planned (shown greyed out under What to compare).
- **Tax residency** is only warned about: the model never moves your tax home, and doesn't model a part-year
  resident.
- **The listing facts** (type, bedrooms, bathrooms, size, year built) are kept for your records; nothing is worked
  out from them yet. The address only names runs and sessions.
- **A closing after the next reassessment** needs that year's assessor's value, which may not be published yet: the
  run won't start until you enter one (an estimate). Forecasting it instead is a possible refinement.
- **The loan:** an adjustable rate (ARM) and refinancing aren't modeled. The down-payment minimums and the DSCR test
  are typical lender values, warned about, never enforced; whether a lender approves the loan isn't modeled. PMI is
  a flat rate on the original loan until the balance alone reaches 78% of the price (a reappraisal that ends it
  sooner isn't modeled).
- **Mill levies are entered by hand** from the tax bill: they're set per tax area (fire, water, metro districts),
  so the tax data can't hold one set per town. The state's rules (assessment rates, the value reduction) come from
  the tax data, which is updated by hand in the program's files, not downloaded.
- **Under `invest_only`** the other side pays nothing for housing, and the buy side pays no alternate lodging: the
  comparison leaves out whatever housing you have either way. With several closing dates, each date's models are
  built in turn, so the run takes longer.

---

## 9. How-to recipes

- **Compare two prices / managers / personal-use plans:** add the values under What to compare; every
  combination gets its own row in the answer.
- **Try "what if I ignore the manager's projection":** untick **Use it** on that source
  (Renting it out).
- **Turn off special assessments:** set How many per year to 0 (Ongoing costs).
- **Model a self-managed rental:** add a manager you run yourself, with its fees (Renting it out), and tick it
  under What to compare (a non-resident self-managed unit gets a second-home loan).
- **Model a gift, or a 0% loan that's forgiven:** turn on **Gift or 0% loan** and add both "paid back" and "not paid
  back" (What to compare).
- **Compare with just investing (no rent):** pick **Investing only** under What to compare.
- **A property only for your own use:** turn **Rental property** off (What to compare), and set the utilities
  calibration to your plan or a map of days (Ongoing costs).
- **Compare closing dates, or a time that isn't whole years:** add more closing dates, or a time like 2 years 6
  months, under What to compare.
- **Use new temperature normals or assessor history:** **Attach file...** next to the field (Ongoing costs), then
  save.
- **Refresh the forecast data:** leave automatic updates on (Settings tab) and restart the program, or click
  **Update now** on an out-of-date model (Inputs, Forecast models).
- **Start from the example:** Start page → Open the example → edit → Save as...
- **Share a set of inputs as a new example:** open them, then Developer tab → Save as a new example; commit the new
  folder with git.
- **Check that a result is numerically stable:** raise the precision settings (Settings tab) and confirm
  it doesn't move.
- **Back up everything:** export each session; copy `workspace/` (especially `inputs/files/` and `models/`).
- **Run from a clean slate on another machine:** clone, `uv sync`, start the server, click **Download and fit** on
  each forecast model (Inputs, Forecast models), import your exported sessions (they carry their input files).

---

## 10. Disclaimer

This tool is a personal decision aid. Its tax calculations are directional, not a filing; its forecasts are
statistical models of past data, not predictions; and most of its example inputs are placeholders. Consult a tax
professional and your own lender, HOA and property manager before relying on any result.

---

## 11. Setup in detail

### 11.1 Install

```bash
uv sync          # installs Python 3.14.x (pinned in .python-version / pyproject.toml) and all packages
```

Always run the code through the project environment (`uv run ...`). Don't use `pip`.

### 11.2 The workspace

Everything the code produces or you save lives in **one folder, the workspace**: `workspace/` in the repository
by default, or wherever the environment variable `CONDOBUY_WORKSPACE` points. It is never tracked in git, so
**back it up yourself** (session exports are the easy way: see [Sessions](#22-sessions)).

```
workspace/
  condobuy.sqlite   the database: every run (inputs, models, results, plot data) and every saved session
  data/raw/         raw data downloaded for the three forecast models (<fit name>.csv)
  data/forecast_updates.json   when each forecast model was last updated, and how it went
  models/           the three fitted forecast models (<fit name>/fit.json)
  inputs/files/     your input files (temperature normals; optionally the assessor's history)
  cache/plots/      plots drawn on demand (trims itself automatically; safe to delete)
  settings.json     the program settings (Settings tab); missing = the defaults
```

### 11.3 The forecast data (download once, then keep it current)

The three *founding processes* (see [Methodology](#52-the-random-processes)) are fitted to public data:

| Model | Source | Fit name | Build script |
|---|---|---|---|
| `forecast_models.general` | BLS CPI-U (inflation) | `bls_cpi_all_nsa` | `run/manual/build_general_price_model.py` |
| `forecast_models.home_price` | FRED Denver Case-Shiller home price index | `fred_denver_homes` | `run/manual/build_co_home_price_model.py` |
| `forecast_models.market` | Yahoo Finance S&P 500 price | `yfinance_spx` | `run/manual/build_market_model.py` |

- **Automatically (normal use):** with **Keep the forecast data up to date automatically** on (Settings tab; on by
  default), the program updates every out-of-date model **when it starts**, in the background, and again when you
  switch the setting on; each run also checks before it starts, as a backstop. While it works, the models' boxes
  (Inputs, Forecast models) say "Updating automatically". A run started meanwhile waits for it.
- **By hand:** each box shows the months of data its fit was built from and its state. **Update now** (out of
  date) or **Download and fit** (a fresh install: no data yet) downloads the whole series again and refits it in
  the background. On a fresh install, the first download by hand also picks that fit in the open inputs.
- **"Out of date"** means the data doesn't reach the month it should by now: one month behind today for
  inflation and the S&P 500, three months for Case-Shiller (it's a three-month average published about two months
  later).
- **"Waiting for new data":** a source can publish later than that rule expects (BLS releases a month's inflation
  around the middle of the next month). When an update finds nothing newer, the box says so, with when it checked,
  and automatic updates don't try that model again for **12 hours**, so restarting the program or running doesn't
  keep downloading. The same pause follows a failed download (no internet, the service down); the box shows the
  error and keeps an **Update now** button to retry by hand. Either way the saved fit is kept, and runs warn that
  it's out of date.
- Updating **rewrites the fit in place** under the same name, so your inputs never need changing. Runs already
  made keep their own copy of the fit they used.
- The downloads are **live internet calls**. BLS allows 25 requests a day without a key (one update uses five);
  FRED's CSV endpoint and Yahoo Finance need no key. Nothing else in the program calls the internet.
- Each update writes `workspace/data/raw/<fit name>.csv` and `workspace/models/<fit name>/fit.json`, and stores
  two sanity-check plots as a "model build" run (viewable on the Results tab).
- **From a terminal (developers):** the same scripts run directly, e.g.
  `uv run python run/manual/build_market_model.py`. The Developer tab's **Rebuild now** buttons run them on demand,
  out of date or not.
- Before 2026-12-02 the fit names carried the month their data ended (e.g. `bls_cpi_all_nsa_1984_1_2026_8`). The
  server renames such files to the stable names when it starts, saved sessions are upgraded when opened, and old
  runs that name the old fits still find them.

### 11.4 Your input files

One input names a file (under Ongoing costs). Click **Attach file...** next to the field, or put the file in
`workspace/inputs/files/` and type its name; a saved session stores its files, and the shipped example carries its
own. (The assessor's past values used to be a second file; since 2026-12-07 they're a table on the Property
information page, saved with the other inputs.)

| Field | Required? | Format |
|---|---|---|
| `carrying_costs.utilities.seasonal_data_source` | **Yes** | CSV with columns `month,avg_temp_f`, exactly 12 rows `jan`…`dec` in order: each month's average daily temperature (°F) for the property's location (e.g. climate normals from Weather Spark). |

It's hand-collected: keep a copy.

### 11.5 Tax data (already included)

Tax law lives in sourced YAML files under `src/condobuyuq2026/jurisdictions/data/` (federal, Colorado, Summit
County, Town of Keystone; Florida as a residence state). Adding a place is a new data file, no code change: see
that folder's `README.md`.

---

## 12. Data, storage and reproducibility

- **One database** (`workspace/condobuy.sqlite`) holds every run: its inputs snapshot (enough to rerun it
  exactly), the models it used, every scenario's results stage by stage, the summary, the data for every plot, and
  the **manifest** (when it ran, the code's git commit and whether it had uncommitted changes, the inputs'
  fingerprint, the run settings, each forecast model's data dates and raw-file SHA-256, the saved session, every
  warning). Past runs are kept; plots are drawn from saved data on demand.
- **Storage looks after itself.**
  - **Runs** stay in the database until you delete them on the Results page. A full run of the example takes
    about 2 MB.
  - **Database space:** after each deletion of runs or sessions, the database is compacted automatically so the
    file actually shrinks. If a run is in progress at that moment, it's compacted at the next server start instead.
  - **Plot cache:** `cache/plots/` holds the plots you've viewed, so they don't have to be redrawn. It trims itself
    when the server starts and after each newly drawn plot. It's kept under 200 MB by removing the plots you
    viewed longest ago, and any plot not viewed for 30 days is removed too. A deleted run's plots go at once.
  - Nothing in the cache is ever needed: a removed plot is redrawn from the database the next time you view it.
- **Sessions** are stored in the same database with their input files: the last 5 versions of each
  (`sessions.MAX_REVISIONS`; the code calls a version a *revision*). Export them (one JSON file each) to back them up
  or move them.
- **The inputs format has a version** (`sessions.FORMAT_VERSION`, 4 since 2026-12-07). Older sessions, exported
  files, the shipped files and past runs' inputs are converted when they're read, never rewritten behind your back:
  version 4 moved the property's facts into `property`, replaced `horizon_years` with `horizon_months` and
  `closing_month` + `closing_year` with the sweep `closing_date`, renamed the family loan to `gift_or_loan`, added
  the switches `comparison`, `rental_property` and `gift_or_loan` (set to match the old behavior), added the
  built-in `self` manager, turned the assessor's value at closing plus the optional CSV of past values into the
  table `property.assessor_values` (the CSV's rows are read in when the session still has the file; its column
  `assessed_value` held the assessor's actual value), dropped `first_reassessment_year` (it follows from the table),
  and added `property.hoa_association_month` (`jan`, as before) and a required `property.address` (old sessions
  ask for it). Added to version 4 since (filled in when read): the agent's fee (0), `scenario.main_home` (on only
  when the property's state is one of the tax home states, which keeps the old loan rule), and the loan fields of
  [4.5](#45-financing) (`fixed`, no points, no PMI, self-managed rentals as second homes: the old behavior). An old run's results and plots still show under their old names; re-running one of its
  stages works too.
- **Git** tracks code, functionality and settings only (including the tax data, the default inputs and the
  examples); everything
  produced or saved stays in the ignored workspace.
- **A single stage can be re-run** from any saved run (Developer tab), with no internet calls and nothing
  upstream recomputed. One caveat: a few stages read the forecast models' raw data from the workspace, not from
  the run (the forecast checks, the rental priors' inflation series, the assessor's market-value trend). After a
  forecast update, re-running one of those stages from an older run uses the newer data. The run's manifest
  records the raw data's fingerprint it was made with.
- **Program settings** (`workspace/settings.json`) are the Settings tab's program settings; delete the file to go
  back to the defaults.

---

## 13. For developers

- `src/condobuyuq2026/` is the package. The run is a pipeline of registered stages with declared dependencies
  (`pipeline/stages.py`); each stage's result is saved, so any stage can be re-run from saved upstream data.
  Inputs are validated by `input_deck.py` (the single source of truth; the GUI shows its errors). Models
  (definitions) live in `models/`; fitted instances live in each run. The API server is `server.py` (FastAPI;
  endpoint list in its docstring; interactive docs at `/docs`).
- The GUI is `gui/index.html` + `gui/css/app.css` + ES modules in `gui/js/`: `layout.js` lists the pages and the
  groups of sections (move a section or reorder tabs there), `sections/sNN_<id>.js` holds one deck section each
  (fields, editors, preview). A section's number is internal and stays fixed; the GUI shows titles in `layout.js`'s
  order. `core/invalid.js` tracks the values the page rejected; `pages/check.js` turns every problem into plain words.
  A plot's title and question come from `plotting/registry.py` (`PLOT_TYPES`, `QUESTIONS`).
  Each pipeline stage names its input section (`section=` in `pipeline/stages.py`), which places it on the
  Developer tab.
- The Help page: `manual.py` renders `README.md` with markdown-it-py on every `GET /api/manual` (headings get GitHub's
  ids, so the README's own links work); `gui/js/pages/help.js` splits it at the `##` headings. The Contents list
  decides what's Advanced (the entries after its **Advanced** line). The Start page's intro is the block between the
  `<!-- intro -->` and `<!-- /intro -->` lines at the top: edit it there. An input section's Help link opens
  `#/help/4.<section number>`, so keep the input reference as section 4 with subsections numbered like the GUI's.
- Program settings: `settings.py` (stored in the workspace, `GET/PUT /api/settings`). Forecast-data freshness and
  updates: `freshness.py` (the standard fit names, the expected reporting lags, the build-script runner).
- Checks: `uv run ruff check src run`, `uv run mypy src`, `node --check` on the GUI modules, and a full run of the
  shipped example (the GUI's Run button, or headless:
  `uv run python -c "from condobuyuq2026.pipeline.run import run_example; run_example('summit_county_condo')"`,
  which prints the developer log and stores the run in the database). There's no test
  suite yet; the stage design is meant to support one.
- Never commit anything from `workspace/`.
