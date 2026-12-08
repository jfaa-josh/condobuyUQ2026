"""Run-level outputs (deck section 13, `run`), written once after every scenario has run, into the run database
(store.RunHandle; nothing goes to files any more):

- the SUMMARY across scenarios (summary_table -> stage result "summary" of case run:run, plus plot data
  "run_summary", results.save_run_summary): every buy scenario side by side, P(buy beats rent) with and without
  the special-assessment overlay, ΔW's band, expected W_buy / W_rent, who holds the difference fund at the
  sale, and the biggest source of ΔW's uncertainty;
- the RUN MANIFEST (finish_run -> the run's row: status + manifest JSON): when the run happened, the code's git
  commit (and whether the working tree had uncommitted changes), the deck's source and SHA-256 fingerprint (the
  deck itself is the run's inputs snapshot), the run settings used, how current each forecast model's data is
  (with each raw file's SHA-256), the models and plot data the run saved, and every warning and note raised.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
from datetime import datetime
from typing import Any

import pandas as pd

from condobuyuq2026.context import RunContext
from condobuyuq2026.financing import LOAN_PRODUCT_NAMES, LOAN_TYPE_NAMES, dscr_flags
from condobuyuq2026.freshness import FORECAST_MODEL_BUILD_SCRIPTS, expected_latest_month, latest_data_month
from condobuyuq2026.input_deck import (
    get_build_horizon_months,
    get_outer_band,
    get_report_quantiles,
    get_solver_settings,
    get_warning_thresholds,
)
from condobuyuq2026.paths import REPO_ROOT
from condobuyuq2026.results import scenario_label

SWEPT_FIELDS = ("closing_date", "horizon_months", "residency_state", "purchase_price", "gift_or_loan_repaid_at_sale",
                "rental_manager", "personal_use_plan")


def _loan_words(financing: dict[str, Any]) -> str:
    """e.g. "investment loan · fixed-rate · 7.25%"."""
    return (f"{LOAN_TYPE_NAMES[financing['loan_occupancy_class']]} loan · "
            f"{LOAN_PRODUCT_NAMES[financing.get('loan_product', 'fixed')]} · {round(financing['mortgage_rate'] * 100, 3):g}%")


def summary_table(run: dict[str, Any], ctx: RunContext) -> pd.DataFrame:
    """One row per buy scenario (pipeline.run.run_cases' result): its label (results.scenario_label), the swept
    values, its reference case, and the ΔW headline numbers (see the module docstring)."""
    rows = []
    for scenario in run["scenarios"]:
        dw = scenario["delta_w"]
        lo_label, hi_label = (f"p{round(q * 100):02d}" for q in dw["ci"])
        breakdown = sorted(dw["variance_breakdown"].items(), key=lambda kv: -kv[1])
        overlay = dw["overlay"]
        rows.append({
            "scenario": scenario_label(scenario),
            "comparison": scenario["comparison"],
            **{field: scenario[field] for field in SWEPT_FIELDS},
            "reference_id": scenario["reference_id"],
            # The loan this comparison gets (classification + financing): type, product and rate, in words.
            "loan": _loan_words(scenario["financing"]),
            # The property state's statutory-residency test says this tax home is doubtful under this plan (taxes.py).
            "residency_doubtful": bool(scenario["taxes"].get("residency_at_risk", False)),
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


def collect_warnings(run: dict[str, Any], stale_forecasts: list[str], rental_prior_results: dict[str, Any],
                     carrying_cost_prior_results: dict[str, Any], ctx: RunContext, forecast_checks: dict[str, Any] | None = None) -> list[dict[str, str]]:
    """Every warning / note the run raised, as {"where", "message"} (the same ones the CLI prints)."""
    warnings: list[dict[str, str]] = []
    if stale_forecasts:
        warnings.append({"where": "forecast_models", "message": f"out of date, not updated: {', '.join(stale_forecasts)} "
                         "(newer data should be out; update it under Forecast models on the Inputs page, or turn on automatic updates in Settings)"})
    for name, check in (forecast_checks or {}).items():
        warnings += [{"where": f"forecast_models.{name} (distribution check)", "message": m} for m in check["warnings"]]
    for message in rental_prior_results.get("occupancy", {}).get("warnings", []):
        warnings.append({"where": "rental_operations priors", "message": message})
    for message in carrying_cost_prior_results.get("utilities", {}).get("utilities_report", {}).get("warnings", []):
        warnings.append({"where": "utilities prior", "message": message})
    threshold = get_warning_thresholds(ctx.deck)["special_assessment_tail"]
    for scenario in run["scenarios"]:
        where = scenario_label(scenario)
        special = scenario["carrying_costs"]["special_assessment"]
        if special["enabled"] and special["folded_tail_probability"] > threshold:
            warnings.append({"where": where, "message": (
                f"special_assessment P(more than k_max={special['k_max']})={special['folded_tail_probability']:.1%} "
                f"> {threshold:.1%}: raise carrying_costs.special_assessment.k_max")})
        warnings += [{"where": where, "message": flag} for flag in scenario["financing"].get("flags", [])]
        warnings += [{"where": where, "message": flag} for flag in dscr_flags(scenario, ctx)]
        warnings += [{"where": where, "message": flag} for flag in scenario["taxes"]["flags"]]
        warnings += [{"where": where, "message": flag} for flag in scenario["delta_w"]["flags"]]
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


def run_manifest(run: dict[str, Any], ctx: RunContext, started: datetime,
                 warnings: list[dict[str, str]]) -> dict[str, Any]:
    """The run manifest (see the module docstring), as a dict."""
    deck = ctx.deck
    handle = ctx.require_run()
    finished = datetime.now().astimezone()
    status = _git("status", "--porcelain")
    forecast_data = {}
    for name in FORECAST_MODEL_BUILD_SCRIPTS:
        model_name = deck["forecast_models"][name]["model_name"]
        latest, expected = latest_data_month(model_name, ctx.workspace), expected_latest_month(name)
        raw = ctx.workspace.raw_csv_path(model_name)
        forecast_data[name] = {
            "model_name": model_name,
            "latest_data_month": f"{latest[0]}-{latest[1]:02d}",
            "expected_by_now": f"{expected[0]}-{expected[1]:02d}",
            "stale": latest < expected,
            "raw_data_sha256": hashlib.sha256(raw.read_bytes()).hexdigest(),
        }
    return {
        "run_id": handle.run_id,
        "run_started": started.isoformat(timespec="seconds"),
        "run_finished": finished.isoformat(timespec="seconds"),
        "duration_seconds": round((finished - started).total_seconds(), 1),
        "code": {"git_commit": _git("rev-parse", "HEAD"),
                 "uncommitted_changes": None if status is None else bool(status)},
        "deck": _deck_record(ctx),
        "session": {"session_id": ctx.session[0], "revision": ctx.session[1]} if ctx.session else None,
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
        "models": handle.model_names(),
        "plot_count": handle.plot_count(),
        "warnings": warnings,
    }


def finish_run(run: dict[str, Any], ctx: RunContext, started: datetime,
               warnings: list[dict[str, str]]) -> dict[str, Any]:
    """Marks the run completed in the run database, with its manifest (run_manifest). Returns the manifest."""
    manifest = run_manifest(run, ctx, started, warnings)
    ctx.require_run().finish("completed", json.dumps(manifest, default=str))
    return manifest
