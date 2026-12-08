"""The inputs store: SESSIONS -- a full set of inputs (and the input files they name) that can be saved, loaded, revised,
exported and run, like a saved document in any other program (user, 2026-11-30).

FORMAT. A session's inputs are stored in the GUI's shape (what the user edits; also the shape of the shipped
defaults and examples, presets.py): the input sections and fields with the deck shape's wrappers dropped -- a
constant field is its plain value, a sweep is a plain list, derived-latent weights sit directly under each latent, a
forecast model is its model name, and compound blocks carry no `kind` tag. `to_deck` converts that to the deck shape
input_deck's validators read (and runs record as their inputs snapshot); `from_deck` is the inverse. Both are exact:
from_deck(to_deck(x)) == x for a GUI-shaped session and to_deck(from_deck(d)) == d for a deck.

VERSIONS. Every save is a new REVISION of the session ("version" in the GUI). The last MAX_REVISIONS are kept: a save
deletes the oldest beyond that (user, 2026-12-02). Runs keep their own inputs snapshot, so they never need an old one.
The name and note belong to the whole session (update_session_details).
Each revision records FORMAT_VERSION; MIGRATIONS upgrades older stored inputs when the format changes.

FILES. Input files the inputs name (carrying_costs.utilities.seasonal_data_source) are stored WITH each revision, so a session is self-contained;
export_session / import_session move one as a single JSON file (files base64-encoded) -- the user's backup, since
the workspace isn't in git.
"""

from __future__ import annotations

import base64
import copy
import csv
import io
import json
import re
from collections.abc import Callable
from datetime import datetime
from typing import Any


from condobuyuq2026.input_deck import input_warnings, validate_deck
from condobuyuq2026.store import Store
from condobuyuq2026.workspace import LEGACY_FIT_NAMES

FORMAT_VERSION = 4
MAX_REVISIONS = 5  # versions kept per session; a save deletes the oldest beyond this
# Upgraders for stored inputs: {old format version: function(inputs) -> inputs at old version + 1}.


def _v1_to_v2(inputs: dict[str, Any]) -> dict[str, Any]:
    """2026-12-01: carrying_costs.utilities.calibration_occupied_days_by_month's option "deck" renamed "plan"."""
    inputs = copy.deepcopy(inputs)
    utilities = (inputs.get("carrying_costs") or {}).get("utilities")
    if isinstance(utilities, dict) and utilities.get("calibration_occupied_days_by_month") == "deck":
        utilities["calibration_occupied_days_by_month"] = "plan"
    return inputs


def _v2_to_v3(inputs: dict[str, Any]) -> dict[str, Any]:
    """2026-12-02: the founding fits got stable names (workspace.LEGACY_FIT_NAMES): forecast_models.<name> naming an
    old dated fit now names its stable successor."""
    inputs = copy.deepcopy(inputs)
    models = inputs.get("forecast_models")
    if isinstance(models, dict):
        for key, value in models.items():
            if isinstance(value, str) and value in LEGACY_FIT_NAMES:
                models[key] = LEGACY_FIT_NAMES[value]
            elif isinstance(value, dict) and value.get("model_name") in LEGACY_FIT_NAMES:
                value["model_name"] = LEGACY_FIT_NAMES[value["model_name"]]
    return inputs


def _pop(node: Any, *path: str) -> Any:
    """Removes and returns node[path...] (None when any part is missing)."""
    for part in path[:-1]:
        node = node.get(part) if isinstance(node, dict) else None
    return node.pop(path[-1], None) if isinstance(node, dict) else None


def _assessor_values_from_v3(price: Any, market_value: dict[str, Any], closing_year: Any, file_name: Any,
                             files: dict[str, bytes] | None) -> list[dict[str, Any]]:
    """The format-4 table property.assessor_values from a format-3 market_value block: [{year, value}], oldest first.
    The old CSV's column assessed_value held the assessor's ACTUAL value (its name was wrong)."""
    rows: dict[int, float] = {}
    if isinstance(file_name, str) and file_name and files and file_name in files:
        for row in csv.DictReader(io.StringIO(files[file_name].decode("utf-8-sig"))):
            try:
                rows[int(row["effective_year"])] = float(row["assessed_value"])
            except (KeyError, TypeError, ValueError):
                continue
    first, frequency = market_value.get("first_reassessment_year"), market_value.get("reassessment_frequency_years")
    if isinstance(price, int | float) and all(isinstance(v, int) for v in (first, frequency, closing_year)):
        rows[closing_year + first - frequency] = price
    return [{"year": year, "value": value} for year, value in sorted(rows.items())]


