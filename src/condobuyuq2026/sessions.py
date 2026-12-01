"""The inputs store: SESSIONS -- a full set of inputs (and the input files they name) that can be saved, loaded, revised,
exported and run, like a saved document in any other program (user, 2026-11-30).

FORMAT. A session's inputs are stored in the GUI's shape (what the user edits): the deck's sections and fields with
the deck file's wrappers dropped -- a constant field is its plain value, a sweep is a plain list, derived-latent
weights sit directly under each latent, a forecast model is its model name, and compound blocks carry no `kind`
tag. `to_deck` converts that to the deck shape input_deck's validators read (and runs record as their inputs
snapshot); `from_deck` is the inverse (e.g. importing input_deck.yaml). Both are exact: from_deck(to_deck(x)) == x
for a GUI-shaped session and to_deck(from_deck(d)) == d for a deck.

VERSIONS. Every save is a new REVISION of the session (nothing is overwritten; load the latest or any revision).
Each revision records FORMAT_VERSION; MIGRATIONS upgrades older stored inputs when the format changes.

FILES. Input files the inputs name (carrying_costs.property_tax.market_value.validation_data_source,
carrying_costs.utilities.seasonal_data_source) are stored WITH each revision, so a session is self-contained;
export_session / import_session move one as a single JSON file (files base64-encoded) -- the user's backup, since
the workspace isn't in git.
"""

from __future__ import annotations

import base64
import copy
import json
import re
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Any

import yaml

from condobuyuq2026.input_deck import (
    DECK_PATH,
    get_acquisition_inputs,
    get_build_horizon_months,
    get_capital_markets_inputs,
    get_closing_date,
    get_derived_latents,
    get_exit_inputs,
    get_financing_inputs,
    get_forecast_model_name,
    get_hoa_dues_config,
    get_insurance_config,
    get_maintenance_config,
    get_market_value_config,
    get_outer_band,
    get_personal_use_inputs,
    get_personal_use_plans,
    get_property_tax_inputs,
    get_rent_reference_inputs,
    get_rental_managers,
    get_rental_operations_inputs,
    get_rental_operations_sources,
    get_report_quantiles,
    get_scenarios,
    get_solver_settings,
    get_special_assessment_config,
    get_tax_jurisdiction_selection,
    get_taxes_inputs,
    get_utilities_prior_config,
    get_warning_thresholds,
)
from condobuyuq2026.store import Store
from condobuyuq2026.workspace import Workspace

FORMAT_VERSION = 1
# Upgraders for stored inputs: {old format version: function(inputs) -> inputs at old version + 1}.
MIGRATIONS: dict[int, Callable[[dict[str, Any]], dict[str, Any]]] = {}

