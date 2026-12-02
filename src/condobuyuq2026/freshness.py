"""Checks whether each forecast_models entry's underlying raw data is stale (behind its own
EXPECTED reporting lag), and updates it. Every run checks and WARNS (it never silently works off stale market data
without saying so). Updating re-runs the entry's run/manual build script, which downloads fresh data (a LIVE internet
call) and refits; it's triggered from the GUI:
  - the program setting auto_update_forecasts (condobuyuq2026.settings, on by default): at the start of each run,
    execute_run(refresh=True) updates every STALE entry (refresh_stale_forecast_models). A failed download never stops
    the run: it carries on with the saved fit, and the stale warning stays;
  - the "Update now" button on each forecast-model card, and the Developer page's rebuild buttons
    (update_forecast_model, through POST /api/forecast-models/{name}/update).

MOTIVATION (the user's own words, paraphrased): manual model development (choosing/checking a
model's STRUCTURE via run/manual/build_*.py) is a deliberate, one-time act; but once a model's
structure is settled, running the simulation shouldn't require a manual re-fetch every time, nor should
it silently keep using an old fit forever, nor should it hit a rate-limited API 100 times if it's run 100
times in a day. A refresh throttles itself naturally: once a given month's
data has been pulled, every later run that same month sees it's already current and skips the live
call entirely -- the live pull only fires again once a new calendar month has fully elapsed.

STABLE FIT NAMES (user, 2026-12-02): each build script writes ONE fit, STANDARD_FIT_NAMES[name], overwriting its
workspace/data/raw/<fit>.csv and workspace/models/<fit>/ IN PLACE, so an update never requires changing the inputs'
forecast_models.<name> (runs copy the fit they used, so past runs are unaffected). The names used to carry the month
their data ended, which an update made wrong; the GUI shows the data's months instead (data_months). Old names still
resolve: workspace.LEGACY_FIT_NAMES. An entry naming some OTHER fit (one built by hand) is never auto-updated: its
build script would only rewrite the standard fit.

PER-SOURCE EXPECTED LAG (see EXPECTED_LAG_MONTHS): not every source reports its own just-closed
month promptly. BLS CPI (general) and yfinance (market) do -- checked against the last FULLY
COMPLETED calendar month (1 month behind today's own month). S&P/Case-Shiller (home_price, via
FRED's DNXRNSA) does NOT: confirmed against FRED and S&P Dow Jones Indices directly (2026-09-25)
that it (a) is itself a 3-month moving average and (b) is published on the last Tuesday of the
SECOND month after the reference month closes -- e.g. July 2026's index isn't released until the
last Tuesday of September 2026. Net effect: a given month's data isn't expected until 3 months
after that month, i.e. checked against 3 months behind today's own month, not 1 -- using the
default 1-month check against home_price would flag it "stale" (and re-trigger a live FRED pull)
on almost every run, since FRED's own data is always exactly this far behind by design, not because
anything is actually wrong. (FRED has no rate limit -- see data_sources.fetch_fred_series's own
docstring -- so this was harmless, just wasteful; now fixed.)
"""

from __future__ import annotations

import os
import subprocess
import sys
from datetime import date
from pathlib import Path
from typing import Any

from condobuyuq2026.context import RunContext
from condobuyuq2026.paths import REPO_ROOT
from condobuyuq2026.raw_data import load_raw_csv
from condobuyuq2026.workspace import WORKSPACE_ENV_VAR, Workspace
from condobuyuq2026.reporting import print_forecast_model_refresh, print_forecast_model_up_to_date

FORECAST_MODEL_BUILD_SCRIPTS: dict[str, Path] = {
    "general": REPO_ROOT / "run" / "manual" / "build_general_price_model.py",
    "home_price": REPO_ROOT / "run" / "manual" / "build_co_home_price_model.py",
    "market": REPO_ROOT / "run" / "manual" / "build_market_model.py",
}

