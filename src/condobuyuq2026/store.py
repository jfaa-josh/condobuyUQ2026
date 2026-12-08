"""The run database: ONE SQLite file in the workspace (<workspace>/condobuy.sqlite) holding everything a run
produces, instead of result folders and image files (user, 2026-11-30: plots are drawn on demand from saved data).

Tables (see SCHEMA):
  runs           one row per run: id, kind (scenario_run | model_build | stage_run), label, times, status, the inputs
                 snapshot (the deck as JSON -- enough to rerun it exactly), the manifest (code version, settings,
                 data dates, warnings, counts)
  models         every fitted model a run used or built, by name (a per-run snapshot: models are small)
  cases          the run's buy scenarios and rent cases (kind buy | rent, key = their readable label, fields)
  stage_results  each stage's result for a case (or the run itself: case kind "run"), exact and compressed
  sessions       the inputs store (sessions.py): the kept revisions of every session (inputs in the GUI's shape)
  session_files  the input files each session revision names
  plots          plot data: one row per plot a run COULD draw -- plot type (see plotting.registry), owner (what it
                 belongs to: "model:<name>", "buy:<label>", "rent:<label>", "run"), title, the draw function's
                 arguments. A plot is drawn on demand (plotting.registry.render_plot); runs draw nothing.

Deleting: `Store.delete_runs` removes runs with everything saved under them (sessions.delete_session removes
sessions); `Store.compact` then gives the freed space back to the disk (SQLite keeps it in the file otherwise).
Runs never refer to each other's rows -- a stage re-run copies what it used -- so deleting one never breaks another.

Models are stored as PLAIN JSON (serialization.pack_json), exactly what fit.json files used to hold, so stages
that read them back get the same values. Everything else uses serialization.pack (exact, type-preserving).
"""

from __future__ import annotations

import secrets
import sqlite3
from collections.abc import Iterable
from datetime import UTC, datetime
from typing import Any

