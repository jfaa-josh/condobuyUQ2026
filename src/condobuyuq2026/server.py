"""The local API server (FastAPI): what the GUI talks to. Start it with `uv run python run/serve.py` (binds to
127.0.0.1 only), then open http://127.0.0.1:8000/ for the GUI. Every endpoint is under /api; the interactive docs are
at /docs.

  GET    /api/health                              status, the workspace, and this server process's boot_id (the GUI
                                                  starts fresh after a restart instead of reopening the address's session)
  GET    /api/manual                              README.md rendered for the Help page, and its intro (Start page)
  GET    /api/settings                            the program settings (settings.py: every session, not saved in one)
  PUT    /api/settings              {auto_update_forecasts?}  changes them (switching auto-update on starts it)
  GET    /api/defaults                            the default inputs (presets.py: generic placeholders; the GUI's start)
  PUT    /api/defaults              {inputs, confirm: "default"}  replaces the default inputs file (Developer page)
  GET    /api/examples                            the shipped examples (presets.py)
  GET    /api/examples/{id}                       one example: name, description, notes, inputs, input file names
  POST   /api/examples              {example_id, name, description, inputs, files?, files_from_*?}
                                                  saves the inputs as a NEW example (refuses an existing id)
  PUT    /api/examples/{id}         {confirm: id, inputs, name?, description?, files?, files_from_*?}
                                                  overwrites an existing example (Developer page)
  POST   /api/validate              {inputs}      every validation error a run would raise, with its field path,
                                                 and the warnings that don't block a run (tax residency)
  GET    /api/sessions                            saved sessions (latest revision of each)
  POST   /api/sessions              {name, inputs, session_id?, note?, files?, files_from_*?}
                                                  saves a NEW session, or a new REVISION of session_id; input files
                                                  not given (base64) come from files_from_session/_revision (else
                                                  session_id's latest) or files_from_example, then the workspace.
                                                  The session's last 5 revisions are kept (sessions.MAX_REVISIONS)
  GET    /api/sessions/{id}?revision=             one revision: inputs + input file names + the session's revisions
  PATCH  /api/sessions/{id}         {name, note?}  renames a session (every revision)
  DELETE /api/sessions/{id}?revision=             one revision, or the whole session
  POST   /api/sessions/delete    {session_ids}   deletes whole sessions (every revision), then compacts the database
  GET    /api/sessions/{id}/export?revision=      a self-contained JSON document (backup / hand-off)
  POST   /api/sessions/import       {document}    an exported document, saved as a new session
  POST   /api/runs                  {session_id, revision?}       starts a run (background job); 422 + every
                                                  problem (pipeline.run.preflight) if it can't run
  GET    /api/runs                                every run in the database (`deletable`: not a run in progress)
  POST   /api/runs/delete        {run_ids}       deletes runs (everything saved under them, their cached plot
                                                  images), then compacts the database (409 for a run in progress)
  GET    /api/storage                             the database's and the plot cache's sizes, and the cache's limits
  GET    /api/runs/{run_id}                       one run: status, manifest, cases
  GET    /api/runs/{run_id}/summary               the summary across scenarios (rows)
  GET    /api/runs/{run_id}/results/{kind}/{key}/{stage}   one stage result (tagged JSON, serialization.encode)
  POST   /api/runs/{run_id}/rerun   {stage, case_key?, case_kind?}  re-runs ONE stage from that run (background job)
  GET    /api/jobs                                this server's jobs, newest first (no logs)
  GET    /api/jobs/{job_id}                       a background job: status, run_id when done, its log so far
  GET    /api/stages                              every pipeline stage, with its input section (the Developer page)
  GET    /api/forecast-fits                       the founding forecast fits in the workspace (section 2's picker), each
                                                  fit's data months, what each process expects by now, its last
                                                  update attempt (freshness), and the automatic update job
  POST   /api/forecast-models/{name}/update       downloads fresh data and refits that founding model now (background
                                                  job running its run/manual build script: a LIVE internet call)
  GET    /api/jurisdictions                       the tax-law data files as one tree (the GUI's tax previews)
  GET    /api/plot-types                          every plot type the code can draw, its plain title and the
                                                  question it answers (plotting.registry.PLOT_TYPES, QUESTIONS)
  GET    /api/plots?plot_type=&run_id=            the plot data available (what the visualization page lists)
  GET    /api/plots/{plot_id}.png                 a plot, drawn on demand from its saved data (then cached)
  GET    /                                        the GUI (gui/index.html; its modules and styles under /gui/)
  GET    /favicon.ico                             the GUI's icon (gui/favicon.svg)

Runs execute one at a time in a background thread (a run prints its developer log, which the job captures); request
handlers never print. With the auto_update_forecasts setting on, the server starts by queueing an automatic update of
out-of-date forecast data (a background job; LIVE downloads; freshness.update_stale_forecast_models). Storage looks after itself (user, 2026-12-02): at start the server trims the plot cache
(plotting.cache) and compacts the database if deletions left free space (a delete during a run defers it to then). The GUI is served by this server, so it is same-origin: no cross-origin access is allowed
(no CORS middleware).
"""