def _v3_to_v4(inputs: dict[str, Any], files: dict[str, bytes] | None = None) -> dict[str, Any]:
    """2026-12-07 ("What to compare" rebuild, user design):
    - scenario: `reference: rent` + `alternatives: [buy]` -> `comparison: rent_and_invest`; two switches,
      `gift_or_loan` (on when acquisition.family_loan > 0) and `rental_property` (on); `horizon_years` ->
      `horizon_months`; `closing_month` + `closing_year` -> the sweep `closing_date` ['YYYY-MM'];
      `family_loan_repaid_at_sale` -> `gift_or_loan_repaid_at_sale`; `property_state` moves to `property`.
    - acquisition.family_loan -> acquisition.gift_or_loan.
    - NEW section `property`: the property's fixed facts, gathered from where they were: the location (scenario.
      property_state, taxes.jurisdiction), acquisition.percent_improved, the mill levies, the HOA dues and
      utilities.heating_type; plus records-only fields (address, type, bedrooms, bathrooms, square feet, year
      built), blank; the HOA once-a-year charge's billing month (`hoa_association_month`, "jan" -- the only month
      before); and `assessor_values`, the assessor's values as a table [{year, value}] (_assessor_values_from_v3):
      the value at closing (market_value.initial_price, in effect since closing_year + first_reassessment_year -
      reassessment_frequency_years) plus the rows of the old CSV file (market_value.validation_data_source) when
      `files` holds it. first_reassessment_year is dropped (it follows from the table).
    - rental_operations.managers gets the built-in "self" entry (manage it yourself) first, if it has none.
    - acquisition.purchase_closing_costs.agent_fee_percent_of_price, 0 (your agent's fee; added 2026-12-08, before
      any format-4 session was saved, so format 4 was edited in place).
    - The mortgage rebuild (2026-12-08, also in place; _add_loan_fields): scenario.main_home (on when the property's
      state is among the tax home states -- what was implied before) and the financing fields."""
    inputs = copy.deepcopy(inputs)
    scenario = inputs.setdefault("scenario", {})
    acquisition = inputs.setdefault("acquisition", {})
    costs = inputs.setdefault("carrying_costs", {})
    _pop(scenario, "reference")
    _pop(scenario, "alternatives")
    loan = _pop(acquisition, "family_loan")
    acquisition["gift_or_loan"] = loan if loan is not None else 0
    years = _pop(scenario, "horizon_years") or []
    month, year = _pop(scenario, "closing_month"), _pop(scenario, "closing_year")
    repaid = _pop(scenario, "family_loan_repaid_at_sale")
    jurisdiction = _pop(inputs, "taxes", "jurisdiction") or {}
    closing_year = year
    state = _pop(scenario, "property_state") or jurisdiction.get("state")
    new_scenario = {
        "comparison": "rent_and_invest",
        "gift_or_loan": isinstance(loan, int | float) and loan > 0,
        "rental_property": True,
        "horizon_months": [h * 12 if isinstance(h, int | float) else h for h in years],
        "residency_state": scenario.pop("residency_state", []),
        "purchase_price": scenario.pop("purchase_price", []),
        "closing_date": ([f"{int(year):04d}-{int(month):02d}"] if isinstance(month, int) and isinstance(year, int)
                         else []),
        "gift_or_loan_repaid_at_sale": repaid if repaid is not None else [True],
        "rental_manager": scenario.pop("rental_manager", []),
        "personal_use_plan": scenario.pop("personal_use_plan", []),
    }
    new_scenario.update(scenario)  # anything unknown is kept
    inputs["scenario"] = new_scenario
    market_value = (costs.get("property_tax") or {}).get("market_value") or {}
    hoa = costs.get("hoa_dues_annual") or {}
    prop = {
        "address": "", "property_type": None, "bedrooms": None, "bathrooms": None, "square_feet": None,
        "year_built": None,
        "state": state, "county": jurisdiction.get("county"), "municipality": jurisdiction.get("municipality"),
        "percent_improved": _pop(acquisition, "percent_improved"),
        "assessor_values": _assessor_values_from_v3(market_value.pop("initial_price", None), market_value, closing_year,
                                                    market_value.pop("validation_data_source", None), files),
        "mill_levy": _pop(costs, "property_tax", "mill_levy") or {},
        "hoa_annual_dues": hoa.pop("initial_annual_dues", None),
        "hoa_annual_association_dues": hoa.pop("initial_annual_association_dues", None),
        "hoa_association_month": "jan",
        "heating_type": _pop(costs, "utilities", "heating_type"),
    }
    market_value.pop("first_reassessment_year", None)
    ordered = {}
    for key, value in inputs.items():
        ordered[key] = value
        if key == "scenario":
            ordered["property"] = prop
    inputs = ordered if "property" in ordered else {**ordered, "property": prop}
    closing_costs = acquisition.get("purchase_closing_costs")
    if isinstance(closing_costs, dict):
        closing_costs.setdefault("agent_fee_percent_of_price", 0.0)
    _add_loan_fields(inputs)
    managers = (inputs.get("rental_operations") or {}).get("managers")
    if isinstance(managers, list) and not any(isinstance(m, dict) and m.get("name") == SELF_MANAGER for m in managers):
        managers.insert(0, {"name": SELF_MANAGER, "managed_by": "self", "channel_commission_fraction": 0.0,
                            "mgmt_fee_fraction": 0.0})
    return inputs