from condobuyuq2026.serialization import pack, pack_json, unpack, unpack_json
from condobuyuq2026.workspace import Workspace

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    run_id TEXT PRIMARY KEY, kind TEXT NOT NULL, label TEXT, started TEXT NOT NULL, finished TEXT,
    status TEXT NOT NULL, inputs_json TEXT, manifest_json TEXT
);
CREATE TABLE IF NOT EXISTS models (
    run_id TEXT NOT NULL, name TEXT NOT NULL, payload BLOB NOT NULL, PRIMARY KEY (run_id, name)
);
CREATE TABLE IF NOT EXISTS cases (
    run_id TEXT NOT NULL, case_kind TEXT NOT NULL, case_key TEXT NOT NULL, fields BLOB NOT NULL,
    PRIMARY KEY (run_id, case_kind, case_key)
);
CREATE TABLE IF NOT EXISTS stage_results (
    run_id TEXT NOT NULL, case_kind TEXT NOT NULL, case_key TEXT NOT NULL, stage TEXT NOT NULL,
    payload BLOB NOT NULL, PRIMARY KEY (run_id, case_kind, case_key, stage)
);
CREATE TABLE IF NOT EXISTS plots (
    plot_id INTEGER PRIMARY KEY AUTOINCREMENT, run_id TEXT NOT NULL, plot_type TEXT NOT NULL,
    owner TEXT NOT NULL, title TEXT, payload BLOB NOT NULL
);
CREATE TABLE IF NOT EXISTS sessions (
    session_id TEXT NOT NULL, revision INTEGER NOT NULL, name TEXT NOT NULL, saved TEXT NOT NULL,
    format_version INTEGER NOT NULL, inputs_json TEXT NOT NULL, note TEXT, PRIMARY KEY (session_id, revision)
);
CREATE TABLE IF NOT EXISTS session_files (
    session_id TEXT NOT NULL, revision INTEGER NOT NULL, filename TEXT NOT NULL, content BLOB NOT NULL,
    PRIMARY KEY (session_id, revision, filename)
);
CREATE INDEX IF NOT EXISTS plots_by_type ON plots (plot_type, run_id);
CREATE INDEX IF NOT EXISTS plots_by_run ON plots (run_id, owner);
"""


def _now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


class Store:
    """The workspace's run database. Use as a context manager (closes the connection)."""

    def __init__(self, workspace: Workspace) -> None:
        workspace.root.mkdir(parents=True, exist_ok=True)
        self.path = workspace.db_path
        # timeout: wait up to 30 s for another connection's write (the server reads while a run writes)
        self.conn = sqlite3.connect(self.path, timeout=30)
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.executescript(SCHEMA)
        self._migrate()

    def _migrate(self) -> None:
        """Adds columns introduced after a database was created (SQLite's CREATE IF NOT EXISTS won't)."""
        columns = {row[1] for row in self.conn.execute("PRAGMA table_info(runs)")}
        with self.conn:
            for column, kind in (("session_id", "TEXT"), ("session_revision", "INTEGER")):
                if column not in columns:
                    self.conn.execute(f"ALTER TABLE runs ADD COLUMN {column} {kind}")

    def __enter__(self) -> Store:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def close(self) -> None:
        self.conn.close()

    def start_run(self, kind: str, label: str | None = None, inputs_json: str | None = None,
                  session_id: str | None = None, session_revision: int | None = None) -> RunHandle:
        """A new run (status "running"); its id is the UTC start time plus a short random suffix. session_id /
        session_revision record which saved session (sessions.py) the inputs came from, if any."""
        run_id = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ") + "-" + secrets.token_hex(2)
        with self.conn:
            self.conn.execute(
                "INSERT INTO runs (run_id, kind, label, started, status, inputs_json, session_id, session_revision) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (run_id, kind, label, _now(), "running", inputs_json, session_id, session_revision),
            )
        return RunHandle(self, run_id)

    def run(self, run_id: str) -> RunHandle:
        """A handle on an existing run (to read it back)."""
        if self.conn.execute("SELECT 1 FROM runs WHERE run_id = ?", (run_id,)).fetchone() is None:
            raise KeyError(f"no run {run_id!r} in {self.path}")
        return RunHandle(self, run_id)

    def run_inputs_json(self, run_id: str) -> str:
        """The run's inputs snapshot (the deck, as JSON)."""
        row = self.conn.execute("SELECT inputs_json FROM runs WHERE run_id = ?", (run_id,)).fetchone()
        if row is None or row[0] is None:
            raise KeyError(f"run {run_id!r} has no inputs snapshot")
        return str(row[0])

    def list_runs(self) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            "SELECT run_id, kind, label, started, finished, status, session_id, session_revision FROM runs "
            "ORDER BY started DESC").fetchall()
        keys = ("run_id", "kind", "label", "started", "finished", "status", "session_id", "session_revision")
        return [dict(zip(keys, row, strict=True)) for row in rows]

    def delete_runs(self, run_ids: Iterable[str]) -> list[int]:
        """Deletes runs and everything saved under them: models, cases, stage results, plot data. Other runs are
        untouched (a stage re-run holds its own copies of what it used, so it outlives the run it came from). Every
        id must exist (KeyError names the missing ones; nothing is deleted then). Returns the deleted plots' ids, so
        their cached images can go too (plot ids are never reused)."""
        ids = list(dict.fromkeys(run_ids))
        missing = [r for r in ids if self.conn.execute("SELECT 1 FROM runs WHERE run_id = ?", (r,)).fetchone() is None]
        if missing:
            raise KeyError(f"no run {', '.join(missing)} in the database")
        plot_ids: list[int] = []
        with self.conn:
            for run_id in ids:
                plot_ids += [row[0] for row in self.conn.execute("SELECT plot_id FROM plots WHERE run_id = ?", (run_id,))]
                for table in ("plots", "stage_results", "cases", "models", "runs"):
                    self.conn.execute(f"DELETE FROM {table} WHERE run_id = ?", (run_id,))
        return plot_ids

    def reclaimable(self) -> bool:
        """True if deleted rows left free space inside the file (what compact() gives back)."""
        return bool(self.conn.execute("PRAGMA freelist_count").fetchone()[0])

    def compact(self) -> bool:
        """Gives the space of deleted rows back to the disk (VACUUM, then a WAL checkpoint): about a second for a
        few tens of MB. Returns False, changing nothing, if another connection is writing (a run in progress): try
        again later (the server does at its next start)."""
        self.conn.execute("PRAGMA busy_timeout = 2000")  # don't stall behind a run's writes
        try:
            self.conn.execute("VACUUM")
            self.conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        except sqlite3.OperationalError:
            return False
        finally:
            self.conn.execute("PRAGMA busy_timeout = 30000")
        return True

    def size_bytes(self) -> int:
        """The database's size on disk (the file plus its write-ahead log)."""
        return sum(p.stat().st_size for p in (self.path, self.path.with_name(self.path.name + "-wal")) if p.exists())

    def list_plots(self, plot_type: str | None = None, run_id: str | None = None) -> list[dict[str, Any]]:
        """Plot data available (no payloads): what the visualization page offers for a plot type."""
        sql = "SELECT plot_id, run_id, plot_type, owner, title FROM plots WHERE 1=1"
        args: list[str] = []
        if plot_type is not None:
            sql, args = sql + " AND plot_type = ?", [*args, plot_type]
        if run_id is not None:
            sql, args = sql + " AND run_id = ?", [*args, run_id]
        rows = self.conn.execute(sql + " ORDER BY plot_id", args).fetchall()
        return [dict(zip(("plot_id", "run_id", "plot_type", "owner", "title"), row, strict=True)) for row in rows]

    def load_plot(self, plot_id: int) -> dict[str, Any]:
        row = self.conn.execute(
            "SELECT plot_id, run_id, plot_type, owner, title, payload FROM plots WHERE plot_id = ?", (plot_id,)
        ).fetchone()
        if row is None:
            raise KeyError(f"no plot {plot_id}")
        return {"plot_id": row[0], "run_id": row[1], "plot_type": row[2], "owner": row[3], "title": row[4],
                "payload": unpack(row[5])}


