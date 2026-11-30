"""Code-relative path constants: where the repo, the package and the tracked settings data live.

Everything the code PRODUCES or the user SAVES (fitted models, results, API data, input files) lives in the
workspace instead -- see workspace.Workspace, handed to code through context.RunContext. Nothing here may point
at produced or saved files.
"""

from __future__ import annotations

from pathlib import Path

PACKAGE_DIR = Path(__file__).resolve().parent
REPO_ROOT = PACKAGE_DIR.parents[1]
# Tracked settings data: the sourced tax-jurisdiction layers (federal/state/county/municipality YAML files).
TAX_JURISDICTIONS_DIR = PACKAGE_DIR / "jurisdictions" / "data"
