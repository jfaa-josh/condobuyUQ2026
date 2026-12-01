"""The local API server (FastAPI): what the GUI talks to. Start it with `uv run python run/serve.py` (binds to
127.0.0.1 only), then open http://127.0.0.1:8000/ for the GUI. Every endpoint is under /api; the interactive docs are
at /docs.

  GET    /api/health
  GET    /api/deck-defaults                       input_deck.yaml as session inputs (the GUI's starting values)
  POST   /api/validate              {inputs}      every validation error a run would raise, with its field path
  GET    /api/sessions                            saved sessions (latest revision of each)
  POST   /api/sessions              {name, inputs, session_id?, note?, files?, files_from_session?, files_from_revision?}
                                                  saves a NEW session, or a new REVISION of session_id; input files
                                                  (base64) default to files_from's (else session_id's latest), then
                                                  the workspace's
  GET    /api/sessions/{id}?revision=             one revision: inputs + input file names + the session's revisions
  DELETE /api/sessions/{id}?revision=             one revision, or the whole session
  GET    /api/sessions/{id}/export?revision=      a self-contained JSON document (backup / hand-off)
  POST   /api/sessions/import       {document}    an exported document, saved as a new session
  POST   /api/sessions/import-deck                input_deck.yaml (+ its input files) as a new session
  POST   /api/runs                  {session_id, revision?}       starts a run (background job); 422 + every
                                                  problem (pipeline.run.preflight) if it can't run
  GET    /api/runs                                every run in the database
  GET    /api/runs/{run_id}                       one run: status, manifest, cases
  GET    /api/runs/{run_id}/summary               the summary across scenarios (rows)
  GET    /api/runs/{run_id}/results/{kind}/{key}/{stage}   one stage result (tagged JSON, serialization.encode)
  POST   /api/runs/{run_id}/rerun   {stage, case_key?, case_kind?}  re-runs ONE stage from that run (background job)
  GET    /api/jobs                                this server's jobs, newest first (no logs)
  GET    /api/jobs/{job_id}                       a background job: status, run_id when done, its log so far
  GET    /api/stages                              every pipeline stage (for the GUI's developer re-run)
  GET    /api/forecast-fits                       the founding forecast fits in the workspace (section 2's picker)
  GET    /api/jurisdictions                       the tax-law data files as one tree (the GUI's tax previews)
  GET    /api/plot-types                          every plot type the code can draw (plotting.registry.PLOT_TYPES)
  GET    /api/plots?plot_type=&run_id=            the plot data available (what the visualization page lists)
  GET    /api/plots/{plot_id}.png                 a plot, drawn on demand from its saved data (then cached)
  GET    /                                        the GUI (gui/index.html; its modules and styles under /gui/)

Runs execute one at a time in a background thread (a run prints its developer log, which the job captures); request
handlers never print. The GUI is served by this server, so it is same-origin: no cross-origin access is allowed
(no CORS middleware).
"""

from __future__ import annotations

import base64
import contextlib
import io
import json
import math
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

import yaml
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from condobuyuq2026.context import RunContext
from condobuyuq2026.input_deck import DECK_PATH
from condobuyuq2026.jurisdictions import jurisdiction_data_tree
from condobuyuq2026.paths import REPO_ROOT
from condobuyuq2026.pipeline.run import execute_run, preflight, rerun_stage
from condobuyuq2026.pipeline.stages import BUILD_STAGES, case_stages, ordered
from condobuyuq2026.plotting.registry import PLOT_TYPES, render_plot
from condobuyuq2026.serialization import encode
from condobuyuq2026.sessions import (
    delete_session,
    export_session,
    from_deck,
    import_deck_file,
    import_session,
    input_file_names,
    list_revisions,
    list_sessions,
    load_session,
    save_session,
    validate,
)
from condobuyuq2026.store import Store
from condobuyuq2026.workspace import Workspace

GUI_DIR = REPO_ROOT / "gui"
WORKSPACE = Workspace.default()

app = FastAPI(title="condobuyUQ2026", description="Local API for the condobuyUQ2026 GUI.")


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
def _store():
    store = Store(WORKSPACE)
    try:
        yield store
    except KeyError as error:
        raise HTTPException(404, str(error).strip("'\"")) from error
    except ValueError as error:
        raise HTTPException(422, str(error)) from error
    finally:
        store.close()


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


class ImportBody(BaseModel):
    document: dict[str, Any]
    name: str | None = None


class RunBody(BaseModel):
    session_id: str
    revision: int | None = None


class RerunBody(BaseModel):
    stage: str
    case_key: str | None = None
    case_kind: str = "buy"


# ---------------------------------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------------------------------


@app.get("/api/health")
def health() -> Response:
    return _json({"status": "ok", "workspace": WORKSPACE.root.as_posix()})


@app.get("/api/deck-defaults")
def deck_defaults() -> Response:
    with DECK_PATH.open("r", encoding="utf-8") as handle:
        return _json({"inputs": from_deck(yaml.safe_load(handle))})