SELF_MANAGER = "self"  # the built-in "manage it yourself" rental manager (no management fee)
# The financing fields added 2026-12-08 and their values for inputs saved before (no change to old results).
NEW_LOAN_FIELDS = {"self_managed_rental_loan": "second_home", "loan_product": "fixed",
                   "interest_only": {"years": 10, "rate_premium": 0.005},
                   "dscr": {"rate": 0.0, "interest_only_years": 0, "min_ratio": 1.0},
                   "points": 0.0, "pmi_annual_rate": 0.0}


def _add_loan_fields(inputs: dict[str, Any]) -> None:
    """Fills (in place) the 2026-12-08 mortgage fields an older set of plain inputs lacks: scenario.main_home (on when
    the property's state is one of the tax home states -- before, that alone made it your main home) and
    NEW_LOAN_FIELDS. Present values are kept."""
    scenario = inputs.get("scenario")
    if isinstance(scenario, dict) and "main_home" not in scenario:
        state = (inputs.get("property") or {}).get("state")
        scenario["main_home"] = bool(state) and state in (scenario.get("residency_state") or [])
    financing = inputs.get("financing")
    if isinstance(financing, dict):
        for key, value in NEW_LOAN_FIELDS.items():
            if key not in financing:
                financing[key] = copy.deepcopy(value)
MIGRATIONS: dict[int, Callable[..., dict[str, Any]]] = {1: _v1_to_v2, 2: _v2_to_v3, 3: _v3_to_v4}
NEEDS_FILES = {3}  # migrations that also read the input files stored with the inputs (keyword `files`)


def migrate_inputs(inputs: dict[str, Any], version: Any, files: dict[str, bytes] | None = None) -> dict[str, Any]:
    """Upgrades stored inputs from `version` to FORMAT_VERSION (MIGRATIONS); a newer version than this code knows is
    refused (it was saved by newer code and may hold fields this code would silently drop). `files`: the input
    files stored with them, for a migration that turns a file into inputs (NEEDS_FILES)."""
    if not isinstance(version, int) or isinstance(version, bool) or version < 1:
        raise ValueError(f"unknown session format version {version!r}")
    if version > FORMAT_VERSION:
        raise ValueError(f"the session was saved in format version {version}, newer than this code's {FORMAT_VERSION}")
    while version < FORMAT_VERSION:
        inputs = MIGRATIONS[version](inputs, files=files) if version in NEEDS_FILES else MIGRATIONS[version](inputs)
        version += 1
    return inputs

