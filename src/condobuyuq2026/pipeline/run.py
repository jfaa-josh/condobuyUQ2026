"""Running the pipeline (stages from pipeline.stages, in dependency order).

preflight(ctx)    everything that would stop a run, found before it starts (the inputs, the workspace files).
execute_run(ctx)  a complete run (preflight, freshness check, a new run in the database, run_pipeline) -- what the
                  API server's POST /api/runs does.
run_example(id)   execute_run on a shipped example (presets.py): the developer's full-run check, without the GUI.
run_pipeline(ctx)  a full run: every build stage, the scenario set, every rent case and buy scenario stage by stage
                   (each result kept on the case and saved in the run database, with its plot data), then the
                   run-level outputs. ctx must have a run attached (store.Store.start_run).
rerun_stage(...)   ONE stage, for one case (or a build stage), re-run in a NEW run from a SAVED run's inputs, models
                   and upstream results -- no API calls, nothing upstream recomputed (architecture constraint T:
                   what tests and the GUI's developer tools will use).
"""

from __future__ import annotations

import dataclasses
import json
from datetime import datetime
from typing import Any

from condobuyuq2026.context import RunContext
from condobuyuq2026.freshness import (
    FORECAST_MODEL_BUILD_SCRIPTS,
    is_forecast_model_stale,
    refresh_stale_forecast_models,
)
from condobuyuq2026.input_deck import (
    DERIVED_LATENT_COMPONENTS,
    deck_for_closing,
    get_closing_dates,
    get_forecast_model_name,
    get_property_address,
    get_utilities_prior_config,
    validate_deck,
)
from condobuyuq2026.models.utilities import load_temperature_seasonal_data
from condobuyuq2026.pipeline.outputs import collect_warnings, finish_run, summary_table
from condobuyuq2026.presets import load_example
from condobuyuq2026.pipeline.stages import BUILD_STAGES, Case, CaseStage, case_stages, find_stage, ordered
from condobuyuq2026.reporting import (
    print_plots_stored,
    print_reference_cache_hit,
    print_reference_report,
    print_run_manifest_report,
    print_run_summary_report,
    print_stale_forecast_models_warning,
)
from condobuyuq2026.results import reference_label, save_run_summary, scenario_label
from condobuyuq2026.scenarios import get_scenario_set, upgrade_case_fields
from condobuyuq2026.sessions import migrate_deck
from condobuyuq2026.store import Store
from condobuyuq2026.workspace import Workspace


def run_stage(stage: CaseStage, case: Case, ctx: RunContext) -> Any:
    """Runs one case stage: compute, keep on the case, save in the run (minus `exclude`), report, save plot data."""
    result = stage.compute(case, ctx)
    case.results[stage.name] = result
    ctx.require_run().save_stage_result(case.kind, case.key, stage.name, result, exclude=stage.exclude)
    if stage.report is not None:
        stage.report(case, result, ctx)
    if stage.plots is not None:
        print_plots_stored(stage.plots_label or stage.name, stage.plots(case, result, ctx))
    return result


def _rent_case(reference_id: int, reference_case: dict[str, Any]) -> Case:
    return Case("rent", reference_label(reference_id, reference_case), reference_case, reference_id=reference_id)


def _buy_case(scenario: dict[str, Any], rent: Case | None) -> Case:
    # A buy scenario's results live on the scenario dict itself (the compute functions read scenario["<stage>"]).
    return Case("buy", scenario_label(scenario), scenario, results=scenario, rent=rent,
                reference_id=scenario["reference_id"])


def closing_context(ctx: RunContext, closing_date: str) -> RunContext:
    """The context every stage of one closing date's scenarios runs in: the inputs with that ONE closing date
    (input_deck.deck_for_closing) and, when the run compares several closing dates, the run's models under the
    prefix "c<closing_date>/" (store.RunHandle.scoped), so each date's closing-dependent models are kept apart."""
    several = len(get_closing_dates(ctx.deck)) > 1
    run = ctx.run.scoped(f"c{closing_date}/" if several else "") if ctx.run is not None else None
    return dataclasses.replace(ctx, deck=deck_for_closing(ctx.deck, closing_date), run=run)