from __future__ import annotations

import base64
import contextlib
import io
import json
import logging
import math
import threading
import uuid
from collections.abc import AsyncIterator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from condobuyuq2026.context import RunContext
from condobuyuq2026.freshness import (
    FORECAST_MODEL_BUILD_SCRIPTS,
    auto_update_due,
    forecast_status,
    update_forecast_model,
    update_stale_forecast_models,
)
from condobuyuq2026.jurisdictions import jurisdiction_data_tree
from condobuyuq2026.manual import manual
from condobuyuq2026.paths import REPO_ROOT
from condobuyuq2026.pipeline.run import execute_run, preflight, rerun_stage
from condobuyuq2026.pipeline.stages import BUILD_STAGES, case_stages, ordered
from condobuyuq2026.presets import (
    list_examples,
    load_default_inputs,
    load_example,
    save_default_inputs,
    save_example,
)
from condobuyuq2026.plotting.cache import MAX_AGE_DAYS, MAX_BYTES, cache_size, cached_plot, prune, remove_plots
from condobuyuq2026.plotting.registry import PLOT_TYPES, QUESTIONS, render_plot
from condobuyuq2026.serialization import encode
from condobuyuq2026.sessions import (
    delete_session,
    export_session,
    import_session,
    input_file_names,
    list_revisions,
    list_sessions,
    load_session,
    save_session,
    update_session_details,
    validate,
    warnings as input_warnings,
)
from condobuyuq2026.settings import load_settings, save_settings
from condobuyuq2026.store import Store
from condobuyuq2026.workspace import Workspace

GUI_DIR = REPO_ROOT / "gui"
WORKSPACE = Workspace.default()
BOOT_ID = uuid.uuid4().hex[:12]  # new each time the server starts (GET /api/health)



def _maintain_storage() -> None:
    """At start: trim the plot cache, and compact the database if deletions left free space in it. Never stops the
    server from starting."""
    try:
        prune(WORKSPACE.plot_cache_dir)
        with Store(WORKSPACE) as store:
            if store.reclaimable():
                store.compact()
    except Exception as error:  # noqa: BLE001 -- housekeeping only
        logging.getLogger("uvicorn.error").warning("storage housekeeping skipped: %s", error)


def _migrate_workspace() -> None:
    """At start: renames founding fits saved under their old dated names (workspace.LEGACY_FIT_NAMES)."""
    try:
        renamed = WORKSPACE.migrate_legacy_fit_names()
        if renamed:
            logging.getLogger("uvicorn.error").info("renamed forecast fits to stable names: %s", ", ".join(renamed))
    except OSError as error:
        logging.getLogger("uvicorn.error").warning("forecast fits not renamed: %s", error)


@contextlib.asynccontextmanager
async def _lifespan(_app: FastAPI) -> AsyncIterator[None]:
    _migrate_workspace()
    _maintain_storage()
    _start_auto_update()
    yield


app = FastAPI(title="condobuyUQ2026", description="Local API for the condobuyUQ2026 GUI.", lifespan=_lifespan)