# The deck's wrapped fields ({kind: constant, value} / {kind: sweep, values}) -- every other node is stored as is.
SWEEP_FIELDS = (
    "scenario.alternatives", "scenario.horizon_years", "scenario.residency_state", "scenario.purchase_price",
    "scenario.family_loan_repaid_at_sale", "scenario.rental_manager", "scenario.personal_use_plan",
)
CONSTANT_FIELDS = (
    "scenario.reference", "scenario.property_state", "scenario.closing_month", "scenario.closing_year",
    "acquisition.purchase_closing_costs.fixed_fees", "acquisition.purchase_closing_costs.percent_of_price",
    "acquisition.percent_improved", "acquisition.personal_cash_at_closing", "acquisition.family_loan",
    "acquisition.initial_furnishing", "financing.mortgage_rate.primary_residence",
    "financing.mortgage_rate.second_home", "financing.mortgage_rate.investment",
    "financing.non_warrantable_premium", "financing.loan_term_years",
    "carrying_costs.property_tax.mill_levy.local", "carrying_costs.property_tax.mill_levy.school",
    "rental_operations.occupancy_adr_correlation", "rental_operations.adr_growth_latent",
    "personal_use.alternate_lodging_cost_by_month", "personal_use.alternate_lodging_growth_latent",
    "taxes.jurisdiction", "taxes.filing_status", "taxes.household_agi", "taxes.other_itemized_deductions",
    "taxes.other_salt_paid", "taxes.average_guest_stay_nights", "taxes.owner_materially_participates",
    "rent_reference.lease_cost_by_month", "rent_reference.lease_growth_latent",
    "capital_markets.initial_investment", "capital_markets.allocation", "capital_markets.cash_yield",
    "capital_markets.dividends.paying_fraction", "capital_markets.dividends.yield",
    "exit.selling_costs.fixed_fees", "exit.selling_costs.percent_of_price", "run.report_quantiles",
    "run.outer_band.lo", "run.outer_band.hi", "run.solver.exit_price_integration_points",
    "run.solver.delta_w_moment_grouping_months", "run.solver.cornish_fisher.z_range",
    "run.solver.cornish_fisher.grid_points", "run.solver.cornish_fisher.check_z",
    "run.warning_thresholds.special_assessment_tail", "run.warning_thresholds.forecast_band_coverage",
)
# Fixed `kind` tags of the deck's compound blocks (not stored in sessions).
BLOCK_KINDS = {
    "carrying_costs.hoa_dues_annual": "known_plus_growth",
    "carrying_costs.insurance_annual": "guess_plus_growth",
    "carrying_costs.maintenance_annual": "guess_plus_growth",
    "carrying_costs.property_tax.market_value": "market_value_schedule",
    "carrying_costs.special_assessment": "frequency_severity",
    "carrying_costs.utilities": "three_category",
}
# Deck-only discoverability stub ("SEE scenario.purchase_price"): {kind: sweep, values: null}.
STUB_FIELDS = ("acquisition.purchase_price",)
# The deck fields naming input files (stored with the session).
FILE_FIELDS = ("carrying_costs.property_tax.market_value.validation_data_source",
               "carrying_costs.utilities.seasonal_data_source")


def _get(node: dict[str, Any], path: str) -> Any:
    for part in path.split("."):
        if not isinstance(node, dict) or part not in node:
            return None
        node = node[part]
    return node


def _parent(node: dict[str, Any], path: str) -> tuple[dict[str, Any] | None, str]:
    *parents, last = path.split(".")
    for part in parents:
        if not isinstance(node, dict) or part not in node:
            return None, last
        node = node[part]
    return (node if isinstance(node, dict) else None), last


def wrapped_fields(deck: dict[str, Any]) -> dict[str, str]:
    """{dotted path: "constant" | "sweep"} of every wrapped field in a deck (wrappers never sit inside lists)."""
    out: dict[str, str] = {}

    def walk(node: Any, path: str) -> None:
        if isinstance(node, dict):
            if node.get("kind") in ("constant", "sweep") and set(node) <= {"kind", "value", "values"}:
                out[path] = node["kind"]
                return
            for key, value in node.items():
                walk(value, f"{path}.{key}" if path else key)
    walk(deck, "")
    return out


def to_deck(inputs: dict[str, Any]) -> dict[str, Any]:
    """A session's inputs (GUI shape) -> the deck shape input_deck's validators read."""
    deck = copy.deepcopy(inputs)
    for path in (*SWEEP_FIELDS, *CONSTANT_FIELDS):
        parent, key = _parent(deck, path)
        if parent is not None and key in parent:
            kind = "sweep" if path in SWEEP_FIELDS else "constant"
            parent[key] = {"kind": kind, "values" if kind == "sweep" else "value": parent[key]}
    for path in STUB_FIELDS:
        parent, key = _parent(deck, path)
        if parent is not None and key not in parent:
            parent[key] = {"kind": "sweep", "values": None}
    for path, kind in BLOCK_KINDS.items():
        block = _get(deck, path)
        if isinstance(block, dict):
            block_items = list(block.items())
            block.clear()
            block.update({"kind": kind, **dict(block_items)})
    for name, entry in (deck.get("derived_latents") or {}).items():
        if isinstance(entry, dict) and "weights" not in entry:
            deck["derived_latents"][name] = {"weights": entry}
    for name, entry in (deck.get("forecast_models") or {}).items():
        if isinstance(entry, str):
            deck["forecast_models"][name] = {"model_name": entry}
    return deck