def run_builds(stages: list[Any], ctx: RunContext) -> dict[str, Any]:
    """Runs the build stages that apply to these inputs, in order; returns {name: summary}."""
    builds: dict[str, Any] = {}
    for stage in stages:
        if not stage.applies(ctx.deck):
            continue
        builds[stage.name] = stage.build(ctx)
        if stage.report is not None:
            stage.report(builds[stage.name])
    return builds


def run_cases(ctx: RunContext, reference_cases: dict[int, dict[str, Any]], scenarios: list[dict[str, Any]]) -> None:
    """S6 for one closing date's scenarios (ctx = closing_context): each buy scenario's rent case (once per
    reference_id, before the first buy scenario that uses it) and the buy scenario itself, stage by stage (only the
    stages that apply to these inputs). Each scenario dict ends up carrying every stage's result."""
    run = ctx.require_run()
    rent_cases: dict[int, Case] = {}
    rent_stages = [s for s in case_stages("rent") if s.applies(ctx.deck)]
    buy_stages = [s for s in case_stages("buy") if s.applies(ctx.deck)]
    buy_stage_names = {s.name for s in buy_stages}
    for scenario in scenarios:
        reference_id = scenario["reference_id"]
        if reference_id in rent_cases:
            print_reference_cache_hit(reference_id)
        else:
            rent = _rent_case(reference_id, reference_cases[reference_id])
            run.save_case("rent", rent.key, {**rent.data, "reference_id": reference_id})
            print_reference_report(reference_id, rent.data)
            for stage in rent_stages:
                run_stage(stage, rent, ctx)
            rent_cases[reference_id] = rent
        case = _buy_case(scenario, rent_cases[reference_id])
        run.save_case("buy", case.key, {k: v for k, v in scenario.items() if k not in buy_stage_names})
        for stage in buy_stages:
            run_stage(stage, case, ctx)
        print()  # blank line -- groups this scenario's reference/alternative/result together


def run_pipeline(ctx: RunContext, stale_forecasts: list[str], started: datetime) -> dict[str, Any]:
    """A full run (see the module docstring); ctx has its run attached. The build stages that don't depend on the
    closing date run once; then, for each closing date (scenario.closing_date), the closing-dependent builds and
    that date's scenarios (closing_context). Marks the run completed (with its manifest) and returns the manifest."""
    stages = ordered(BUILD_STAGES)
    shared = run_builds([s for s in stages if not s.per_closing], ctx)
    print()
    reference_cases, scenarios = get_scenario_set(ctx)
    warnings: list[dict[str, str]] = []
    for closing in get_closing_dates(ctx.deck):
        date = closing["closing_date"]
        cctx = closing_context(ctx, date)
        builds = {**shared, **run_builds([s for s in stages if s.per_closing], cctx)}
        print()
        mine = [s for s in scenarios if s["closing_date"] == date]
        run_cases(cctx, reference_cases, mine)
        for warning in collect_warnings({"scenarios": mine}, stale_forecasts, builds.get("rental_priors", {}),
                                        builds["carrying_cost_priors"], cctx, builds["forecast_checks"]):
            if warning not in warnings:
                warnings.append(warning)
    run = {"reference_cases": reference_cases, "scenarios": scenarios}
    table = summary_table(run, ctx)
    save_run_summary(table, ctx)
    print_run_summary_report(len(table))
    manifest = finish_run(run, ctx, started, warnings)
    print_run_manifest_report(manifest, len(warnings), ctx.require_run().store.path)
    return manifest


class PreflightError(ValueError):
    """A run that can't start: `problems` lists every reason ([{"path", "message"}], as preflight returns)."""

    def __init__(self, problems: list[dict[str, str]]) -> None:
        self.problems = problems
        lines = "".join(f"\n  - {p['message']}" for p in problems)
        super().__init__(f"the run can't start:{lines}")