def _json(data: Any) -> Response:
    """JSON with NaN/inf as null (browsers reject them)."""
    def clean(value: Any) -> Any:
        if isinstance(value, float) and not math.isfinite(value):
            return None
        if isinstance(value, dict):
            return {str(k): clean(v) for k, v in value.items()}
        if isinstance(value, (list, tuple)):
            return [clean(v) for v in value]
        return value
    return Response(json.dumps(clean(data), default=str), media_type="application/json")


@contextlib.contextmanager
def _errors():
    """KeyError -> 404, ValueError -> 422 (the message as the detail)."""
    try:
        yield
    except KeyError as error:
        raise HTTPException(404, str(error).strip("'\"")) from error
    except ValueError as error:
        raise HTTPException(422, str(error)) from error


@contextlib.contextmanager
def _store():
    store = Store(WORKSPACE)
    try:
        with _errors():
            yield store
    finally:
        store.close()


def _input_files(store: Store, inputs: dict[str, Any], given: dict[str, str] | None, files_from_session: str | None,
                 files_from_revision: int | None, files_from_example: str | None,
                 session_id: str | None = None) -> dict[str, bytes]:
    """The input files a save needs: those given (base64), then the revision or example the inputs came from
    (files_from_session/_revision, else session_id's latest; or files_from_example), then the workspace's
    inputs/files folder for any still missing. A revision no longer kept (another tab saved since) = the latest."""
    files = {name: base64.b64decode(content) for name, content in (given or {}).items()}
    source = files_from_session or session_id
    if source is not None:
        revision = files_from_revision if files_from_session else None
        if revision not in {r["revision"] for r in list_revisions(store, source)}:
            revision = None
        files = {**load_session(store, source, revision)["files"], **files}
    if files_from_example:
        files = {**load_example(files_from_example)["files"], **files}
    for name in input_file_names(inputs):
        if name not in files and (WORKSPACE.input_files_dir / name).exists():
            files[name] = (WORKSPACE.input_files_dir / name).read_bytes()
    return files


# ---------------------------------------------------------------------------------------------------
# Background jobs (runs, stage re-runs): one at a time
# ---------------------------------------------------------------------------------------------------


@dataclass
class Job:
    job_id: str
    kind: str
    label: str
    status: str = "queued"
    created: str = field(default_factory=lambda: datetime.now().astimezone().isoformat(timespec="seconds"))
    finished: str | None = None
    run_id: str | None = None
    error: str | None = None
    log: io.StringIO = field(default_factory=io.StringIO)

    def view(self) -> dict[str, Any]:
        return {"job_id": self.job_id, "kind": self.kind, "label": self.label, "status": self.status,
                "created": self.created, "finished": self.finished, "run_id": self.run_id, "error": self.error,
                "log": self.log.getvalue()}


_EXECUTOR = ThreadPoolExecutor(max_workers=1, thread_name_prefix="condobuy-job")
_JOBS: dict[str, Job] = {}
_JOBS_LOCK = threading.Lock()


def _submit(kind: str, label: str, work: Any) -> Job:
    job = Job(uuid.uuid4().hex[:12], kind, label)
    with _JOBS_LOCK:
        _JOBS[job.job_id] = job

    def target() -> None:
        job.status = "running"
        try:
            with contextlib.redirect_stdout(job.log):
                job.run_id = work()
            job.status = "completed"
        except BaseException as error:  # noqa: BLE001 -- reported on the job, never raised into the server
            job.status, job.error = "failed", f"{type(error).__name__}: {error}"
        finally:
            job.finished = datetime.now().astimezone().isoformat(timespec="seconds")
    _EXECUTOR.submit(target)
    return job


_AUTO: dict[str, Any] = {"job_id": None, "models": []}  # the latest automatic forecast update (this process)


