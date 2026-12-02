"""The program settings: choices that apply to every session and are NOT saved with one (a session's inputs are what a
run models; these are how the program behaves). Stored as JSON in the workspace (workspace.Workspace.settings_path),
edited on the GUI's Settings page (GET/PUT /api/settings).

    auto_update_forecasts   at the start of each run, download newer data for any founding forecast model whose data
                            is out of date and refit it (freshness.refresh_stale_forecast_models; live internet calls).
                            A failed download never stops the run: it carries on with the saved fit and warns.
"""

from __future__ import annotations

import json
from typing import Any

from condobuyuq2026.workspace import Workspace

DEFAULT_SETTINGS: dict[str, Any] = {"auto_update_forecasts": True}


def load_settings(workspace: Workspace) -> dict[str, Any]:
    """The settings: the defaults, overlaid with what's saved (unknown or mistyped saved values are ignored)."""
    settings = dict(DEFAULT_SETTINGS)
    try:
        saved = json.loads(workspace.settings_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return settings
    if isinstance(saved, dict):
        for key, default in DEFAULT_SETTINGS.items():
            if key in saved and type(saved[key]) is type(default):
                settings[key] = saved[key]
    return settings


def save_settings(workspace: Workspace, changes: dict[str, Any]) -> dict[str, Any]:
    """Applies `changes` (known keys only, each of its default's type; raises ValueError otherwise) and saves.
    Returns the settings."""
    for key, value in changes.items():
        if key not in DEFAULT_SETTINGS:
            raise ValueError(f"unknown setting {key!r}")
        if type(value) is not type(DEFAULT_SETTINGS[key]):
            raise ValueError(f"setting {key!r} must be a {type(DEFAULT_SETTINGS[key]).__name__}")
    settings = {**load_settings(workspace), **changes}
    workspace.root.mkdir(parents=True, exist_ok=True)
    workspace.settings_path.write_text(json.dumps(settings, indent=2) + "\n", encoding="utf-8", newline="\n")
    return settings
