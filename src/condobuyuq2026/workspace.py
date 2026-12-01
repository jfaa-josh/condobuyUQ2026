"""The workspace: ONE root folder holding everything the code produces or the user saves, never tracked in git
(user's git policy, 2026-11-30: track code, functionality and settings only).

    <root>/inputs/files/     user-supplied input files the deck names (e.g. the assessor's market-value history and
                             the temperature normals); they become session attachments once the inputs store exists
    <root>/data/raw/         API-scraped raw data (run/manual/build_*.py)
    <root>/models/           the founding forecast fits (<model_name>/fit.json, run/manual/build_*.py), which every
                             run copies into its own model snapshot
    <root>/condobuy.sqlite   the run database (store.Store): every run's inputs snapshot, models, results and plot
                             data -- plots are drawn on demand, never during a run
    <root>/cache/plots/      plots drawn on demand (plotting.registry.render_plot); disposable, trimmed automatically
                             (plotting.cache: least recently viewed out first, under a size cap and an expiry)

The root is configurable (a Docker volume later, a temporary folder for tests): `Workspace.default()` reads the
CONDOBUY_WORKSPACE environment variable and falls back to `<repo>/workspace`. Code never builds these paths itself;
it asks the workspace it was handed (see context.RunContext).
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from condobuyuq2026.paths import REPO_ROOT

WORKSPACE_ENV_VAR = "CONDOBUY_WORKSPACE"


@dataclass(frozen=True)
class Workspace:
    """Where produced and saved files live. Directories are created on demand by the helpers that write."""

    root: Path

    @classmethod
    def default(cls) -> Workspace:
        """$CONDOBUY_WORKSPACE if set, else <repo>/workspace."""
        configured = os.environ.get(WORKSPACE_ENV_VAR)
        return cls(Path(configured).resolve() if configured else REPO_ROOT / "workspace")

    @property
    def input_files_dir(self) -> Path:
        return self.root / "inputs" / "files"

    @property
    def raw_data_dir(self) -> Path:
        return self.root / "data" / "raw"

    @property
    def models_dir(self) -> Path:
        return self.root / "models"

    @property
    def db_path(self) -> Path:
        """The run database (store.Store): everything runs produce -- results, model snapshots, plot data."""
        return self.root / "condobuy.sqlite"

    @property
    def plot_cache_dir(self) -> Path:
        """Where plots drawn on demand from the database are written (plotting.registry.render_plot); disposable,
        managed by plotting.cache."""
        return self.root / "cache" / "plots"

    def input_file(self, filename: str) -> Path:
        """A user-supplied input file the deck names; raises clearly if it isn't there."""
        path = self.input_files_dir / filename
        if not path.exists():
            raise FileNotFoundError(f"input file {filename!r} not found: expected {path}")
        return path

    def raw_csv_path(self, model_name: str) -> Path:
        """<root>/data/raw/<model_name>.csv -- one forecast model's raw API data."""
        return self.raw_data_dir / f"{model_name}.csv"

    def model_dir(self, model_name: str) -> Path:
        """<root>/models/<model_name> -- one founding model's files (fit.json, written by its run/manual script)."""
        return self.models_dir / model_name

    def model_fit_path(self, model_name: str) -> Path:
        """<root>/models/<model_name>/fit.json (parent created, so writers can open it directly)."""
        path = self.model_dir(model_name) / "fit.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        return path

    def model_plots_dir(self, model_name: str) -> Path:
        """<root>/models/<model_name>/plots (created)."""
        path = self.model_dir(model_name) / "plots"
        path.mkdir(parents=True, exist_ok=True)
        return path

    def relative(self, path: Path) -> str:
        """A path for reports and the manifest: relative to the workspace root when inside it."""
        try:
            return path.resolve().relative_to(self.root.resolve()).as_posix()
        except ValueError:
            return path.as_posix()