# The fit each build script writes (its MODEL_NAME): the name to put in forecast_models.<name>.
STANDARD_FIT_NAMES: dict[str, str] = {
    "general": "bls_cpi_all_nsa",
    "home_price": "fred_denver_homes",
    "market": "yfinance_spx",
}

# How many months behind TODAY'S OWN calendar month a source's data is expected to reach -- 1 (the
# last fully completed calendar month) unless listed here. See module docstring's "PER-SOURCE
# EXPECTED LAG" note for home_price's 3-month figure.
EXPECTED_LAG_MONTHS: dict[str, int] = {"home_price": 3}


def _month_offset(today: date, months_back: int) -> tuple[int, int]:
    """(year, month) for the calendar month `months_back` months before today's own month -- e.g.
    months_back=1 on 2026-09-25 gives (2026, 8): September itself isn't over yet, so it doesn't
    count, no matter how many of its days have already elapsed."""
    total = today.year * 12 + (today.month - 1) - months_back
    year, month_index0 = divmod(total, 12)
    return year, month_index0 + 1


def last_full_calendar_month(today: date | None = None) -> tuple[int, int]:
    """(year, month) of the last FULLY COMPLETED calendar month as of `today` (real today if not
    given) -- see _month_offset. This is the default expected lag (EXPECTED_LAG_MONTHS's fallback,
    1 month) -- most sources report their own just-closed month promptly."""
    return _month_offset(today or date.today(), 1)


def expected_latest_month(name: str, today: date | None = None) -> tuple[int, int]:
    """(year, month) forecast_models.<name> should have data through by now, given its own known
    reporting lag (see EXPECTED_LAG_MONTHS) -- 1 month behind (last_full_calendar_month) by
    default, or that source's own documented lag if listed."""
    return _month_offset(today or date.today(), EXPECTED_LAG_MONTHS.get(name, 1))


def latest_data_month(model_name: str, workspace: Workspace) -> tuple[int, int]:
    """(year, month) of the last observation in the workspace's data/raw/<model_name>.csv (sorted ascending)."""
    last_row = load_raw_csv(workspace, model_name)[-1]
    return int(last_row["year"]), int(last_row["period"][1:])


def is_forecast_model_stale(name: str, model_name: str, workspace: Workspace, today: date | None = None) -> bool:
    """True if forecast_models.<name>'s raw data (workspace/data/raw/<model_name>.csv, see
    raw_data.load_raw_csv -- already sorted chronologically ascending, so its last row is the
    latest observation) doesn't yet reach that source's own expected latest month (see
    expected_latest_month) -- i.e. its build script hasn't been (re-)run since new data should have
    become available."""
    return latest_data_month(model_name, workspace) < expected_latest_month(name, today)


def data_months(model_name: str, workspace: Workspace) -> dict[str, str] | None:
    """{"first", "last"} ("YYYY-MM") of a fit's raw data, or None if it has no readable data file."""
    try:
        rows = load_raw_csv(workspace, model_name)
    except (OSError, ValueError, KeyError, IndexError):
        return None
    if not rows:
        return None
    first, last = rows[0], rows[-1]
    return {"first": f"{int(first['year'])}-{int(first['period'][1:]):02d}",
            "last": f"{int(last['year'])}-{int(last['period'][1:]):02d}"}


def forecast_status(workspace: Workspace, today: date | None = None) -> dict[str, Any]:
    """What the GUI shows about the founding fits: {"fits": {fit name: {"first", "last"} or None} for every fit in
    the workspace, "processes": {name: {"standard_fit", "expected", "script"}}} -- a fit is out of date for process
    <name> when its "last" month is before that process's "expected" one (is_forecast_model_stale)."""
    models = workspace.models_dir
    names = sorted(p.parent.name for p in models.glob("*/fit.json")) if models.exists() else []
    processes = {}
    for name, script in FORECAST_MODEL_BUILD_SCRIPTS.items():
        year, month = expected_latest_month(name, today)
        shown = script.relative_to(REPO_ROOT).as_posix() if script.is_relative_to(REPO_ROOT) else script.as_posix()
        processes[name] = {"standard_fit": STANDARD_FIT_NAMES[name], "expected": f"{year}-{month:02d}",
                           "script": shown}
    return {"fits": {n: data_months(n, workspace) for n in names}, "processes": processes}