# The deck's wrapped fields ({kind: constant, value} / {kind: sweep, values}) -- every other node is stored as is.
SWEEP_FIELDS = (
    "scenario.horizon_months", "scenario.residency_state", "scenario.purchase_price", "scenario.closing_date",
    "scenario.gift_or_loan_repaid_at_sale", "scenario.rental_manager", "scenario.personal_use_plan",
)
CONSTANT_FIELDS = (
    "scenario.comparison", "scenario.gift_or_loan", "scenario.rental_property", "scenario.main_home",
    "property.address", "property.property_type", "property.bedrooms", "property.bathrooms",
    "property.square_feet", "property.year_built", "property.state", "property.county", "property.municipality",
    "property.percent_improved", "property.assessor_values", "property.hoa_annual_dues",
    "property.hoa_annual_association_dues", "property.hoa_association_month", "property.heating_type",
    "acquisition.purchase_closing_costs.fixed_fees", "acquisition.purchase_closing_costs.percent_of_price",
    "acquisition.purchase_closing_costs.agent_fee_percent_of_price", "acquisition.personal_cash_at_closing", "acquisition.gift_or_loan",
    "acquisition.initial_furnishing", "financing.mortgage_rate.primary_residence",
    "financing.mortgage_rate.second_home", "financing.mortgage_rate.investment",
    "financing.self_managed_rental_loan", "financing.loan_product", "financing.interest_only.years",
    "financing.interest_only.rate_premium", "financing.dscr.rate", "financing.dscr.interest_only_years",
    "financing.dscr.min_ratio", "financing.points", "financing.pmi_annual_rate",
    "financing.non_warrantable_premium", "financing.loan_term_years",
    "rental_operations.occupancy_adr_correlation", "rental_operations.adr_growth_latent",
    "personal_use.alternate_lodging_cost_by_month", "personal_use.alternate_lodging_growth_latent",
    "taxes.filing_status", "taxes.household_agi", "taxes.other_itemized_deductions",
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
# Maps whose every entry is a constant (the mill levies: one per component of the property state's tax model).
CONSTANT_MAPS = ("property.mill_levy",)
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
FILE_FIELDS = ("carrying_costs.utilities.seasonal_data_source",)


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
    for path in CONSTANT_MAPS:
        node = _get(deck, path)
        if isinstance(node, dict):
            for key in node:
                node[key] = {"kind": "constant", "value": node[key]}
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
    """The deck shape (e.g. a run's inputs snapshot) -> a session's inputs (GUI shape). The inverse of to_deck."""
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


def migrate_deck(deck: dict[str, Any], files: dict[str, bytes] | None = None) -> dict[str, Any]:
    """A deck-shaped inputs snapshot (a run's) in today's format: an older one (before format 4 there was no
    `property` section) goes through from_deck -> MIGRATIONS -> to_deck, so re-running a stage of an old run, or
    opening its inputs, still works. Runs never recorded their format version; the shape tells it apart. `files`:
    the input files it named (the old assessor's-values CSV becomes rows of property.assessor_values).
    Also upgrades runs made by the first draft of format 4 (2026-12-07, never released: property.assessed_value /
    assessment_history_file instead of property.assessor_values) and format-4 runs from before 2026-12-08 (no agent
    fee, no main_home or new financing fields: filled so the old results don't change)."""
    if isinstance(deck, dict) and "property" not in deck and isinstance(deck.get("scenario"), dict):
        return to_deck(migrate_inputs(from_deck(deck), 3, files))
    closing_costs = ((deck.get("acquisition") if isinstance(deck, dict) else None) or {}).get("purchase_closing_costs")
    if isinstance(closing_costs, dict) and "agent_fee_percent_of_price" not in closing_costs:
        deck = copy.deepcopy(deck)
        deck["acquisition"]["purchase_closing_costs"]["agent_fee_percent_of_price"] = {"kind": "constant", "value": 0.0}
    financing = deck.get("financing") if isinstance(deck, dict) else None
    if isinstance(financing, dict) and "loan_product" not in financing and "assessor_values" in (deck.get("property") or {}):
        inputs = from_deck(deck)
        _add_loan_fields(inputs)
        deck = to_deck(inputs)
    prop = deck.get("property") if isinstance(deck, dict) else None
    if isinstance(prop, dict) and "assessor_values" not in prop and "assessed_value" in prop:
        inputs = from_deck(deck)
        p, market_value = inputs["property"], inputs["carrying_costs"]["property_tax"]["market_value"]
        dates = inputs["scenario"].get("closing_date") or []
        year = int(dates[0][:4]) if dates and isinstance(dates[0], str) else None
        p["assessor_values"] = _assessor_values_from_v3(p.pop("assessed_value", None), market_value, year,
                                                        p.pop("assessment_history_file", None), files)
        p.setdefault("hoa_association_month", "jan")
        market_value.pop("first_reassessment_year", None)
        _add_loan_fields(inputs)
        return to_deck(inputs)
    return deck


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

def validate(inputs: dict[str, Any]) -> list[dict[str, str]]:
    """Every validation error in a session's inputs, as [{"path", "message"}] (empty = valid):
    input_deck.validate_deck on to_deck(inputs), so the GUI shows exactly the errors a run would raise."""
    if not isinstance(inputs, dict):
        return [{"path": "", "message": f"the inputs must be a mapping of sections, got {type(inputs).__name__}"}]
    return validate_deck(to_deck(inputs))


def warnings(inputs: dict[str, Any]) -> list[dict[str, str]]:
    """input_deck.input_warnings on a session's inputs: worth knowing before a run, never blocking."""
    return input_warnings(to_deck(inputs)) if isinstance(inputs, dict) else []


# ---------------------------------------------------------------------------------------------------
# Storage (tables `sessions` and `session_files` in the run database, store.SCHEMA)
# ---------------------------------------------------------------------------------------------------


def _now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def save_session(store: Store, name: str, inputs: dict[str, Any], files: dict[str, bytes],
                 session_id: str | None = None, note: str | None = None) -> dict[str, Any]:
    """Saves a NEW REVISION (a new session when session_id is None; its id is a short slug of the name + a counter) and
    deletes the session's oldest revisions beyond MAX_REVISIONS.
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
        kept = [r[0] for r in conn.execute("SELECT revision FROM sessions WHERE session_id = ? ORDER BY revision DESC LIMIT ?",
                                           (session_id, MAX_REVISIONS))]
        for table in ("session_files", "sessions"):
            conn.execute(f"DELETE FROM {table} WHERE session_id = ? AND revision < ?", (session_id, min(kept)))
    return {"session_id": session_id, "revision": revision}


def update_session_details(store: Store, session_id: str, name: str, note: str | None) -> None:
    """Renames a session (and sets its note), on every revision; the inputs don't change."""
    with store.conn as conn:
        changed = conn.execute("UPDATE sessions SET name = ?, note = ? WHERE session_id = ?", (name, note, session_id)).rowcount
    if not changed:
        raise KeyError(f"no session {session_id!r}")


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
    files = dict(conn.execute("SELECT filename, content FROM session_files WHERE session_id = ? AND revision = ?",
                              (session_id, revision)).fetchall())
    inputs = migrate_inputs(json.loads(inputs_json), version, files)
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
    """Every session's latest revision: {"session_id", "name", "revision", "saved", "revisions" (how many are kept),
    "note"}."""
    rows = store.conn.execute(
        "SELECT s.session_id, s.name, s.revision, s.saved, c.n, s.note FROM sessions s JOIN "
        "(SELECT session_id, MAX(revision) AS r, COUNT(*) AS n FROM sessions GROUP BY session_id) c "
        "ON s.session_id = c.session_id AND s.revision = c.r ORDER BY s.saved DESC").fetchall()
    return [{"session_id": r[0], "name": r[1], "revision": r[2], "saved": r[3], "revisions": r[4], "note": r[5]}
            for r in rows]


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
    if not isinstance(document, dict) or document.get("format") != "condobuyuq2026.session":
        raise ValueError("not an exported condobuyuq2026 session")
    inputs = document.get("inputs")
    if not isinstance(inputs, dict):
        raise ValueError("the exported session has no inputs")
    files = {n: base64.b64decode(c) for n, c in document.get("files", {}).items()}
    inputs = migrate_inputs(inputs, document.get("format_version", 1), files)
    return save_session(store, name or document.get("name") or "imported session", inputs, files)