def _start_auto_update() -> Job | None:
    """With the auto_update_forecasts setting on, queues an automatic update of every forecast model whose update is
    due (freshness.auto_update_due: missing or stale, not attempted within the retry window); None if off, none is
    due, or one is already queued or running. Never raises (it's called at server start)."""
    try:
        if not load_settings(WORKSPACE)["auto_update_forecasts"]:
            return None
        current = _JOBS.get(_AUTO["job_id"] or "")
        if current is not None and current.status in ("queued", "running"):
            return None
        due = [name for name in FORECAST_MODEL_BUILD_SCRIPTS if auto_update_due(name, WORKSPACE)]
        if not due:
            return None

        def work() -> None:
            update_stale_forecast_models(WORKSPACE, due)
        job = _submit("forecast_auto_update", f"automatic update of out-of-date forecast data: {', '.join(due)}", work)
        _AUTO.update(job_id=job.job_id, models=due)
        return job
    except Exception as error:  # noqa: BLE001 -- never stops the server
        logging.getLogger("uvicorn.error").warning("automatic forecast update not started: %s", error)
        return None


def _job_active() -> bool:
    """A run or stage re-run is queued or running in this server (so a run marked "running" is really in progress;
    with none active, a "running" run is one a stopped server left behind, and can be deleted)."""
    with _JOBS_LOCK:
        return any(j.status in ("queued", "running") for j in _JOBS.values())


# ---------------------------------------------------------------------------------------------------
# Request bodies
# ---------------------------------------------------------------------------------------------------


class InputsBody(BaseModel):
    inputs: dict[str, Any]


class SaveSessionBody(BaseModel):
    name: str
    inputs: dict[str, Any]
    session_id: str | None = None
    note: str | None = None
    files: dict[str, str] | None = None  # {filename: base64}
    files_from_session: str | None = None  # take the input files not in `files` from this saved revision
    files_from_revision: int | None = None  # (default: session_id's latest revision)
    files_from_example: str | None = None  # ... or from this shipped example


class SessionDetailsBody(BaseModel):
    name: str
    note: str | None = None


class ExampleBody(BaseModel):
    example_id: str | None = None
    name: str | None = None
    description: str | None = None
    inputs: dict[str, Any]
    confirm: str | None = None  # updates only: must equal the example's id (or "default" for the defaults)
    files: dict[str, str] | None = None
    files_from_session: str | None = None
    files_from_revision: int | None = None
    files_from_example: str | None = None


class ImportBody(BaseModel):
    document: dict[str, Any]
    name: str | None = None


class RunBody(BaseModel):
    session_id: str
    revision: int | None = None


class DeleteRunsBody(BaseModel):
    run_ids: list[str]


class DeleteSessionsBody(BaseModel):
    session_ids: list[str]


class SettingsBody(BaseModel):
    auto_update_forecasts: bool | None = None


class RerunBody(BaseModel):
    stage: str
    case_key: str | None = None
    case_kind: str = "buy"


# ---------------------------------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------------------------------


@app.get("/api/health")
def health() -> Response:
    return _json({"status": "ok", "workspace": WORKSPACE.root.as_posix(), "boot_id": BOOT_ID})


@app.get("/api/manual")
def manual_get() -> Response:
    """README.md rendered (the Help page) plus its intro block (the Start page), read fresh on every request."""
    return _json(manual())


@app.get("/api/settings")
def settings_get() -> Response:
    return _json(load_settings(WORKSPACE))


@app.put("/api/settings")
def settings_put(body: SettingsBody) -> Response:
    """Saves the changes; switching auto_update_forecasts on also starts an automatic update if one is due."""
    with _errors():
        settings = save_settings(WORKSPACE, body.model_dump(exclude_none=True))
    if body.auto_update_forecasts:
        _start_auto_update()
    return _json(settings)


@app.get("/api/defaults")
def defaults_get() -> Response:
    with _errors():
        return _json({"inputs": load_default_inputs()})


@app.put("/api/defaults")
def defaults_put(body: ExampleBody) -> Response:
    if body.confirm != "default":
        raise HTTPException(422, 'to replace the default inputs, confirm with "default"')
    with _errors():
        save_default_inputs(body.inputs)
        return _json({"updated": "defaults"})


@app.get("/api/examples")
def examples_list() -> Response:
    with _errors():
        return _json({"examples": list_examples()})


@app.get("/api/examples/{example_id}")
def examples_get(example_id: str) -> Response:
    with _errors():
        example = load_example(example_id)
        return _json({**{k: v for k, v in example.items() if k not in ("files", "path")},
                      "files": sorted(example["files"])})


