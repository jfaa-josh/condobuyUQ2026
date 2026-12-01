"""Running the pipeline (stages from pipeline.stages, in dependency order).

execute_run(ctx)  a complete run (freshness check, a new run in the database, run_pipeline) -- main.py and the API.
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
from condobuyuq2026.pipeline.outputs import collect_warnings, finish_run, summary_table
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
from condobuyuq2026.scenarios import get_scenario_set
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


def run_cases(ctx: RunContext) -> dict[str, Any]:
    """S5 + S6: the scenario set, then each buy scenario's rent case (once per reference_id, before the first buy
    scenario that uses it) and the buy scenario itself, stage by stage. Returns {"reference_cases",
    "reference_results", "scenarios"} (each scenario dict carrying every stage's result)."""
    run = ctx.require_run()
    reference_cases, scenarios = get_scenario_set(ctx)
    rent_cases: dict[int, Case] = {}
    rent_stages, buy_stages = case_stages("rent"), case_stages("buy")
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
    return {"reference_cases": reference_cases,
            "reference_results": {rid: case.results for rid, case in rent_cases.items()},
            "scenarios": scenarios}


def run_pipeline(ctx: RunContext, stale_forecasts: list[str], started: datetime) -> dict[str, Any]:
    """A full run (see the module docstring); ctx has its run attached. Marks the run completed (with its manifest)
    and returns the manifest."""
    builds: dict[str, Any] = {}
    for stage in ordered(BUILD_STAGES):
        builds[stage.name] = stage.build(ctx)
        if stage.report is not None:
            stage.report(builds[stage.name])
    print()
    run = run_cases(ctx)
    table = summary_table(run, ctx)
    save_run_summary(table, ctx)
    print_run_summary_report(len(table))
    warnings = collect_warnings(run, stale_forecasts, builds["rental_priors"], builds["carrying_cost_priors"], ctx,
                                builds["forecast_checks"])
    manifest = finish_run(run, ctx, started, warnings)
    print_run_manifest_report(manifest, len(warnings), ctx.require_run().store.path)
    return manifest


def execute_run(ctx: RunContext, refresh: bool = False) -> dict[str, Any]:
    """A complete run from a context WITHOUT a run attached (RunContext.from_deck_file / from_session): the
    forecast-data freshness check (warning only; refresh=True re-runs stale run/manual scripts -- live API calls),
    a new "scenario_run" in the run database (inputs snapshot = the deck; session recorded if any), run_pipeline,
    and "failed" status on any exception. Returns the manifest. Used by run/main.py and the API server."""
    started = datetime.now().astimezone()
    if refresh:
        refresh_stale_forecast_models(ctx)
    stale_forecasts = [
        name for name in FORECAST_MODEL_BUILD_SCRIPTS
        if is_forecast_model_stale(name, ctx.deck["forecast_models"][name]["model_name"], ctx.workspace)
    ]
    if stale_forecasts and not refresh:
        print_stale_forecast_models_warning(stale_forecasts)
    with Store(ctx.workspace) as store:
        run = store.start_run("scenario_run", inputs_json=json.dumps(ctx.deck),
                              session_id=ctx.session[0] if ctx.session else None,
                              session_revision=ctx.session[1] if ctx.session else None)
        ctx = dataclasses.replace(ctx, run=run)
        try:
            return run_pipeline(ctx, stale_forecasts, started)
        except BaseException:
            run.finish("failed")
            raise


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
        ctx = RunContext(deck=json.loads(inputs_json), workspace=workspace, run=new)
        try:
            if case_key is None:
                build = find_stage(stage_name)
                if isinstance(build, CaseStage):
                    raise ValueError(f"{stage_name!r} is a case stage: pass case_key")
                result = build.build(ctx)
            else:
                stage = find_stage(stage_name, case_kind)
                assert isinstance(stage, CaseStage)
                case = load_case(source, case_kind, case_key, stage)
                new.save_case(case.kind, case.key, source.load_case(case_kind, case_key))
                result = run_stage(stage, case, ctx)
            new.finish("completed")
        except BaseException:
            new.finish("failed")
            raise
        return {"run_id": new.run_id, "result": result}


def load_case(run: Any, case_kind: str, case_key: str, stage: CaseStage) -> Case:
    """A case rebuilt from a saved run: its fields plus every upstream stage result `stage` needs (and, for a buy
    case, its rent case with the rent results it needs)."""
    same, rent_needs = _closure(stage)
    fields = run.load_case(case_kind, case_key)
    reference_id = fields.get("reference_id")
    if case_kind == "rent":
        case = Case("rent", case_key, {k: v for k, v in fields.items() if k != "reference_id"}, reference_id=reference_id)
    else:
        rent = None
        if rent_needs:
            rent_key = reference_label(reference_id, fields)
            rent_fields = run.load_case("rent", rent_key)
            rent = Case("rent", rent_key, {k: v for k, v in rent_fields.items() if k != "reference_id"},
                        reference_id=reference_id)
            for name in rent_needs:
                rent.results[name] = run.load_stage_result("rent", rent_key, name)
        case = _buy_case(dict(fields), rent)
    for name in same:
        case.results[name] = run.load_stage_result(case_kind, case_key, name)
    return case