def from_deck(deck: dict[str, Any]) -> dict[str, Any]:
    """The deck shape (e.g. input_deck.yaml) -> a session's inputs (GUI shape). The inverse of to_deck."""
    inputs = copy.deepcopy(deck)
    for path in STUB_FIELDS:
        parent, key = _parent(inputs, path)
        if parent is not None:
            parent.pop(key, None)
    for path, kind in wrapped_fields(inputs).items():
        parent, key = _parent(inputs, path)
        assert parent is not None
        parent[key] = parent[key]["values" if kind == "sweep" else "value"]
    for path in BLOCK_KINDS:
        block = _get(inputs, path)
        if isinstance(block, dict):
            block.pop("kind", None)
    for name, entry in (inputs.get("derived_latents") or {}).items():
        if isinstance(entry, dict) and set(entry) == {"weights"}:
            inputs["derived_latents"][name] = entry["weights"]
    for name, entry in (inputs.get("forecast_models") or {}).items():
        if isinstance(entry, dict) and set(entry) == {"model_name"}:
            inputs["forecast_models"][name] = entry["model_name"]
    return inputs


def input_file_names(inputs: dict[str, Any]) -> list[str]:
    """The input files a session's inputs name (FILE_FIELDS that are set)."""
    names = []
    for path in FILE_FIELDS:
        value = _get(inputs, path)
        if isinstance(value, str) and value:
            names.append(value)
    return names


# ---------------------------------------------------------------------------------------------------
# Validation (input_deck's validators are the single source of truth)
# ---------------------------------------------------------------------------------------------------

_VALIDATORS: tuple[tuple[str, Callable[[dict[str, Any]], Any]], ...] = (
    ("scenario", get_scenarios), ("scenario", get_closing_date),
    ("forecast_models", lambda d: [get_forecast_model_name(n, d) for n in ("general", "home_price", "market")]),
    ("derived_latents", get_derived_latents),
    ("acquisition", get_acquisition_inputs), ("financing", get_financing_inputs),
    ("carrying_costs.property_tax", get_property_tax_inputs),
    ("carrying_costs.property_tax.market_value", get_market_value_config),
    ("carrying_costs.hoa_dues_annual", get_hoa_dues_config), ("carrying_costs.insurance_annual", get_insurance_config),
    ("carrying_costs.maintenance_annual", get_maintenance_config),
    ("carrying_costs.special_assessment", get_special_assessment_config),
    ("carrying_costs.utilities", get_utilities_prior_config),
    ("rental_operations", get_rental_operations_inputs), ("rental_operations.managers", get_rental_managers),
    ("rental_operations.sources", get_rental_operations_sources),
    ("personal_use.plans", get_personal_use_plans), ("personal_use", get_personal_use_inputs),
    ("taxes", get_tax_jurisdiction_selection), ("taxes", get_taxes_inputs),
    ("rent_reference", get_rent_reference_inputs), ("capital_markets", get_capital_markets_inputs),
    ("exit", get_exit_inputs),
    ("run.report_quantiles", get_report_quantiles), ("run.outer_band", get_outer_band),
    ("run.solver", get_solver_settings), ("run.warning_thresholds", get_warning_thresholds),
    ("scenario.horizon_years", get_build_horizon_months),
)


_FIELD_PATH = re.compile(r"([A-Za-z_]\w*(?:\.\w+|\[\d+\])+)")