@app.post("/api/examples")
def examples_create(body: ExampleBody) -> Response:
    with _store() as store:
        files = _input_files(store, body.inputs, body.files, body.files_from_session, body.files_from_revision,
                             body.files_from_example)
        return _json(save_example(body.example_id or "", body.name or "", body.description or "", body.inputs, files))


@app.put("/api/examples/{example_id}")
def examples_update(example_id: str, body: ExampleBody) -> Response:
    if body.confirm != example_id:
        raise HTTPException(422, f"to overwrite example {example_id!r}, confirm with its id")
    with _store() as store:
        current = load_example(example_id)
        files = _input_files(store, body.inputs, body.files, body.files_from_session, body.files_from_revision,
                             body.files_from_example or example_id)
        return _json(save_example(example_id, body.name or current["name"],
                                  current["description"] if body.description is None else body.description,
                                  body.inputs, files, overwrite=True))


@app.post("/api/validate")
def validate_inputs(body: InputsBody) -> Response:
    return _json({"errors": validate(body.inputs), "warnings": input_warnings(body.inputs)})


@app.get("/api/sessions")
def sessions_list() -> Response:
    with _store() as store:
        return _json({"sessions": list_sessions(store)})


@app.post("/api/sessions")
def sessions_save(body: SaveSessionBody) -> Response:
    with _store() as store:
        files = _input_files(store, body.inputs, body.files, body.files_from_session, body.files_from_revision,
                             body.files_from_example, body.session_id)
        return _json(save_session(store, body.name, body.inputs, files, body.session_id, body.note))


@app.get("/api/sessions/{session_id}")
def sessions_get(session_id: str, revision: int | None = None) -> Response:
    with _store() as store:
        session = load_session(store, session_id, revision)
        return _json({**{k: v for k, v in session.items() if k != "files"}, "files": sorted(session["files"]),
                      "revisions": list_revisions(store, session_id)})


@app.patch("/api/sessions/{session_id}")
def sessions_rename(session_id: str, body: SessionDetailsBody) -> Response:
    if not body.name.strip():
        raise HTTPException(422, "give the session a name")
    with _store() as store:
        update_session_details(store, session_id, body.name.strip(), body.note)
    return _json({"session_id": session_id})


@app.delete("/api/sessions/{session_id}")
def sessions_delete(session_id: str, revision: int | None = None) -> Response:
    with _store() as store:
        removed = delete_session(store, session_id, revision)
        if not removed:
            raise HTTPException(404, f"no session {session_id!r}" + (f" revision {revision}" if revision else ""))
        return _json({"deleted_revisions": removed})


@app.post("/api/sessions/delete")
def sessions_delete_many(body: DeleteSessionsBody) -> Response:
    """Deletes whole sessions (every revision and its input files); runs made from them keep their own inputs."""
    ids = list(dict.fromkeys(body.session_ids))
    if not ids:
        raise HTTPException(422, "pick at least one session to delete")
    with _store() as store:
        known = {s["session_id"] for s in list_sessions(store)}
        missing = [s for s in ids if s not in known]
        if missing:
            raise HTTPException(404, f"no session {', '.join(missing)}")
        revisions = sum(delete_session(store, session_id) for session_id in ids)
        compacted = not _job_active() and store.compact()
    return _json({"deleted": len(ids), "deleted_revisions": revisions, "compacted": compacted})


@app.get("/api/sessions/{session_id}/export")
def sessions_export(session_id: str, revision: int | None = None) -> Response:
    with _store() as store:
        return _json(export_session(store, session_id, revision))


@app.post("/api/sessions/import")
def sessions_import(body: ImportBody) -> Response:
    with _store() as store:
        return _json(import_session(store, body.document, body.name))


@app.post("/api/runs")
def runs_start(body: RunBody) -> Response:
    with _store() as store:
        session = load_session(store, body.session_id, body.revision)
    ctx = RunContext.from_session(session, WORKSPACE)
    problems = preflight(ctx)
    if problems:
        raise HTTPException(422, {"message": f"the session can't run yet ({len(problems)} problem"
                                  f"{'' if len(problems) == 1 else 's'})", "errors": problems})

    refresh = load_settings(WORKSPACE)["auto_update_forecasts"]

    def work() -> str:
        manifest = execute_run(ctx, refresh=refresh)
        return str(manifest["run_id"])
    job = _submit("run", f"{body.session_id}@{session['revision']}", work)
    return _json(job.view())


