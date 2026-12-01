"""RunContext: everything a run needs, passed EXPLICITLY to every function that reads inputs or touches files.

Nothing reads inputs from a fixed file behind the caller's back: a saved session, a shipped example or a test's
inputs are what the run uses, and a run can point at any workspace (see workspace.Workspace).

    ctx = RunContext.from_session(load_session(store, "my-session"))    # a saved session
    ctx = RunContext.from_example(load_example("summit_county_condo"))  # a shipped example (presets.py)
    ctx.deck                                     # the raw deck dict (validated by input_deck's getters)
    ctx.workspace                                # where produced/saved files live
    ctx.require_run()                            # the run in the run database (models, results, plot data)
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from condobuyuq2026.sessions import to_deck
from condobuyuq2026.store import RunHandle
from condobuyuq2026.workspace import Workspace


@dataclass(frozen=True)
class RunContext:
    """The inputs (the deck dict) and the workspace for one run. `deck_path` is where the deck was loaded from
    (None for a deck built in memory) -- recorded in the run manifest. `run` is the run's handle in the run
    database (store.RunHandle): builders save models and plot data through it, stages read models back and save
    their results. Attach one with `dataclasses.replace(ctx, run=store.start_run(...))`."""

    deck: dict[str, Any]
    workspace: Workspace
    deck_path: Path | None = None
    run: RunHandle | None = None
    input_files: Mapping[str, bytes] | None = None
    session: tuple[str, int] | None = None
    source: str | None = None  # a short description of where the inputs came from (the run's label)

    def require_run(self) -> RunHandle:
        """The run handle; raises if this context isn't attached to a run."""
        if self.run is None:
            raise RuntimeError("this RunContext has no run attached (see RunContext.run)")
        return self.run

    def read_input_file(self, filename: str, required: bool = True) -> bytes | None:
        """An input file the deck names: from the session's stored files when the inputs came from a session, else
        from the workspace's inputs/files folder. Missing: raises if required, else None."""
        if self.input_files is not None:
            if filename in self.input_files:
                return self.input_files[filename]
        else:
            path = self.workspace.input_files_dir / filename
            if path.exists():
                return path.read_bytes()
        if required:
            raise FileNotFoundError(f"input file {filename!r} not found"
                                    + (" in the session" if self.input_files is not None else f" in {path.parent}"))
        return None

    @classmethod
    def from_session(cls, session: dict[str, Any], workspace: Workspace | None = None) -> RunContext:
        """From a saved session (sessions.load_session's result): its inputs converted to the deck shape, its stored
        input files, and which session/revision it was."""
        return cls(deck=to_deck(session["inputs"]), workspace=workspace or Workspace.default(),
                   input_files=dict(session["files"]), session=(session["session_id"], session["revision"]))

    @classmethod
    def from_example(cls, example: dict[str, Any], workspace: Workspace | None = None) -> RunContext:
        """From a shipped example (presets.load_example's result): its inputs converted to the deck shape and its
        input files; deck_path = the example file (fingerprinted in the run manifest)."""
        return cls(deck=to_deck(example["inputs"]), workspace=workspace or Workspace.default(),
                   deck_path=Path(example["path"]), input_files=dict(example["files"]),
                   source=f"example {example['example_id']}")