def preflight(ctx: RunContext) -> list[dict[str, str]]:
    """Everything that would stop a run, found BEFORE it starts, as [{"path", "message"}] (empty = ready): every
    input validation error (input_deck.validate_deck), then -- for valid inputs -- the workspace files a run needs:
    each founding forecast model's fit (workspace/models/<model_name>/fit.json) and raw data
    (workspace/data/raw/<model_name>.csv), both written by its run/manual build script, and the input files the
    inputs name (read the way the run reads them, so a missing or malformed file shows up here). Paths are the
    fields responsible, so the GUI shows each problem next to its field."""
    problems = validate_deck(ctx.deck)
    if problems:
        return problems
    deck, workspace = ctx.deck, ctx.workspace
    for name in DERIVED_LATENT_COMPONENTS:
        model_name = get_forecast_model_name(name, deck)
        where = f"forecast_models.{name}"
        script = FORECAST_MODEL_BUILD_SCRIPTS[name].name
        fit = workspace.model_dir(model_name) / "fit.json"
        if not fit.exists() or fit.stat().st_size == 0:
            problems.append({"path": where, "message": f"{where}: no fitted model {model_name!r} in the workspace "
                             f"({workspace.relative(fit)}); build it with Download and fit under Forecast models (run/manual/{script})"})
        raw = workspace.raw_csv_path(model_name)
        if not raw.exists():
            problems.append({"path": where, "message": f"{where}: no raw data for {model_name!r} in the workspace "
                             f"({workspace.relative(raw)}); fetch it with Update now under Forecast models (run/manual/{script})"})
    first = closing_context(ctx, get_closing_dates(deck)[0]["closing_date"])  # the files don't depend on the date
    file_checks: list[tuple[str, Any]] = [
        ("carrying_costs.utilities.seasonal_data_source",
         lambda: load_temperature_seasonal_data(get_utilities_prior_config(deck)["seasonal_data_source"], first)),
    ]
    for where, load in file_checks:
        try:
            load()
        except Exception as error:  # noqa: BLE001 -- every file problem becomes a message
            problems.append({"path": where, "message": f"{where}: {error}"})
    return problems


def execute_run(ctx: RunContext, refresh: bool = False) -> dict[str, Any]:
    """A complete run from a context WITHOUT a run attached (RunContext.from_session / from_example): preflight
    (raises PreflightError listing every problem, before anything is written), the forecast-data freshness check
    (refresh=True first updates stale fits -- live API calls, the GUI's auto_update_forecasts setting -- and a fit
    still stale after that is a warning), a new "scenario_run" in the
    run database (inputs snapshot = the deck; session recorded if any; label = the property's address, then where
    the inputs came from when that isn't a session -- user 2026-12-07: the address names the runs), run_pipeline,
    and "failed" status on any exception. Returns the manifest. Used by the API server and run_example."""
    started = datetime.now().astimezone()
    problems = preflight(ctx)
    if problems:
        raise PreflightError(problems)
    if refresh:
        refresh_stale_forecast_models(ctx)
    stale_forecasts = [
        name for name in FORECAST_MODEL_BUILD_SCRIPTS
        if is_forecast_model_stale(name, ctx.deck["forecast_models"][name]["model_name"], ctx.workspace)
    ]
    if stale_forecasts:
        print_stale_forecast_models_warning(stale_forecasts)
    with Store(ctx.workspace) as store:
        label = " · ".join(part for part in (get_property_address(ctx.deck), ctx.source) if part) or None
        run = store.start_run("scenario_run", label=label, inputs_json=json.dumps(ctx.deck),
                              session_id=ctx.session[0] if ctx.session else None,
                              session_revision=ctx.session[1] if ctx.session else None)
        ctx = dataclasses.replace(ctx, run=run)
        try:
            return run_pipeline(ctx, stale_forecasts, started)
        except BaseException:
            run.finish("failed")
            raise


def run_example(example_id: str, workspace: Workspace | None = None, refresh: bool = False) -> dict[str, Any]:
    """A full run of a shipped example (presets.load_example) -- the developer's check that the whole pipeline works:
        uv run python -c "from condobuyuq2026.pipeline.run import run_example; run_example('summit_county_condo')"
    Prints the developer log; returns the manifest. refresh=True also re-runs stale forecast-model build scripts
    (LIVE internet calls)."""
    return execute_run(RunContext.from_example(load_example(example_id), workspace), refresh)


def _closure(stage: CaseStage) -> tuple[set[str], set[str]]:
    """Every same-kind stage and rent stage `stage` needs, transitively."""
    same, rent = set(), set()
    pending = list(stage.needs)
    while pending:
        need = pending.pop()
        if need.startswith("rent:"):
            name = need.split(":", 1)[1]
            if name not in rent:
                rent.add(name)
                pending += [f"rent:{n}" for n in find_stage(name, "rent").needs]
        elif need not in same:
            same.add(need)
            pending += list(find_stage(need, stage.case_kind).needs)
    return same, rent