@app.get("/api/runs")
def runs_list() -> Response:
    busy = _job_active()
    with _store() as store:
        return _json({"runs": [{**r, "deletable": not (busy and r["status"] == "running")} for r in store.list_runs()]})


@app.post("/api/runs/delete")
def runs_delete(body: DeleteRunsBody) -> Response:
    """Deletes runs with everything saved under them and their cached plot images, then compacts the database
    (deferred to the next server start while a run is in progress). Other runs, stage re-runs included, are kept."""
    ids = list(dict.fromkeys(body.run_ids))
    if not ids:
        raise HTTPException(422, "pick at least one run to delete")
    busy = _job_active()
    with _store() as store:
        if busy:
            status = {r["run_id"]: r["status"] for r in store.list_runs()}
            going = [r for r in ids if status.get(r) == "running"]
            if going:
                raise HTTPException(409, f"still in progress: {', '.join(going)} (wait for it to finish)")
        plot_ids = store.delete_runs(ids)
        compacted = not busy and store.compact()
    removed = remove_plots(WORKSPACE.plot_cache_dir, plot_ids)
    return _json({"deleted": len(ids), "plot_images_removed": removed, "compacted": compacted})


@app.get("/api/storage")
def storage() -> Response:
    cache_bytes, cache_files = cache_size(WORKSPACE.plot_cache_dir)
    with _store() as store:
        database_bytes = store.size_bytes()
    return _json({"database_bytes": database_bytes, "plot_cache_bytes": cache_bytes, "plot_cache_files": cache_files,
                  "plot_cache_max_bytes": MAX_BYTES, "plot_cache_max_age_days": MAX_AGE_DAYS})


@app.get("/api/runs/{run_id}")
def runs_get(run_id: str) -> Response:
    with _store() as store:
        run = next((r for r in store.list_runs() if r["run_id"] == run_id), None)
        if run is None:
            raise HTTPException(404, f"no run {run_id!r}")
        row = store.conn.execute("SELECT manifest_json FROM runs WHERE run_id = ?", (run_id,)).fetchone()
        handle = store.run(run_id)
        return _json({**run, "manifest": json.loads(row[0]) if row[0] else None,
                      "cases": {"buy": handle.case_keys("buy"), "rent": handle.case_keys("rent")}})


@app.get("/api/runs/{run_id}/summary")
def runs_summary(run_id: str) -> Response:
    with _store() as store:
        table = store.run(run_id).load_stage_result("run", "run", "summary")
        return _json({"rows": table.to_dict(orient="records")})


@app.get("/api/runs/{run_id}/results/{case_kind}/{case_key}/{stage}")
def runs_result(run_id: str, case_kind: str, case_key: str, stage: str) -> Response:
    with _store() as store:
        return _json({"result": encode(store.run(run_id).load_stage_result(case_kind, case_key, stage))})


@app.post("/api/runs/{run_id}/rerun")
def runs_rerun(run_id: str, body: RerunBody) -> Response:
    with _store() as store:
        store.run(run_id)  # 404 if missing

    def work() -> str:
        return str(rerun_stage(run_id, body.stage, body.case_key, body.case_kind, WORKSPACE)["run_id"])
    job = _submit("rerun", f"{body.stage} {body.case_kind}:{body.case_key or '-'} from {run_id}", work)
    return _json(job.view())


@app.get("/api/jobs")
def jobs_list() -> Response:
    """This server process's jobs, newest first, without their logs (the GUI resumes watching an unfinished one)."""
    with _JOBS_LOCK:
        jobs = sorted(_JOBS.values(), key=lambda j: j.created, reverse=True)
    return _json({"jobs": [{k: v for k, v in j.view().items() if k != "log"} for j in jobs]})