def validate(inputs: dict[str, Any]) -> list[dict[str, str]]:
    """Every validation error in a session's inputs, as [{"path", "message"}] (empty = valid): each of
    input_deck's validators run on to_deck(inputs), so the GUI shows exactly the errors a run would raise. "path" is
    the field path the message starts with (names in parentheses dropped, e.g. "personal_use.plans[0].
    personal_use_days_by_month.feb"), else the validator's section."""
    deck = to_deck(inputs)
    errors: list[dict[str, str]] = []
    seen: set[str] = set()
    for section, validator in _VALIDATORS:
        try:
            validator(deck)
        except (ValueError, KeyError, TypeError) as error:
            message = str(error) if not isinstance(error, KeyError) else f"missing field {error}"
            match = _FIELD_PATH.match(re.sub(r" \([^)]*\)", "", message))
            path = match.group(1) if match else section
            if message not in seen:
                seen.add(message)
                errors.append({"path": path, "message": message})
    return errors


# ---------------------------------------------------------------------------------------------------
# Storage (tables `sessions` and `session_files` in the run database, store.SCHEMA)
# ---------------------------------------------------------------------------------------------------


def _now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def save_session(store: Store, name: str, inputs: dict[str, Any], files: dict[str, bytes],
                 session_id: str | None = None, note: str | None = None) -> dict[str, Any]:
    """Saves a NEW REVISION (a new session when session_id is None; its id is a short slug of the name + a counter).
    `files` = the input files the inputs name ({filename: bytes}); missing ones are an error. Returns
    {"session_id", "revision"}."""
    missing = [f for f in input_file_names(inputs) if f not in files]
    if missing:
        raise ValueError(f"the inputs name input files that weren't supplied: {missing}")
    conn = store.conn
    if session_id is None:
        base = re.sub(r"-+", "-", "".join(c if c.isalnum() else "-" for c in name.lower())).strip("-")[:40] or "session"
        session_id, n = base, 1
        while conn.execute("SELECT 1 FROM sessions WHERE session_id = ?", (session_id,)).fetchone():
            n += 1
            session_id = f"{base}-{n}"
        revision = 1
    else:
        row = conn.execute("SELECT MAX(revision) FROM sessions WHERE session_id = ?", (session_id,)).fetchone()
        if row[0] is None:
            raise KeyError(f"no session {session_id!r}")
        revision = row[0] + 1
    with conn:
        conn.execute("INSERT INTO sessions (session_id, revision, name, saved, format_version, inputs_json, note) "
                     "VALUES (?, ?, ?, ?, ?, ?, ?)",
                     (session_id, revision, name, _now(), FORMAT_VERSION, json.dumps(inputs), note))
        for filename in input_file_names(inputs):
            conn.execute("INSERT INTO session_files (session_id, revision, filename, content) VALUES (?, ?, ?, ?)",
                         (session_id, revision, filename, files[filename]))
    return {"session_id": session_id, "revision": revision}


def load_session(store: Store, session_id: str, revision: int | None = None) -> dict[str, Any]:
    """A saved session (latest revision unless given): {"session_id", "revision", "name", "saved", "note",
    "inputs" (migrated to FORMAT_VERSION), "files" ({filename: bytes})}."""
    conn = store.conn
    if revision is None:
        row = conn.execute("SELECT MAX(revision) FROM sessions WHERE session_id = ?", (session_id,)).fetchone()
        if row[0] is None:
            raise KeyError(f"no session {session_id!r}")
        revision = int(row[0])
    row = conn.execute("SELECT name, saved, format_version, inputs_json, note FROM sessions "
                       "WHERE session_id = ? AND revision = ?", (session_id, revision)).fetchone()
    if row is None:
        raise KeyError(f"no revision {revision} of session {session_id!r}")
    name, saved, version, inputs_json, note = row
    inputs = json.loads(inputs_json)
    while version < FORMAT_VERSION:
        inputs = MIGRATIONS[version](inputs)
        version += 1
    files = dict(conn.execute("SELECT filename, content FROM session_files WHERE session_id = ? AND revision = ?",
                              (session_id, revision)).fetchall())
    return {"session_id": session_id, "revision": revision, "name": name, "saved": saved, "note": note,
            "inputs": inputs, "files": files}


