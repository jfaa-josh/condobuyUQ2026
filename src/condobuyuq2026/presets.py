"""Shipped inputs, tracked in git (user, 2026-12-01): the DEFAULT inputs and the EXAMPLES.

    defaults/default_inputs.yaml        the GUI's starting inputs: every field, generic placeholders (zeros, blanks),
                                        except section 13's run settings, which are real defaults
    examples/<example_id>/example.yaml  a complete, realistic set of inputs to learn from or start from:
                                        name, description, notes (where the example's values came from), inputs
    examples/<example_id>/files/        the input files the example's inputs name

Both are in the session format (sessions.py: what the GUI edits; sessions.to_deck converts for the validators)
and carry a format_version, so they're upgraded like saved sessions when fields change.

Users never overwrite them by accident: opening an example in the GUI gives read-only inputs (saving makes a NEW
session in the workspace); only the GUI's Developer page writes these files, through dedicated actions (create a
new example; update an example or the defaults after typing a confirmation). They live next to the code, not in
the workspace, because they're shipped settings, not user data.
"""

from __future__ import annotations

import re
import shutil
from pathlib import Path
from typing import Any

import yaml

from condobuyuq2026.paths import PACKAGE_DIR
from condobuyuq2026.sessions import FORMAT_VERSION, input_file_names, migrate_inputs

DEFAULTS_PATH = PACKAGE_DIR / "defaults" / "default_inputs.yaml"
EXAMPLES_DIR = PACKAGE_DIR / "examples"
EXAMPLE_FILE = "example.yaml"
_EXAMPLE_ID = re.compile(r"^[a-z0-9_]{1,60}$")

_DEFAULTS_HEADER = """\
# The GUI's starting inputs (condobuyuq2026.presets): every input field, with generic placeholders -- zeros and
# blanks to replace, except section 13 (`run`), whose values are the real recommended settings. Tracked in git.
# Change it on the GUI's Developer page ("Update the default inputs") or by hand. What each field means:
# README.md, section 5 ("Input reference"). Worked, realistic inputs: src/condobuyuq2026/examples/.
"""

_EXAMPLE_HEADER = """\
# An example set of inputs (condobuyuq2026.presets), opened from the GUI's Sessions page (read-only: saving makes a
# new session). Tracked in git with its input files (files/). Change it on the GUI's Developer page or by hand.
# What each field means: README.md, section 5 ("Input reference"). `notes`: where this example's values came from.
"""


_MAX_LINE = 120  # the repo's yamllint line-length limit (.pre-commit-config.yaml)
_WIDTH = _MAX_LINE - 20  # PyYAML's wrap width is soft (it can overshoot by a word): stay well inside the limit
_INDENT = 2


class _Dumper(yaml.SafeDumper):
    """yamllint-clean output (the repo's pre-commit hook): list items indented under their key, and a collection
    written on one line ({...} / [...]) only when it holds no collections and fits within _WIDTH; anything else
    is written one entry per line. Long strings fold onto readable lines."""

    def increase_indent(self, flow: bool = False, indentless: bool = False) -> None:
        super().increase_indent(flow, False)  # never "indentless" block sequences


class _Flow(dict):  # type: ignore[type-arg]
    """A mapping written on one line."""


class _FlowList(list):  # type: ignore[type-arg]
    """A list written on one line."""


def _represent_str(dumper: yaml.SafeDumper, value: str) -> yaml.Node:
    style = ">" if len(value) > 100 else None  # long text folds onto readable lines
    return dumper.represent_scalar("tag:yaml.org,2002:str", value, style=style)


def _represent_dict(dumper: yaml.SafeDumper, value: dict[str, Any]) -> yaml.Node:
    return dumper.represent_mapping("tag:yaml.org,2002:map", value, flow_style=isinstance(value, _Flow))


def _represent_list(dumper: yaml.SafeDumper, value: list[Any]) -> yaml.Node:
    return dumper.represent_sequence("tag:yaml.org,2002:seq", value, flow_style=isinstance(value, _FlowList))


_Dumper.add_representer(str, _represent_str)
_Dumper.add_representer(dict, _represent_dict)
_Dumper.add_representer(_Flow, _represent_dict)
_Dumper.add_representer(list, _represent_list)
_Dumper.add_representer(_FlowList, _represent_list)


def _one_line(value: Any) -> str:
    return yaml.dump(value, Dumper=yaml.SafeDumper, default_flow_style=True, sort_keys=False, allow_unicode=True,
                     width=10**9).strip()


def _styled(value: Any, indent: int, start: int) -> Any:
    """`value` with each mapping/list marked one-line (_Flow/_FlowList) when it holds only scalars (no long text) and
    fits within _WIDTH starting at column `start`; otherwise left as block, its children at column `indent`."""
    def flat(items: Any) -> bool:
        return all(not isinstance(v, dict | list) and not (isinstance(v, str) and len(v) > 100) for v in items)
    if isinstance(value, dict):
        if value and flat(value.values()) and start + len(_one_line(dict(value))) <= _WIDTH:
            return _Flow(value)
        return {k: _styled(v, indent + _INDENT, indent + len(str(k)) + 2) for k, v in value.items()}
    if isinstance(value, list):
        if flat(value) and start + len(_one_line(list(value))) <= _WIDTH:
            return _FlowList(value)
        # block items: "- " at `indent`, each item's content (and a dict item's keys) at indent + 2
        return [_styled(v, indent + 2, indent + 2) for v in value]
    return value