@app.get("/api/stages")
def stages_list() -> Response:
    """Every pipeline stage (what a developer can re-run from a saved run): build stages, then case stages."""
    return _json({"stages": [{"name": s.name, "scope": "build", "case_kind": None, "description": s.description,
                              "section": s.section} for s in ordered(BUILD_STAGES)]
                  + [{"name": s.name, "scope": "case", "case_kind": kind, "description": s.description,
                      "section": s.section} for kind in ("rent", "buy") for s in case_stages(kind)]})


@app.get("/api/jobs/{job_id}")
def jobs_get(job_id: str) -> Response:
    job = _JOBS.get(job_id)
    if job is None:
        raise HTTPException(404, f"no job {job_id!r}")
    return _json(job.view())


@app.get("/api/forecast-fits")
def forecast_fits() -> Response:
    """The founding forecast fits in the workspace (workspace/models/<model_name>/fit.json, built by the run/manual
    scripts): what forecast_models.<name>.model_name can name ("fits"), each one's data months ("data") and each
    process's standard fit and the month its data should reach by now ("processes"): freshness.forecast_status."""
    status = forecast_status(WORKSPACE)
    job = _JOBS.get(_AUTO["job_id"] or "")
    auto = {"enabled": load_settings(WORKSPACE)["auto_update_forecasts"], "models": _AUTO["models"],
            "job": {k: v for k, v in job.view().items() if k != "log"} if job else None}
    return _json({"fits": list(status["fits"]), "data": status["fits"], "processes": status["processes"],
                  "retry_hours": status["retry_hours"], "auto": auto})


@app.post("/api/forecast-models/{name}/update")
def forecast_model_update(name: str) -> Response:
    """Downloads fresh data for founding model `name` (general, home_price or market) and refits it: a background job
    running its run/manual build script (a LIVE internet call), queued behind any run."""
    if name not in FORECAST_MODEL_BUILD_SCRIPTS:
        raise HTTPException(404, f"no forecast model {name!r}")

    def work() -> None:
        update_forecast_model(name, WORKSPACE)
    job = _submit("forecast_update", f"update forecast data: {name}", work)
    return _json(job.view())


@app.get("/api/jurisdictions")
def jurisdictions() -> Response:
    return _json(jurisdiction_data_tree())


@app.get("/api/plot-types")
def plot_types() -> Response:
    return _json({"plot_types": [{"name": name, "description": spec.description, "owner_kind": spec.owner_kind,
                                  "title": spec.title, "question": spec.question}
                                 for name, spec in PLOT_TYPES.items()],
                  "questions": list(QUESTIONS)})


@app.get("/api/plots")
def plots_list(plot_type: str | None = None, run_id: str | None = None) -> Response:
    with _store() as store:
        return _json({"plots": store.list_plots(plot_type, run_id)})


@app.get("/api/plots/{plot_id}.png")
def plots_png(plot_id: int) -> FileResponse:
    cached = cached_plot(WORKSPACE.plot_cache_dir, plot_id)  # marks it as just used
    if cached is None:
        with _store() as store:
            cached = render_plot(store, plot_id, WORKSPACE.plot_cache_dir)
        prune(WORKSPACE.plot_cache_dir)  # the new image is the most recent: never the one trimmed
    return FileResponse(cached, media_type="image/png")


class _NoCacheStatic(StaticFiles):
    """The GUI's files, always revalidated (an edited module is never served stale from the browser cache)."""

    def file_response(self, *args: Any, **kwargs: Any) -> Response:
        response = super().file_response(*args, **kwargs)
        response.headers["Cache-Control"] = "no-cache"
        return response


app.mount("/gui", _NoCacheStatic(directory=GUI_DIR), name="gui")


@app.get("/")
def gui() -> FileResponse:
    return FileResponse(GUI_DIR / "index.html", media_type="text/html", headers={"Cache-Control": "no-cache"})


@app.get("/favicon.ico", include_in_schema=False)
def favicon() -> FileResponse:
    """Browsers ask for /favicon.ico on pages that name no icon (e.g. /docs, a plot PNG): the GUI's icon."""
    return FileResponse(GUI_DIR / "favicon.svg", media_type="image/svg+xml")
