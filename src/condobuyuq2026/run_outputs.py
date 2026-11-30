"""Run-level outputs (deck section 13, `run`), written once after every scenario has run:

- the SUMMARY across scenarios (summary_table -> workspace/results/summary.csv; results.save_run_summary_plot ->
  workspace/results/summary.png): every buy scenario side by side, P(buy beats rent) with and without the
  special-assessment overlay, ΔW's band, expected W_buy / W_rent, who holds the difference fund at the
  sale, and the biggest source of ΔW's uncertainty;
- STALE RESULT FOLDERS (find_stale_results_folders): folders under workspace/results/ this run did NOT write (scenarios
  since removed from the sweeps). Reported only, never deleted (user, 2026-11-25). Automated results-storage
  management may come later (see the deck's run header);
- the RUN MANIFEST (write_run_manifest -> workspace/results/run_info.json): what produced the results now in workspace/results/ --
  when the run happened, the code's git commit (and whether the working tree had uncommitted changes), the
  deck's SHA-256 fingerprint, the run settings used, how current each forecast model's data is, every
  warning and note raised, and the folders written / found stale. The GUI will read it once it's wired.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
from datetime import datetime
from pathlib import Path
from typing import Any

import pandas as pd

from condobuyuq2026.context import RunContext
from condobuyuq2026.freshness import FORECAST_MODEL_BUILD_SCRIPTS, expected_latest_month, latest_data_month
from condobuyuq2026.input_deck import (
    get_build_horizon_months,
    get_outer_band,
    get_report_quantiles,
    get_solver_settings,
    get_warning_thresholds,
)
from condobuyuq2026.paths import REPO_ROOT
from condobuyuq2026.results import reference_results_dir, scenario_results_dir

RUN_ROOT_FILES = ("summary.csv", "summary.png", "run_info.json")
SWEPT_FIELDS = ("alternative", "horizon_years", "residency_state", "purchase_price", "family_loan_repaid_at_sale",
                "rental_manager", "personal_use_plan")


def scenario_folder(scenario: dict[str, Any], ctx: RunContext) -> Path:
    """workspace/results/<scenario>/ (the parent of scenario_results_dir's carrying_costs/ subfolder)."""
    return scenario_results_dir(scenario, ctx).parent


def summary_table(run: dict[str, Any], ctx: RunContext) -> pd.DataFrame:
    """One row per buy scenario (runner.run_scenarios' result): the swept values, its results folder and
    reference case, and the ΔW headline numbers (see the module docstring)."""
    rows = []
    for scenario in run["scenarios"]:
        dw = scenario["delta_w"]
        lo_label, hi_label = (f"p{round(q * 100):02d}" for q in dw["ci"])
        breakdown = sorted(dw["variance_breakdown"].items(), key=lambda kv: -kv[1])
        overlay = dw["overlay"]
        rows.append({
            "folder": scenario_folder(scenario, ctx).name,
            **{field: scenario[field] for field in SWEPT_FIELDS},
            "reference_id": scenario["reference_id"],
            "p_buy_beats_rent": dw["p_buy_beats_rent"],
            "p_buy_beats_rent_with_special_assessments": overlay["p_buy_beats_rent"] if overlay["enabled"] else None,
            "delta_w_mean": dw["mean"],
            "delta_w_median": dw["bands"]["median"],
            f"delta_w_{lo_label}": dw["bands"]["lo"],
            f"delta_w_{hi_label}": dw["bands"]["hi"],
            "delta_w_sd": dw["sd"],
            "w_buy_expected": dw["components"]["w_buy"],
            "w_rent_expected": dw["components"]["w_rent"],
            "fund_holder_at_sale": {1: "rent", -1: "buy", 0: "none"}[dw["fund"]["final_holder"]],
            "top_variance_source": breakdown[0][0] if breakdown else None,
            "top_variance_share": breakdown[0][1] if breakdown else None,
        })
    return pd.DataFrame(rows)


def written_folders(run: dict[str, Any], ctx: RunContext) -> list[Path]:
    """Every workspace/results/ folder this run wrote: each buy scenario's and each reference case's."""
    folders = {scenario_folder(s, ctx) for s in run["scenarios"]}
    folders |= {reference_results_dir(rid, case, ctx) for rid, case in run["reference_cases"].items()}
    return sorted(folders)


def find_stale_results_folders(written: list[Path], ctx: RunContext) -> list[Path]:
    """Folders directly under workspace/results/ this run did NOT write. Reported, never deleted."""
    if not ctx.workspace.results_dir.exists():
        return []
    keep = {p.resolve() for p in written}
    return sorted(p for p in ctx.workspace.results_dir.iterdir() if p.is_dir() and p.resolve() not in keep)


def collect_warnings(run: dict[str, Any], stale_forecasts: list[str], rental_prior_results: dict[str, Any],
                     carrying_cost_prior_results: dict[str, Any], stale_folders: list[Path],
                     ctx: RunContext, forecast_checks: dict[str, Any] | None = None) -> list[dict[str, str]]:
    """Every warning / note the run raised, as {"where", "message"} (the same ones the CLI prints)."""
    warnings: list[dict[str, str]] = []
    if stale_forecasts:
        warnings.append({"where": "forecast_models", "message": f"stale, not refreshed: {', '.join(stale_forecasts)}"})
    for name, check in (forecast_checks or {}).items():
        warnings += [{"where": f"forecast_models.{name} (distribution check)", "message": m} for m in check["warnings"]]
    for message in rental_prior_results.get("occupancy", {}).get("warnings", []):
        warnings.append({"where": "rental_operations priors", "message": message})
    for message in carrying_cost_prior_results.get("utilities", {}).get("utilities_report", {}).get("warnings", []):
        warnings.append({"where": "utilities prior", "message": message})
    threshold = get_warning_thresholds(ctx.deck)["special_assessment_tail"]
    for scenario in run["scenarios"]:
        where = scenario_folder(scenario, ctx).name
        special = scenario["carrying_costs"]["special_assessment"]
        if special["enabled"] and special["folded_tail_probability"] > threshold:
            warnings.append({"where": where, "message": (
                f"special_assessment P(more than k_max={special['k_max']})={special['folded_tail_probability']:.1%} "
                f"> {threshold:.1%}: raise carrying_costs.special_assessment.k_max")})
        warnings += [{"where": where, "message": flag} for flag in scenario["taxes"]["flags"]]
        warnings += [{"where": where, "message": flag} for flag in scenario["delta_w"]["flags"]]
    if stale_folders:
        warnings.append({"where": "workspace/results/", "message": (
            f"{len(stale_folders)} folder(s) not written by this run (old scenarios?): "
            + ", ".join(p.name for p in stale_folders))})
    return warnings


def _git(*args: str) -> str | None:
    try:
        out = subprocess.run(["git", *args], cwd=REPO_ROOT, capture_output=True, text=True, timeout=20, check=True)
    except (OSError, subprocess.SubprocessError):
        return None
    return out.stdout.strip()


def _deck_record(ctx: RunContext) -> dict[str, str | None]:
    """Where the run's inputs came from and their fingerprint: the deck file's path (relative to the repo when
    inside it) and SHA-256 of its bytes, or -- for a deck built in memory -- None and the SHA-256 of its canonical
    JSON."""
    if ctx.deck_path is None:
        payload = json.dumps(ctx.deck, sort_keys=True, default=str).encode("utf-8")
        return {"path": None, "sha256": hashlib.sha256(payload).hexdigest()}
    path = ctx.deck_path.resolve()
    try:
        shown = path.relative_to(REPO_ROOT).as_posix()
    except ValueError:
        shown = path.as_posix()
    return {"path": shown, "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}


def write_run_manifest(run: dict[str, Any], ctx: RunContext, started: datetime, warnings: list[dict[str, str]],
                       written: list[Path], stale_folders: list[Path], outputs: dict[str, Path]) -> Path:
    """Writes <workspace>/results/run_info.json (see the module docstring) and returns its path."""
    deck = ctx.deck
    finished = datetime.now().astimezone()
    status = _git("status", "--porcelain")
    forecast_data = {}
    for name in FORECAST_MODEL_BUILD_SCRIPTS:
        model_name = deck["forecast_models"][name]["model_name"]
        latest, expected = latest_data_month(model_name, ctx.workspace), expected_latest_month(name)
        forecast_data[name] = {
            "model_name": model_name,
            "latest_data_month": f"{latest[0]}-{latest[1]:02d}",
            "expected_by_now": f"{expected[0]}-{expected[1]:02d}",
            "stale": latest < expected,
        }
    manifest = {
        "run_started": started.isoformat(timespec="seconds"),
        "run_finished": finished.isoformat(timespec="seconds"),
        "duration_seconds": round((finished - started).total_seconds(), 1),
        "code": {"git_commit": _git("rev-parse", "HEAD"),
                 "uncommitted_changes": None if status is None else bool(status)},
        "deck": _deck_record(ctx),
        "workspace": ctx.workspace.root.as_posix(),
        "run_settings": {
            "report_quantiles": get_report_quantiles(deck),
            "outer_band": list(get_outer_band(deck)),
            "solver": get_solver_settings(deck),
            "warning_thresholds": get_warning_thresholds(deck),
            "build_horizon_months": get_build_horizon_months(deck),
        },
        "forecast_data": forecast_data,
        "scenario_count": len(run["scenarios"]),
        "reference_case_count": len(run["reference_cases"]),
        "outputs": {key: ctx.workspace.relative(path) for key, path in outputs.items()},
        "folders_written": [ctx.workspace.relative(p) for p in written],
        "stale_folders": [ctx.workspace.relative(p) for p in stale_folders],
        "warnings": warnings,
    }
    path = ctx.workspace.results_dir / "run_info.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return path