def _dump(header: str, document: dict[str, Any]) -> str:
    styled = {k: _styled(v, _INDENT, len(str(k)) + 2) for k, v in document.items()}
    body = yaml.dump(styled, Dumper=_Dumper, sort_keys=False, allow_unicode=True, width=_WIDTH)
    return header + "\n" + body


def _write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)


def _read(path: Path) -> dict[str, Any]:
    with path.open(encoding="utf-8") as handle:
        document = yaml.safe_load(handle)
    if not isinstance(document, dict) or not isinstance(document.get("inputs"), dict):
        raise ValueError(f"{path}: expected a mapping with `inputs`")
    return document


# ---------------------------------------------------------------------------------------------------
# The default inputs
# ---------------------------------------------------------------------------------------------------


def load_default_inputs() -> dict[str, Any]:
    """The default inputs (session format, migrated to FORMAT_VERSION)."""
    document = _read(DEFAULTS_PATH)
    return migrate_inputs(document["inputs"], document.get("format_version", 1))


def save_default_inputs(inputs: dict[str, Any]) -> None:
    """Replaces the default inputs file (the Developer page's "Update the default inputs"). Placeholder defaults name
    no input files, so none are stored."""
    if not isinstance(inputs, dict):
        raise ValueError("the inputs must be a mapping of sections")
    _write_text(DEFAULTS_PATH, _dump(_DEFAULTS_HEADER, {"format_version": FORMAT_VERSION, "inputs": inputs}))


# ---------------------------------------------------------------------------------------------------
# Examples
# ---------------------------------------------------------------------------------------------------


def _example_dir(example_id: str) -> Path:
    if not _EXAMPLE_ID.match(example_id or ""):
        raise ValueError(f"an example id is lowercase letters, digits and _ (at most 60), got {example_id!r}")
    return EXAMPLES_DIR / example_id


def list_examples() -> list[dict[str, str]]:
    """Every example: [{"example_id", "name", "description"}], by name."""
    out = []
    for path in sorted(EXAMPLES_DIR.glob(f"*/{EXAMPLE_FILE}")) if EXAMPLES_DIR.exists() else []:
        document = _read(path)
        out.append({"example_id": path.parent.name, "name": str(document.get("name") or path.parent.name),
                    "description": str(document.get("description") or "")})
    return sorted(out, key=lambda e: e["name"].lower())


def load_example(example_id: str) -> dict[str, Any]:
    """One example: {"example_id", "name", "description", "notes", "inputs" (migrated), "files" ({filename: bytes},
    the files its inputs name), "path"}. A named file missing from its files/ folder is an error."""
    folder = _example_dir(example_id)
    path = folder / EXAMPLE_FILE
    if not path.exists():
        raise KeyError(f"no example {example_id!r}")
    document = _read(path)
    inputs = migrate_inputs(document["inputs"], document.get("format_version", 1))
    files: dict[str, bytes] = {}
    for name in input_file_names(inputs):
        file_path = folder / "files" / name
        if not file_path.exists():
            raise ValueError(f"example {example_id!r} names input file {name!r}, but {file_path} is missing")
        files[name] = file_path.read_bytes()
    return {"example_id": example_id, "name": str(document.get("name") or example_id),
            "description": str(document.get("description") or ""), "notes": list(document.get("notes") or []),
            "inputs": inputs, "files": files, "path": path}


def save_example(example_id: str, name: str, description: str, inputs: dict[str, Any], files: dict[str, bytes],
                 notes: list[str] | None = None, overwrite: bool = False) -> dict[str, Any]:
    """Writes an example (the Developer page's actions): a NEW one (overwrite False: refuses an existing id) or an
    update (overwrite True: the example must exist; its notes are kept unless `notes` is given). Stores exactly the
    input files the inputs name (each must be in `files`). Returns {"example_id", "path"}."""
    folder = _example_dir(example_id)
    exists = (folder / EXAMPLE_FILE).exists()
    if exists and not overwrite:
        raise ValueError(f"example {example_id!r} already exists: choose another id, or update it instead")
    if overwrite and not exists:
        raise KeyError(f"no example {example_id!r} to update")
    if not isinstance(inputs, dict):
        raise ValueError("the inputs must be a mapping of sections")
    if not name.strip():
        raise ValueError("an example needs a name")
    named = input_file_names(inputs)
    unsafe = [f for f in named if Path(f).name != f or f in (".", "..")]
    if unsafe:
        raise ValueError(f"input file names must be plain file names, got {unsafe}")
    missing = [f for f in named if f not in files]
    if missing:
        raise ValueError(f"the inputs name input files that weren't supplied: {missing}")
    if notes is None:
        notes = list(_read(folder / EXAMPLE_FILE).get("notes") or []) if exists else []
    document = {"name": name.strip(), "description": description.strip(), "format_version": FORMAT_VERSION,
                "notes": notes, "inputs": inputs}
    if (folder / "files").exists():
        shutil.rmtree(folder / "files")
    for filename in named:
        target = folder / "files" / filename
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(files[filename])
    _write_text(folder / EXAMPLE_FILE, _dump(_EXAMPLE_HEADER, document))
    return {"example_id": example_id, "path": str(folder / EXAMPLE_FILE)}