def delete_session(store: Store, session_id: str, revision: int | None = None) -> int:
    """Deletes one revision of a session, or (revision None) every revision; returns how many revisions went. Runs
    made from it keep their own inputs snapshot."""
    where = "session_id = ?"
    args: list[Any] = [session_id]
    if revision is not None:
        where, args = where + " AND revision = ?", [*args, revision]
    with store.conn:
        store.conn.execute(f"DELETE FROM session_files WHERE {where}", args)
        return store.conn.execute(f"DELETE FROM sessions WHERE {where}", args).rowcount


def list_sessions(store: Store) -> list[dict[str, Any]]:
    """Every session's latest revision: {"session_id", "name", "revision", "saved", "revisions"}."""
    rows = store.conn.execute(
        "SELECT s.session_id, s.name, s.revision, s.saved, c.n FROM sessions s JOIN "
        "(SELECT session_id, MAX(revision) AS r, COUNT(*) AS n FROM sessions GROUP BY session_id) c "
        "ON s.session_id = c.session_id AND s.revision = c.r ORDER BY s.saved DESC").fetchall()
    return [{"session_id": r[0], "name": r[1], "revision": r[2], "saved": r[3], "revisions": r[4]} for r in rows]


def list_revisions(store: Store, session_id: str) -> list[dict[str, Any]]:
    """One session's revisions, newest first: {"revision", "saved", "note"} (what the GUI's revision picker lists)."""
    rows = store.conn.execute("SELECT revision, saved, note FROM sessions WHERE session_id = ? ORDER BY revision DESC",
                              (session_id,)).fetchall()
    return [{"revision": r[0], "saved": r[1], "note": r[2]} for r in rows]


def export_session(store: Store, session_id: str, revision: int | None = None) -> dict[str, Any]:
    """One session revision as a self-contained JSON-able document (input files base64-encoded) -- a backup or a
    hand-off; import_session reads it back."""
    session = load_session(store, session_id, revision)
    return {"format": "condobuyuq2026.session", "format_version": FORMAT_VERSION, "name": session["name"],
            "exported_from": {"session_id": session_id, "revision": session["revision"], "saved": session["saved"]},
            "inputs": session["inputs"],
            "files": {name: base64.b64encode(content).decode("ascii") for name, content in session["files"].items()}}


def import_session(store: Store, document: dict[str, Any], name: str | None = None) -> dict[str, Any]:
    """Saves an exported session (export_session's document) as a NEW session. Returns {"session_id", "revision"}."""
    if document.get("format") != "condobuyuq2026.session":
        raise ValueError("not an exported condobuyuq2026 session")
    inputs = document["inputs"]
    version = int(document.get("format_version", 1))
    while version < FORMAT_VERSION:
        inputs = MIGRATIONS[version](inputs)
        version += 1
    files = {n: base64.b64decode(c) for n, c in document.get("files", {}).items()}
    return save_session(store, name or document.get("name") or "imported session", inputs, files)


def import_deck_file(store: Store, workspace: Workspace, path: Path = DECK_PATH,
                     name: str = "input_deck.yaml") -> dict[str, Any]:
    """Saves a deck file (default input_deck.yaml) as a NEW session, with the input files it names read from the
    workspace's inputs/files folder. Returns {"session_id", "revision"}."""
    with Path(path).open("r", encoding="utf-8") as handle:
        inputs = from_deck(yaml.safe_load(handle))
    files = {filename: workspace.input_file(filename).read_bytes() for filename in input_file_names(inputs)}
    return save_session(store, name, inputs, files, note=f"imported from {Path(path).name}")