def _run_build_script(script_path: Path, workspace: Workspace) -> None:
    """Runs a run/manual/build_*.py script with this process's own Python (sys.executable -- this
    only ever runs from inside `uv run ...`, so it's already the project's venv), equivalent to
    `uv run python <script_path>` from the repo root. The script writes into THIS run's workspace
    (passed through the CONDOBUY_WORKSPACE environment variable, which Workspace.default() reads). Its output is
    printed here (so a job's log captures it); a failure raises RuntimeError with the end of its error output."""
    env = {**os.environ, WORKSPACE_ENV_VAR: str(workspace.root), "PYTHONIOENCODING": "utf-8"}
    done = subprocess.run([sys.executable, str(script_path)], cwd=REPO_ROOT, env=env, capture_output=True, text=True,
                          encoding="utf-8", errors="replace")
    if done.stdout:
        print(done.stdout, end="" if done.stdout.endswith("\n") else "\n")
    if done.returncode != 0:
        tail = [line for line in done.stderr.strip().splitlines() if line.strip()][-1:] or ["no error output"]
        print(done.stderr, end="")
        raise RuntimeError(f"{script_path.name} failed: {tail[0]}")


def update_forecast_model(name: str, workspace: Workspace) -> None:
    """Re-runs forecast_models.<name>'s build script now, stale or not (the GUI's update buttons): downloads fresh
    data (LIVE internet call) and refits STANDARD_FIT_NAMES[name]. Raises KeyError for an unknown name and
    RuntimeError if the script fails (the saved fit is then unchanged unless the script got as far as saving)."""
    script_path = FORECAST_MODEL_BUILD_SCRIPTS[name]
    print_forecast_model_refresh(name, STANDARD_FIT_NAMES[name], script_path)
    _run_build_script(script_path, workspace)


def refresh_stale_forecast_models(ctx: RunContext, today: date | None = None) -> list[str]:
    """Checks every forecast_models entry (general/home_price/market) for staleness (see
    is_forecast_model_stale) and re-runs its build script (see FORECAST_MODEL_BUILD_SCRIPTS) for
    each one that is -- printing a message either way (see reporting.print_forecast_model_refresh/
    print_forecast_model_up_to_date) so it's visible whether or not a refresh happened. Only an entry naming its
    standard fit (STANDARD_FIT_NAMES, or a legacy name for it) is updated. A failed update is printed and skipped: the
    run carries on with the saved fit (and warns that it's stale). Reached through execute_run(refresh=True): the
    auto_update_forecasts setting on a GUI run, or run_example(..., refresh=True).

    Returns the list of forecast_models keys actually refreshed (empty if everything was already
    current).
    """
    deck = ctx.deck
    refreshed = []
    for name, script_path in FORECAST_MODEL_BUILD_SCRIPTS.items():
        model_name = deck["forecast_models"][name]["model_name"]
        if not is_forecast_model_stale(name, model_name, ctx.workspace, today):
            print_forecast_model_up_to_date(name, model_name)
            continue
        if ctx.workspace.model_dir(model_name).name != STANDARD_FIT_NAMES[name]:
            print(f"forecast_models.{name} ({model_name}) is out of date, but it isn't the fit "
                  f"{script_path.name} builds ({STANDARD_FIT_NAMES[name]}) -- not updated")
            continue
        print_forecast_model_refresh(name, model_name, script_path)
        try:
            _run_build_script(script_path, ctx.workspace)
        except (OSError, RuntimeError) as error:
            print(f"WARNING: couldn't update forecast_models.{name}: {error} -- using the saved fit")
            continue
        refreshed.append(name)
    return refreshed
