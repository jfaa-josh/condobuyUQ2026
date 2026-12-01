# condobuyUQ2026 — User Manual

condobuyUQ2026 answers one question with its uncertainty attached:

> **Should I buy this condo in Keystone, CO, and run it as a short-term rental, or keep my money invested and
> rent a comparable place instead?**

For each scenario you define (horizon, price, residency, rental manager, how much you use the place, ...) it
computes the distribution of

    ΔW = W_buy − W_rent

your wealth at the horizon if you buy, minus your wealth if you rent and invest. It reports **P(buy beats rent)**
= P(ΔW > 0), ΔW's median and uncertainty bands, the expected wealth of each branch, and **what drives the
uncertainty**. Everything is computed in closed form (no Monte Carlo sampling): a handful of fitted random
processes drive every uncertain input, and the math carries that uncertainty through to ΔW.

> **Status.** The model is complete end to end, but most input values in `input_deck.yaml` are **illustrative
> examples** (marked `# example` / `# placeholder`). Replace them with your own before trusting any result. This
> is a decision aid, not financial or tax advice (see [Disclaimer](#13-disclaimer)).

---

## Contents

1. [Quick start](#1-quick-start)
2. [Setup in detail](#2-setup-in-detail)
3. [Using the GUI](#3-using-the-gui)
4. [Using the command line](#4-using-the-command-line)
5. [Your inputs, section by section](#5-your-inputs-section-by-section)
6. [Methodology](#6-methodology)
7. [Reading the results](#7-reading-the-results)
8. [Assumptions and implementation choices](#8-assumptions-and-implementation-choices)
9. [Known limitations and planned refinements](#9-known-limitations-and-planned-refinements)
10. [Data, storage and reproducibility](#10-data-storage-and-reproducibility)
11. [How-to recipes](#11-how-to-recipes)
12. [For developers](#12-for-developers)
13. [Disclaimer](#13-disclaimer)

---

## 1. Quick start

Requirements: [uv](https://docs.astral.sh/uv/) (it installs the pinned Python, 3.14.x, and every dependency) and
a modern web browser.

```bash
uv sync                                  # create the virtual environment
uv run python run/serve.py               # start the local server, then open http://127.0.0.1:8000/
```

In the browser:

1. The **Inputs** tab opens with the values from `input_deck.yaml`. Edit them; every change is checked
   immediately (problems appear next to the field, and the tab shows a red count).
2. On the **Sessions** tab, type a name and click **Save as new session**.
3. On the **Run** tab, check the scenario count and click **Run this session**. The log shows progress; a run
   of a couple of dozen scenarios takes well under a minute.
4. Click **Show its results** (or open the **Results** tab): the summary table, warnings, and every plot.

A run needs some files in the *workspace* (fitted forecast models, their raw data, and your input files). A
fresh clone has none of them: see [Setup in detail](#2-setup-in-detail). If anything is missing, the run
refuses to start and lists exactly what to fix.

---

## 2. Setup in detail

### 2.1 Install

```bash
uv sync          # installs Python 3.14.x (pinned in .python-version / pyproject.toml) and all packages
```

Always run the code through the project environment (`uv run ...`). Don't use `pip`.

### 2.2 The workspace

Everything the code produces or you save lives in **one folder, the workspace**: `workspace/` in the repository
by default, or wherever the environment variable `CONDOBUY_WORKSPACE` points. It is never tracked in git, so
**back it up yourself** (session exports are the easy way: see [Sessions](#32-sessions)).

```
workspace/
  condobuy.sqlite   the database: every run (inputs, models, results, plot data) and every saved session
  data/raw/         raw data downloaded for the three forecast models
  models/           the three fitted forecast models (<model_name>/fit.json)
  inputs/files/     your input files (temperature normals; optionally the assessor's history)
  cache/plots/      plots drawn on demand (safe to delete)
```

### 2.3 Fit the three forecast models (one time, then monthly if you want fresh data)

Three scripts download public data and fit the three *founding processes* (see
[Methodology](#62-the-random-processes)):

```bash
uv run python run/manual/build_general_price_model.py   # BLS CPI-U (inflation)        -> forecast_models.general
uv run python run/manual/build_co_home_price_model.py   # FRED Denver Case-Shiller HPI -> forecast_models.home_price
uv run python run/manual/build_market_model.py          # Yahoo Finance S&P 500 price  -> forecast_models.market
```

- They make **live internet calls**. BLS allows 25 requests a day without a key (a pull this size needs no key);
  FRED's CSV endpoint and Yahoo Finance need no key.
- Each writes `workspace/data/raw/<MODEL_NAME>.csv` and `workspace/models/<MODEL_NAME>/fit.json`, and stores two
  sanity-check plots as a "model build" run (viewable on the Results tab).
- `MODEL_NAME` is set at the top of each script and encodes the source and date range. The input
  `forecast_models.<name>` must name the same model.
- **Staleness:** every run checks whether each model's data reaches the month it should by now (one month
  behind today; three months for Case-Shiller, which publishes late) and warns if not. `run/main.py --refresh`
  re-runs a stale script for you (live calls). Nothing else ever calls the internet.

### 2.4 Your input files

Two inputs name files, which go in `workspace/inputs/files/` (or are attached to a session on the GUI's
Sessions tab; a saved session stores its files with each revision):

| Field | Required? | Format |
|---|---|---|
| `carrying_costs.utilities.seasonal_data_source` | **Yes** | CSV with columns `month,avg_temp_f`, exactly 12 rows `jan`…`dec` in order: each month's average daily temperature (°F) for the property's location (e.g. climate normals from Weather Spark). |
| `carrying_costs.property_tax.market_value.validation_data_source` | Optional (leave blank to skip) | CSV with columns `effective_year,window_start,window_end,assessed_value` (`window_*` as `YYYY-MM`): the county assessor's past reassessments of this property, one row per **past** cycle. |

These are hand-collected: keep copies.

### 2.5 Tax data (already included)

Tax law lives in sourced YAML files under `src/condobuyuq2026/jurisdictions/data/` (federal, Colorado, Summit
County, Town of Keystone; Florida as a residence state). Adding a place is a new data file, no code change: see
that folder's `README.md`.

---

## 3. Using the GUI

Start the server with `uv run python run/serve.py` (`--port 8001` for another port) and open
http://127.0.0.1:8000/. The server only listens on your own computer. The page needs the server running.

### 3.1 The app bar (every page)

- **Session · revision**: what you're editing (or "Unsaved inputs (not a session yet)").
- **unsaved changes**: you've edited since the last save. Leaving the page asks first.
- **Check status**: ✓ when every input passes the run's own validation, or a red count of failures (click it to
  go to the Inputs tab).
- **Save revision / Save…**: saves the open session as a new revision, or takes you to Sessions to name it.

### 3.2 Sessions

A **session** is a saved set of inputs plus the input files they name. **Every save is a new revision**; nothing
is ever overwritten.

- **Save revision** / **Save as new session**, with a name and an optional note per revision.
- **Open a saved session**: pick a session and any revision, then **Open**. The address bar records it
  (`?session=…&revision=…`), so a reload or bookmark reopens it.
- **Delete revision** / **Delete session** (permanent; runs made from it keep their own copy of the inputs).
- **Attach input file…**: upload a file; it's stored with the next save if a file-name field names it.
- **Export…**: downloads the open revision (inputs + files) as one JSON file: your backup. **Import…** opens such a
  file as a new session.
- **New session from input_deck.yaml**: imports the deck file (and the input files it names from the workspace).

Saving never requires valid inputs (drafts are fine); running does.

### 3.3 Inputs

Sections 1–12 (section 13 is on the Run tab), one panel each, with a section navigation bar. Each field shows
its label, its kind (`constant`, `sweep`, ...), its deck path, and a hint. Most sections end with a **derived
preview**: an approximate, instant calculation to sanity-check your entries (the real math runs on the server).

Validation runs on every edit: each problem appears under its field and is counted on the section bar and the
tab; the list at the top of the page links to each one.

### 3.4 Run

- The **Run** panel shows how many buy scenarios and rent cases the current inputs produce (run time grows with
  the number of buy scenarios).
- **Run this session** saves the inputs first if they've changed (a new revision, note "saved for a run"), then
  runs that saved revision in the background. It refuses while any input fails validation, and the server also
  checks the workspace files (fitted models, raw data, input files) before starting: every problem is listed
  at its field.
- The log below shows the run's progress. Runs execute one at a time; a page reload keeps watching a running job.
- Below the panel: section 13 (reporting bands, solver settings, warning thresholds).

### 3.5 Results

The visualization page. Pick a **run** (newest first, or "All runs"), then a **plot type** (grouped: models,
rent cases, buy scenarios, the whole run; the count shows how many this run saved), then its **saved data**
(which scenario or model). The plot is drawn on demand from the saved data. Above the plots: the run's status,
scenario count, run time, session, its **warnings**, and the **summary across scenarios** (see
[Reading the results](#7-reading-the-results)).

### 3.6 Developer

- **Re-run one stage** from a saved run (a build stage, or a case stage for one scenario) into a new "stage
  re-run": the same inputs, models and upstream results, so a stage can be checked in isolation.
- **Background jobs** of this server process, **the inputs as JSON**, and a link to the interactive API docs
  (`/docs`).

---

## 4. Using the command line

```bash
uv run python run/main.py                        # run input_deck.yaml
uv run python run/main.py --session my-session   # run a saved session (latest revision)
uv run python run/main.py --session my-session@3 # ... or a specific revision
uv run python run/main.py --refresh              # also re-run stale forecast-model scripts (LIVE internet calls)
uv run python run/serve.py [--port N]            # the GUI and API server
```

`run/main.py` checks everything first (inputs and workspace files). If something is wrong it prints the full
list and stops without writing anything. Its console output is a developer log; results are in the database
(open them on the GUI's Results tab).

---

## 5. Your inputs, section by section

`input_deck.yaml` holds the same inputs as the GUI, with a detailed comment on every field; the GUI shows a
condensed hint for each. This section summarizes what each section is for. Money is in USD; "closing-date
dollars" means dollars as of the closing month.

**Input conventions.** A scalar input is either a **constant** (one value) or a **sweep** (a list: each value
becomes its own scenarios). Every growing cost or price names a **latent**: one of the three founding processes
(`general`, `home_price`, `market`) or a derived latent (`construction_cost`, `insurance`, `maintenance`, `adr`,
`utilities`). No growth rate or spread is entered anywhere: they come from the fitted processes.

### Section 1 — Scenario (every sweep)
- **Sweeps:** `alternatives` (buy), `horizon_years`, `residency_state` (your tax home; any state with tax data:
  CO, FL), `purchase_price`, `family_loan_repaid_at_sale` (true/false), `rental_manager` (names from section 7),
  `personal_use_plan` (names from section 8). The run is their full cross product. A sweep may not repeat a value.
- **Constants:** `reference` (rent), `property_state` (must have property-tax data: CO), `closing_month`,
  `closing_year`. The closing month is **timestep 0** of every projection, and the calendar month matters
  (seasonality, tax years, January reassessments and HOA charges, lease anniversaries, dollar restatement).

### Section 2 — Forecast models
Names the fitted model for each founding process (`model_name`). See [2.3](#23-fit-the-three-forecast-models-one-time-then-monthly-if-you-want-fresh-data).

### Section 3 — Derived latents
Weights `{market, home_price, general}` for each derived latent, with a² + b² + c² ≤ 1. The weights are
reasoned placeholders. Roles: `construction_cost` → HOA dues and special-assessment sizes; `insurance`,
`maintenance` → those costs; `adr` → nightly rate, lease and alternate lodging (by default); `utilities` → utility
bills.

### Section 4 — Acquisition
`purchase_closing_costs` (fixed fees + a fraction of price), `percent_improved` (the building's share of value:
only it depreciates), `personal_cash_at_closing` (your own money: also what the rent branch invests),
`family_loan` (0% interest; whether it's repaid at the sale is a sweep), `initial_furnishing` (a one-time cash
cost at closing, not depreciated). The loan is derived: price + closing costs − (your cash + family loan). It can't
be negative.

### Section 5 — Financing
Mortgage rates by **loan occupancy class** (primary residence / second home / investment), a non-warrantable
premium, and the loan term. The class is derived: primary residence only if your residency state is the property
state; otherwise second home when the scenario's manager is `self`-managed, investment when a `company` manages
it.

### Section 6 — Carrying costs
- **Property tax:** the assessor's market value (`initial_price` = the assessed value at closing, the
  reassessment cycle, the trend latent, optional past reassessments file) and the parcel's mill levies (local,
  school; as fractions, e.g. 38.219 mills = 0.038219). The tax mechanic comes from the state's tax data.
- **HOA** (`known_plus_growth`): today's dues and annual association charge (known values).
- **Insurance, maintenance** (`guess_plus_growth`): your best guesses.
- **Special assessments** (`frequency_severity`): an annual rate, size scenarios with probabilities, size growth,
  payment timing, and a cutoff `k_max`. Set `annual_rate: 0` to turn off.
- **Utilities** (`three_category`): your bills (history and/or estimates), the occupancy they were run up under,
  each utility's weight and occupancy-driven fraction, heating type and share, thermostat setpoints, daily
  temperature spread, extra flat costs you'll add, and the temperature file.

### Section 7 — Rental operations
- **`managers`**: each way the rental could be run: `managed_by` (self/company, sets the loan class), channel
  commission and management fee fractions. You keep gross × (1 − commission) × (1 − fee).
- **`sources`**: every piece of rental data you have (owner statements, manager projections, market figures),
  annual or monthly occupancy + ADR, with year, kind (history/estimate), an include switch, optional owner nights
  and an optional manager tag. The model **fits** occupancy and ADR priors from them; you don't enter
  distributions.
- `occupancy_adr_correlation` (default 0) and `adr_growth_latent` (default `adr`).
- Enter figures **before lodging tax** (it's the guest's money, passed through).

### Section 8 — Personal use
- **`plans`**: named plans of your own nights per calendar month (swept by `scenario.personal_use_plan`). A plan
  sets the nights left to rent, the tax use class, and utilities. The **first** plan is the default for
  deck-wide figures (rental fit report, manager comparison, utilities' `deck` calibration fallback).
- **`alternate_lodging_cost_by_month`**: what you'd pay for lodging elsewhere while your unit is rented, charged
  **in full every month as entered** (no proration), grown by `alternate_lodging_growth_latent`.

### Section 9 — Taxes
The jurisdiction layers (state, county, municipality; federal always applies), filing status (married filing
jointly only), your household AGI, other itemized deductions and other state/local taxes **without** the condo,
the expected average guest stay, and whether you materially participate in the rental.

### Section 10 — Rent reference
`lease_cost_by_month`: what the **rent** branch pays for a comparable place, per calendar month, all-in (rent plus
anything you'd pay because you rent), charged in full, stepping up **once a year** at each closing anniversary by
`lease_growth_latent`.

### Section 11 — Capital markets
How the rent branch invests your own cash: the market/cash `allocation` (sums to 1), `cash_yield`, and dividends
(`paying_fraction` × `yield`). The same settings apply to the ΔW difference fund.

### Section 12 — Exit
Selling costs: fixed fees + a fraction of the sale price (commission etc.). Colorado has no real-estate transfer
tax; add any private covenant transfer fee to the fraction.

### Section 13 — Run (on the Run tab)
`report_quantiles` (the first and last set every reported band, e.g. 10–90%; the median is always reported),
`outer_band` (the wide reference band, e.g. 1–99%), solver settings (sale-price integration points, ΔW moment
grouping, Cornish-Fisher range/grid/check), and warning thresholds (special-assessment tail, forecast-model band
coverage). These change how results are summarized and how finely the math is evaluated, never what is modeled.

---

## 6. Methodology

### 6.1 The comparison

**Two branches over the same horizon:**

- **Buy:** buy the condo (your cash + a family loan + a mortgage), run it as a short-term rental, pay carrying
  costs and your alternate lodging, and **sell it at the horizon**.
- **Rent:** don't buy; invest your own cash (`acquisition.personal_cash_at_closing`) in a market/cash portfolio,
  pay a lease, and **sell the portfolio at the horizon**.

**Both branches always liquidate and pay tax at the horizon** (not a setting): taxing the portfolio's gains as
well as the condo's is what makes the comparison apples-to-apples.

**Budget matching.** Both households have the same income and invest whatever they don't spend, so savings you'd
make either way cancel out of ΔW exactly. Only the **monthly spending gap** matters:

    D = mortgage payment + carrying costs + alternate lodging + the condo's income-tax effect
        + initial furnishing (at closing) − net rental income − lease

Whichever household spends less in a month invests the difference in the same portfolio as the rent branch. That
signed **difference fund** belongs to whichever household is ahead: its interest, dividends and gains are taxed on
that household's return each year (with the condo on the owner's return, with the portfolio on the renter's),
draw-downs sell lots first-in-first-out, and it's sold and taxed at the horizon. So

    ΔW = net equity at the sale  −  the rent portfolio after tax  −  the difference fund after tax (signed)

### 6.2 The random processes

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
[Limitations](#9-known-limitations-and-planned-refinements)).

**Priors and calibrated models** (carrying costs, rental occupancy/ADR, utilities) combine your inputs with these
latents, in dollars. They're rebuilt every run, so they depend on your inputs (and on the scenario where noted).

### 6.3 Scenarios

Your sweeps expand into **buy scenarios** (one per combination). Each needs a **rent case** for the same horizon
and residency state; buy scenarios that share those and the same total cash outlay share one rent case. Each
scenario is named after its values, e.g. `buy_h10y_p375000_FL_vail_properties_ski_and_summer` (`_loan_kept` is
added when the family loan isn't repaid).

### 6.4 The stages, in order

A run first builds the models (founding fits copied in → forecast checks, derived latents, rental priors →
manager comparison, carrying-cost priors). Then for each scenario it runs its rent case once (lease, portfolio,
portfolio taxes) and the buy stages below, and finally the summary across scenarios.

**Acquisition.** Closing costs = fixed fees + fraction × price. Total cash outlay = your cash + family loan. Loan =
price + closing costs − cash outlay. Furnishing is a separate cash cost at closing.

**Classification.** *Loan occupancy class* (see section 5). *Tax use class* (IRC §280A, thresholds from the federal
data): rented ≤ 14 days a year → `personal_use` (rental income is tax-free); else personal days > max(14, 10% of
rented days) → `mixed_use`; else `rental`. Rented days use the **median** predicted rented nights (a threshold
rule); the result records your **headroom**, the personal days you could add before crossing into `mixed_use`.

**Financing.** The class's rate (+ non-warrantable premium), amortized monthly over the loan term; the balance left
at the horizon is paid off at the sale.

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

**Taxes (buy branch).** For each year, your household's whole federal + state return is computed **with and
without** the condo; the difference is the condo's effect. So bracket jumps, capital-gain stacking (0/15/20%),
the 3.8% net investment income tax, itemizing vs the standard deduction and the SALT cap (with its phase-down) all
come out of the tax tables. Details:
- Shared costs are split by r = rented / (rented + personal) days (vacant days don't count).
- `rental`: depreciation (the depreciable basis = (price + closing costs) × percent improved, over **39 years** if
  the average stay is ≤ 30 nights (transient), else 27.5) and r × (interest + property tax + operating costs) and
  fees are deducted. A loss is **passive** (suspended until the sale) unless the average stay is ≤ 7 nights and you
  materially participate; stays > 7 nights make it a rental activity with the $25,000 allowance (phased out over
  $100k–$150k of income). The personal share of mortgage interest isn't deductible; of property tax, it's an
  itemized (SALT) deduction.
- `mixed_use`: deductions capped at rental income in the §280A order (interest/taxes and fees, then operating
  costs, then depreciation); the excess carries forward and is **lost at the sale**.
- `personal_use`: rental income excluded; interest and property tax are itemized deductions.
- Colorado: residents pay on all income; nonresidents on the Colorado share (rental income and the sale).
  Colorado's 2027+ graduated rates are applied by year.
- Every tax is a **point estimate on expected (mean) values** (see [Limitations](#9-known-limitations-and-planned-refinements)).

**Exit (the sale).** Sale price = purchase price grown by `home_price` (lognormal; the assessor's stair-step is a
separate thing). Net equity = sale price − selling costs − mortgage payoff − family loan (if repaid) − sale tax.
Sale tax (IRS Pub. 527: the unit is two properties, split by r): the rental part's gain up to the depreciation
taken is **recapture** (ordinary rates capped at 25%), the rest long-term; held ≤ 12 months, the whole gain is
short-term; the §121 exclusion only for a primary residence held long enough. A **loss**: the personal part isn't
deductible; the rental part is an ordinary loss (§1231), so a loss-making sale can *save* tax. Suspended passive
losses are released at the sale; §280A carryforwards are lost. Net equity rises with the price, so its bands are
**exact** (each band price with its own tax); its mean and spread use a Gauss-Hermite rule over the price
(`run.solver.exit_price_integration_points`).

**Rent reference.** Each month's lease as entered, stepping up once a year by its latent. Rent isn't deductible.

**Capital markets (rent branch).** Your own cash, split market/cash at closing, held without rebalancing. Cash
grows at `cash_yield` (interest taxed yearly as ordinary income). The market account grows with `market`'s price
growth plus dividends (paying fraction × yield, taxed yearly as qualified dividends, after-tax amount reinvested
and added to the cost basis). At the horizon it's sold; the gain's tax is computed at the expected value and its
effective rate applied to the whole distribution. The market value is a sum of lots, matched to a lognormal
(Fenton-Wilkinson). Investment income isn't property-source income: a nonresident of the property state pays it
nothing; the residence state taxes it.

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

## 7. Reading the results

### 7.1 The summary across scenarios (Results tab)

One row per buy scenario:

| Column | Meaning |
|---|---|
| `scenario` + the swept values | which scenario |
| `reference_id` | which rent case it's compared with |
| `p_buy_beats_rent` | P(ΔW > 0), special assessments excluded |
| `p_buy_beats_rent_with_special_assessments` | the same with the overlay (blank if special assessments are off) |
| `delta_w_mean`, `delta_w_median`, `delta_w_p10`, `delta_w_p90`, `delta_w_sd` | ΔW's distribution (the band columns follow `report_quantiles`) |
| `w_buy_expected`, `w_rent_expected` | each branch's expected wealth at the sale |
| `fund_holder_at_sale` | which household holds the difference fund at the end (`rent` = buying cost more overall) |
| `top_variance_source`, `top_variance_share` | the biggest driver of ΔW's uncertainty and its share |

### 7.2 Warnings

Shown per run on the Results tab: stale forecast data, forecast models whose band coverage is off, rental-fit
notes (e.g. a month with one observation), utilities notes, a special-assessment tail above the threshold, tax
flags, and ΔW flags (e.g. Cornish-Fisher not monotone).

### 7.3 Plot types

Bands are the report band (e.g. 10–90%) and the dashed outer band (e.g. 1–99%), with the median.

| Group | Plot type | Shows |
|---|---|---|
| Models | `forecast_term_structure`, `forecast_monthly_rate` | a founding model's projected index level / annualized growth rate (from its build script) |
| | `forecast_fit_check`, `forecast_horizon_check` | a founding model against its own history |
| | `derived_latent_model` | a derived latent's components and combined growth |
| | `prior_periods_stairstep`, `prior_periods_projection` | carrying-cost priors (HOA, market value; insurance, maintenance, utilities) |
| | `special_assessment_count` | the chance of k assessments by horizon |
| | `utilities_year1_breakdown` | year-1 utilities by category, occupied days, degree-days, calibrated values |
| | `market_value_calibration`, `market_value_correction` | the Denver-to-Keystone line; naive vs calibrated stair-step |
| | `rental_prior` | occupancy or ADR per month: the fit vs each source |
| | `manager_comparison` | year-1 gross and net under each manager |
| Buy scenarios | `carrying_cost_projection`, `hoa_dues`, `property_tax`, `special_assessment_cost`, `total_carrying_costs` | carrying costs |
| | `monthly_projection` | rented nights, ADR, gross rent, lodging (and the lease, for rent cases) |
| | `net_rental_income` | gross split into net + each deduction |
| | `tax_effects_by_year` | the condo's tax effect each year and at the sale |
| | `sale_proceeds` | sale price → net equity waterfall |
| | `delta_w_distribution`, `delta_w_variance_breakdown`, `delta_w_components`, `delta_w_difference_fund` | ΔW, its drivers, expected wealth by branch, the spending gap and fund |
| Rent cases | `portfolio` | the invested portfolio and its taxes |
| Run | `run_summary` | P(buy beats rent) across every scenario |

---

## 8. Assumptions and implementation choices

**The comparison**
- Both branches liquidate and are taxed at the horizon. Equal incomes; budget matching (only the spending gap
  matters); savings both households make anyway are assumed taxed alike.
- The rent branch invests only **your own cash**, never the family loan (it exists only to fund a purchase).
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
  material participation; §280A carryforwards and suspended rules as in [6.4](#64-the-stages-in-order).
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

## 9. Known limitations and planned refinements

- **Short-horizon risk is understated.** At a 1-year horizon all three founding models' 80% bands cover only
  ~61–66% of history (spread ~1.7× too narrow), and the market model is too narrow at every horizon and starts
  "hot" (its latest annual rate ~14%). Cause: the projection integrates the trailing-12-month rate as if it were
  instantaneous. A random-walk market model is the candidate fix. The forecast check plots show this.
- **Founding processes assumed uncorrelated.** History (1987–2026): home price–market +0.27, general–market +0.08,
  general–home price −0.01. Using them would narrow ΔW's spread (the sale price and the portfolio partly cancel).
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

---

## 10. Data, storage and reproducibility

- **One database** (`workspace/condobuy.sqlite`) holds every run: its inputs snapshot (enough to rerun it
  exactly), the models it used, every scenario's results stage by stage, the summary, the data for every plot, and
  the **manifest** (when it ran, the code's git commit and whether it had uncommitted changes, the inputs'
  fingerprint, the run settings, each forecast model's data dates and raw-file SHA-256, the saved session, every
  warning). Past runs are kept; plots are drawn from saved data on demand.
- **Sessions** are stored in the same database, revision by revision, with their input files. Export them (one
  JSON file each) to back them up or move them.
- **Git** tracks code, functionality and settings only (including the tax data and `input_deck.yaml`); everything
  produced or saved stays in the ignored workspace.
- **A single stage can be re-run** from any saved run (Developer tab), with no internet calls and nothing
  upstream recomputed.

---

## 11. How-to recipes

- **Compare two prices / managers / personal-use plans:** add the values to the sweep in section 1; each becomes
  its own scenarios in the same summary.
- **Try "what if I ignore the manager's projection":** set that source's `include: false` (section 7).
- **Turn off special assessments:** `carrying_costs.special_assessment.annual_rate: 0`.
- **Model a self-managed rental:** add a manager with `managed_by: self` and its fees, and add its name to
  `scenario.rental_manager` (a non-resident self-managed unit gets a second-home loan).
- **Model a family loan that's forgiven:** sweep `scenario.family_loan_repaid_at_sale: [true, false]`.
- **Use new temperature normals or assessor history:** attach the file on the Sessions tab, type its name in the
  field, save.
- **Refresh the forecast data:** run the three build scripts (or `run/main.py --refresh`), then run again.
- **Check that a result is numerically stable:** raise the solver settings (section 13) and confirm it doesn't move.
- **Back up everything:** export each session; copy `workspace/` (especially `inputs/files/` and `models/`).
- **Run from a clean slate on another machine:** clone, `uv sync`, run the three build scripts, copy in your input
  files, import your exported sessions.

---

## 12. For developers

- `src/condobuyuq2026/` is the package. The run is a pipeline of registered stages with declared dependencies
  (`pipeline/stages.py`); each stage's result is saved, so any stage can be re-run from saved upstream data.
  Inputs are validated by `input_deck.py` (the single source of truth; the GUI shows its errors). Models
  (definitions) live in `models/`; fitted instances live in each run. The API server is `server.py` (FastAPI;
  endpoint list in its docstring; interactive docs at `/docs`).
- The GUI is `gui/index.html` + `gui/css/app.css` + ES modules in `gui/js/`: `layout.js` lists the pages (move a
  section or reorder tabs there), `sections/sNN_<id>.js` holds one deck section each (fields, editors, preview).
- Checks: `uv run ruff check src run`, `uv run mypy src`, and a full `uv run python run/main.py`. There's no test
  suite yet; the stage design is meant to support one.
- Never commit anything from `workspace/`.

---

## 13. Disclaimer

This tool is a personal decision aid. Its tax calculations are directional, not a filing; its forecasts are
statistical models of past data, not predictions; and most of its example inputs are placeholders. Consult a tax
professional and your own lender, HOA and property manager before relying on any result.