class RunHandle:
    """One run's view of the store: what builders and stages write to and read back from during (and after) a
    run. Every write commits immediately, so a crashed run keeps what it got to."""

    def __init__(self, store: Store, run_id: str, model_prefix: str = "") -> None:
        self.store = store
        self.run_id = run_id
        self.model_prefix = model_prefix

    def scoped(self, model_prefix: str) -> RunHandle:
        """The same run, with model names (and model-plot owners) under `model_prefix` -- how a run comparing several
        closing dates keeps each date's models apart (pipeline.run; e.g. "c2026-10/"). Reads fall back to the
        unprefixed name, so models every closing date shares (the forecast fits, derived latents) are found."""
        return RunHandle(self.store, self.run_id, model_prefix)

    @property
    def _conn(self) -> sqlite3.Connection:
        return self.store.conn

    # -- models (plain JSON, see the module docstring) --
    def save_model(self, name: str, payload: Any) -> None:
        with self._conn:
            self._conn.execute("INSERT OR REPLACE INTO models (run_id, name, payload) VALUES (?, ?, ?)",
                               (self.run_id, self.model_prefix + name, pack_json(payload)))

    def _model_row(self, name: str) -> Any:
        for candidate in dict.fromkeys((self.model_prefix + name, name)):
            row = self._conn.execute("SELECT payload FROM models WHERE run_id = ? AND name = ?",
                                     (self.run_id, candidate)).fetchone()
            if row is not None:
                return row
        return None

    def load_model(self, name: str) -> Any:
        row = self._model_row(name)
        if row is None:
            raise FileNotFoundError(f"model {self.model_prefix + name!r} isn't in run {self.run_id} -- its build step "
                                    "hasn't run yet")
        return unpack_json(row[0])

    def has_model(self, name: str) -> bool:
        return self._model_row(name) is not None

    def copy_models_from(self, run_id: str) -> int:
        """Copies every model of run `run_id` into this run (byte for byte). Returns how many."""
        with self._conn:
            cursor = self._conn.execute(
                "INSERT OR REPLACE INTO models (run_id, name, payload) SELECT ?, name, payload FROM models WHERE run_id = ?",
                (self.run_id, run_id))
        return cursor.rowcount

    def model_names(self) -> list[str]:
        return [r[0] for r in self._conn.execute("SELECT name FROM models WHERE run_id = ? ORDER BY name",
                                                  (self.run_id,))]

    # -- cases and stage results --
    def save_case(self, case_kind: str, case_key: str, fields: dict[str, Any]) -> None:
        with self._conn:
            self._conn.execute("INSERT OR REPLACE INTO cases (run_id, case_kind, case_key, fields) VALUES (?, ?, ?, ?)",
                               (self.run_id, case_kind, case_key, pack(fields)))

    def load_case(self, case_kind: str, case_key: str) -> dict[str, Any]:
        row = self._conn.execute("SELECT fields FROM cases WHERE run_id = ? AND case_kind = ? AND case_key = ?",
                                 (self.run_id, case_kind, case_key)).fetchone()
        if row is None:
            raise KeyError(f"no {case_kind} case {case_key!r} in run {self.run_id}")
        return dict(unpack(row[0]))

    def case_keys(self, case_kind: str) -> list[str]:
        return [r[0] for r in self._conn.execute(
            "SELECT case_key FROM cases WHERE run_id = ? AND case_kind = ? ORDER BY case_key", (self.run_id, case_kind))]

    def save_stage_result(self, case_kind: str, case_key: str, stage: str, result: Any,
                          exclude: tuple[str, ...] = ()) -> None:
        """Saves one stage's result for a case. `exclude` drops top-level keys of a dict result that are
        working internals or not serializable (see each caller)."""
        if exclude and isinstance(result, dict):
            result = {k: v for k, v in result.items() if k not in exclude}
        with self._conn:
            self._conn.execute(
                "INSERT OR REPLACE INTO stage_results (run_id, case_kind, case_key, stage, payload) VALUES (?, ?, ?, ?, ?)",
                (self.run_id, case_kind, case_key, stage, pack(result)),
            )

    def load_stage_result(self, case_kind: str, case_key: str, stage: str) -> Any:
        row = self._conn.execute(
            "SELECT payload FROM stage_results WHERE run_id = ? AND case_kind = ? AND case_key = ? AND stage = ?",
            (self.run_id, case_kind, case_key, stage)).fetchone()
        if row is None:
            raise KeyError(f"no {stage} result for {case_kind}:{case_key} in run {self.run_id}")
        return unpack(row[0])

    # -- plots --
    def save_plot(self, plot_type: str, owner: str, title: str, payload: dict[str, Any]) -> None:
        """Plot data: the registered draw function's keyword arguments (minus save_path). A model plot's owner
        ("model:<name>") gets the handle's model prefix, like the model itself."""
        if self.model_prefix and owner.startswith("model:"):
            owner = "model:" + self.model_prefix + owner[len("model:"):]
        with self._conn:
            self._conn.execute(
                "INSERT INTO plots (run_id, plot_type, owner, title, payload) VALUES (?, ?, ?, ?, ?)",
                (self.run_id, plot_type, owner, title, pack(payload)))

    def plot_count(self, owner: str | None = None) -> int:
        if owner is None:
            return self._conn.execute("SELECT COUNT(*) FROM plots WHERE run_id = ?", (self.run_id,)).fetchone()[0]
        return self._conn.execute("SELECT COUNT(*) FROM plots WHERE run_id = ? AND owner = ?",
                                  (self.run_id, owner)).fetchone()[0]

    # -- run bookkeeping --
    def finish(self, status: str, manifest_json: str | None = None) -> None:
        with self._conn:
            self._conn.execute("UPDATE runs SET finished = ?, status = ?, manifest_json = ? WHERE run_id = ?",
                               (_now(), status, manifest_json, self.run_id))