@app.post("/api/validate")
def validate_inputs(body: InputsBody) -> Response:
    return _json({"errors": validate(body.inputs)})


@app.get("/api/sessions")
def sessions_list() -> Response:
    with _store() as store:
        return _json({"sessions": list_sessions(store)})


@app.post("/api/sessions")
def sessions_save(body: SaveSessionBody) -> Response:
    with _store() as store:
        files = {name: base64.b64decode(content) for name, content in (body.files or {}).items()}
        source = body.files_from_session or body.session_id
        if source is not None:  # inherit unchanged input files from the revision the inputs came from
            revision = body.files_from_revision if body.files_from_session else None
            previous = load_session(store, source, revision)["files"]
            files = {**previous, **files}
        for name in input_file_names(body.inputs):
            if name not in files and (WORKSPACE.input_files_dir / name).exists():
                files[name] = (WORKSPACE.input_files_dir / name).read_bytes()
        return _json(save_session(store, body.name, body.inputs, files, body.session_id, body.note))


@app.get("/api/sessions/{session_id}")
def sessions_get(session_id: str, revision: int | None = None) -> Response:
    with _store() as store:
        session = load_session(store, session_id, revision)
        return _json({**{k: v for k, v in session.items() if k != "files"}, "files": sorted(session["files"]),
                      "revisions": list_revisions(store, session_id)})


@app.delete("/api/sessions/{session_id}")
def sessions_delete(session_id: str, revision: int | None = None) -> Response:
    with _store() as store:
        removed = delete_session(store, session_id, revision)
        if not removed:
            raise HTTPException(404, f"no session {session_id!r}" + (f" revision {revision}" if revision else ""))
        return _json({"deleted_revisions": removed})


@app.get("/api/sessions/{session_id}/export")
def sessions_export(session_id: str, revision: int | None = None) -> Response:
    with _store() as store:
        return _json(export_session(store, session_id, revision))


@app.post("/api/sessions/import")
def sessions_import(body: ImportBody) -> Response:
    with _store() as store:
        return _json(import_session(store, body.document, body.name))


@app.post("/api/sessions/import-deck")
def sessions_import_deck() -> Response:
    with _store() as store:
        return _json(import_deck_file(store, WORKSPACE, name="Default (from input_deck.yaml)"))


@app.post("/api/runs")
def runs_start(body: RunBody) -> Response:
    with _store() as store:
        session = load_session(store, body.session_id, body.revision)
    ctx = RunContext.from_session(session, WORKSPACE)
    problems = preflight(ctx)
    if problems:
        raise HTTPException(422, {"message": f"the session can't run yet ({len(problems)} problem"
                                  f"{'' if len(problems) == 1 else 's'})", "errors": problems})

    def work() -> str:
        manifest = execute_run(ctx)
        return str(manifest["run_id"])
    job = _submit("run", f"{body.session_id}@{session['revision']}", work)
    return _json(job.view())


@app.get("/api/runs")
def runs_list() -> Response:
    with _store() as store:
        return _json({"runs": store.list_runs()})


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
    return _json({"stages": [{"name": s.name, "scope": "build", "case_kind": None, "description": s.description}
                             for s in ordered(BUILD_STAGES)]
                  + [{"name": s.name, "scope": "case", "case_kind": kind, "description": s.description}
                     for kind in ("rent", "buy") for s in case_stages(kind)]})


@app.get("/api/jobs/{job_id}")
def jobs_get(job_id: str) -> Response:
    job = _JOBS.get(job_id)
    if job is None:
        raise HTTPException(404, f"no job {job_id!r}")
    return _json(job.view())


@app.get("/api/forecast-fits")
def forecast_fits() -> Response:
    """The founding forecast fits in the workspace (workspace/models/<model_name>/fit.json, built by the run/manual
    scripts): what forecast_models.<name>.model_name can name."""
    models = WORKSPACE.models_dir
    names = sorted(p.parent.name for p in models.glob("*/fit.json")) if models.exists() else []
    return _json({"fits": names})


@app.get("/api/jurisdictions")
def jurisdictions() -> Response:
    return _json(jurisdiction_data_tree())


@app.get("/api/plot-types")
def plot_types() -> Response:
    return _json({"plot_types": [{"name": name, "description": spec.description, "owner_kind": spec.owner_kind}
                                 for name, spec in PLOT_TYPES.items()]})


@app.get("/api/plots")
def plots_list(plot_type: str | None = None, run_id: str | None = None) -> Response:
    with _store() as store:
        return _json({"plots": store.list_plots(plot_type, run_id)})


@app.get("/api/plots/{plot_id}.png")
def plots_png(plot_id: int) -> FileResponse:
    cached = next(WORKSPACE.plot_cache_dir.glob(f"{plot_id}_*.png"), None) if WORKSPACE.plot_cache_dir.exists() else None
    if cached is None:
        with _store() as store:
            cached = render_plot(store, plot_id, WORKSPACE.plot_cache_dir)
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