def rerun_stage(source_run_id: str, stage_name: str, case_key: str | None = None, case_kind: str = "buy",
                workspace: Workspace | None = None) -> dict[str, Any]:
    """Re-runs ONE stage in a new run (kind "stage_run") from saved run `source_run_id`: the same inputs (the source
    run's deck snapshot), its models copied over, and -- for a case stage -- the case's fields and every upstream
    stage result it needs loaded from the database. Saves the stage's result and plot data in the new run.
    Returns {"run_id", "result"}. A build stage: case_key None."""
    workspace = workspace or Workspace.default()
    with Store(workspace) as store:
        source = store.run(source_run_id)
        inputs_json = store.run_inputs_json(source_run_id)
        label = f"{stage_name}" + (f" {case_kind}:{case_key}" if case_key else "") + f" from {source_run_id}"
        new = store.start_run("stage_run", label=label, inputs_json=inputs_json)
        new.copy_models_from(source_run_id)
        folder = workspace.input_files_dir  # an old run's input files (its CSV of past assessor's values)
        files = {f.name: f.read_bytes() for f in folder.iterdir() if f.is_file()} if folder.is_dir() else {}
        ctx = RunContext(deck=migrate_deck(json.loads(inputs_json), files), workspace=workspace, run=new)
        try:
            if case_key is None:
                build = find_stage(stage_name)
                if isinstance(build, CaseStage):
                    raise ValueError(f"{stage_name!r} is a case stage: pass case_key")
                if not build.applies(ctx.deck):
                    raise ValueError(f"{stage_name!r} doesn't apply to this run's inputs (switched off)")
                if build.per_closing:  # once per closing date, as the run built it
                    result = {c["closing_date"]: build.build(closing_context(ctx, c["closing_date"]))
                              for c in get_closing_dates(ctx.deck)}
                    if len(result) == 1:
                        result = next(iter(result.values()))
                else:
                    result = build.build(ctx)
            else:
                stage = find_stage(stage_name, case_kind)
                assert isinstance(stage, CaseStage)
                case = load_case(source, case_kind, case_key, stage)
                new.save_case(case.kind, case.key, source.load_case(case_kind, case_key))
                result = run_stage(stage, case, closing_context(ctx, case.data["closing_date"]))
            new.finish("completed")
        except BaseException:
            new.finish("failed")
            raise
        return {"run_id": new.run_id, "result": result}


def load_case(run: Any, case_kind: str, case_key: str, stage: CaseStage) -> Case:
    """A case rebuilt from a saved run: its fields plus every upstream stage result `stage` needs (and, for a buy
    case, its rent case with the rent results it needs)."""
    same, rent_needs = _closure(stage)
    saved = run.load_case(case_kind, case_key)
    fields = upgrade_case_fields(saved)  # an old run's fields in today's shape (scenarios.upgrade_case_fields)
    reference_id = fields.get("reference_id")
    if case_kind == "rent":
        case = Case("rent", case_key, {k: v for k, v in fields.items() if k != "reference_id"}, reference_id=reference_id)
    else:
        rent = None
        if rent_needs:
            if reference_id is None:
                raise ValueError(f"saved buy case {case_key!r} has no reference_id: can't find its rent case")
            rent_key = _rent_key_of(run, int(reference_id), saved)
            rent_fields = upgrade_case_fields(run.load_case("rent", rent_key))
            rent = Case("rent", rent_key, {k: v for k, v in rent_fields.items() if k != "reference_id"},
                        reference_id=reference_id)
            for name in rent_needs:
                rent.results[name] = run.load_stage_result("rent", rent_key, name)
        case = Case("buy", case_key, fields, results=fields, rent=rent, reference_id=reference_id)
    for name in same:
        case.results[name] = run.load_stage_result(case_kind, case_key, name)
    return case


def _rent_key_of(run: Any, reference_id: int, buy_fields: dict[str, Any]) -> str:
    """The saved key of the rent case a buy case pairs with: the one whose saved reference_id matches."""
    for key in run.case_keys("rent"):
        if run.load_case("rent", key).get("reference_id") == reference_id:
            return key
    return reference_label(reference_id, buy_fields)
