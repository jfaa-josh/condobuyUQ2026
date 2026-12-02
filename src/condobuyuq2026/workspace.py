"""The workspace: ONE root folder holding everything the code produces or the user saves, never tracked in git
(user's git policy, 2026-11-30: track code, functionality and settings only).

    <root>/inputs/files/     user-supplied input files the deck names (e.g. the assessor's market-value history and
                             the temperature normals); they become session attachments once the inputs store exists
    <root>/data/raw/         API-scraped raw data (run/manual/build_*.py)
    <root>/data/forecast_updates.json   each forecast model's last update attempt (freshness.py)
    <root>/models/           the founding forecast fits (<model_name>/fit.json, run/manual/build_*.py), which every
                             run copies into its own model snapshot
    <root>/condobuy.sqlite   the run database (store.Store): every run's inputs snapshot, models, results and plot
                             data -- plots are drawn on demand, never during a run
    <root>/cache/plots/      plots drawn on demand (plotting.registry.render_plot); disposable, trimmed automatically
                             (plotting.cache: least recently viewed out first, under a size cap and an expiry)
    <root>/settings.json     the program settings (condobuyuq2026.settings): apply to every session, not saved in one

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

# The founding fits' names before 2026-12-02, when each carried the month its data ended. Updating a fit rewrites it
# in place, so that month went out of date; the names became stable (user, 2026-12-02) and the GUI shows the data's
# months instead. Old names still resolve (saved runs' inputs name them), and the server renames old files at start.
LEGACY_FIT_NAMES: dict[str, str] = {
    "bls_cpi_all_nsa_1984_1_2026_8": "bls_cpi_all_nsa",
    "fred_denver_homes_1987_1_2026_8": "fred_denver_homes",
    "yfinance_spx_1984_1_2026_9": "yfinance_spx",
}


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

    @property
    def forecast_update_log_path(self) -> Path:
        """When each forecast model was last updated and how it went (freshness.load_update_log)."""
        return self.raw_data_dir.parent / "forecast_updates.json"

    @property
    def settings_path(self) -> Path:
        """The program settings (condobuyuq2026.settings)."""
        return self.root / "settings.json"

    def input_file(self, filename: str) -> Path:
        """A user-supplied input file the deck names; raises clearly if it isn't there."""
        path = self.input_files_dir / filename
        if not path.exists():
            raise FileNotFoundError(f"input file {filename!r} not found: expected {path}")
        return path

    def raw_csv_path(self, model_name: str) -> Path:
        """<root>/data/raw/<model_name>.csv -- one forecast model's raw API data (see _fit_path for old names)."""
        return self._fit_path(self.raw_data_dir, model_name, ".csv")

    def model_dir(self, model_name: str) -> Path:
        """<root>/models/<model_name> -- one founding model's files (fit.json, written by its run/manual script; see
        _fit_path for old names)."""
        return self._fit_path(self.models_dir, model_name, "")

    @staticmethod
    def _fit_path(folder: Path, model_name: str, suffix: str) -> Path:
        """folder/<model_name><suffix>, unless that doesn't exist but the same fit does under its other name
        (LEGACY_FIT_NAMES, either way round: a saved run naming an old dated fit after the rename, or a workspace
        not yet renamed when the inputs name the stable fit) -- then that one."""
        path = folder / f"{model_name}{suffix}"
        if path.exists():
            return path
        aliases = [LEGACY_FIT_NAMES[model_name]] if model_name in LEGACY_FIT_NAMES else [
            old for old, new in LEGACY_FIT_NAMES.items() if new == model_name]
        return next((folder / f"{a}{suffix}" for a in aliases if (folder / f"{a}{suffix}").exists()), path)

    def migrate_legacy_fit_names(self) -> list[str]:
        """Renames founding-fit files saved under a legacy name (LEGACY_FIT_NAMES) to the stable name, unless a file
        under the stable name already exists. Returns the old names renamed."""
        renamed = []
        for old, new in LEGACY_FIT_NAMES.items():
            moves = [(self.models_dir / old, self.models_dir / new),
                     (self.raw_data_dir / f"{old}.csv", self.raw_data_dir / f"{new}.csv")]
            moved = False
            for source, target in moves:
                if source.exists() and not target.exists():
                    source.rename(target)
                    moved = True
            if moved:
                renamed.append(old)
        return renamed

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
