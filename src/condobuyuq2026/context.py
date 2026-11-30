"""RunContext: everything a run needs, passed EXPLICITLY to every function that reads inputs or touches files.

Replaces the old pattern of each function quietly loading input_deck.yaml (and fixed paths) when it wasn't
handed a deck: a GUI-edited deck, a saved session or a test deck can't be silently ignored any more, and a run
can point at any workspace (see workspace.Workspace).

    ctx = RunContext.from_deck_file()            # input_deck.yaml + the default workspace
    ctx.deck                                     # the raw deck dict (validated by input_deck's getters)
    ctx.workspace                                # where produced/saved files live
    ctx.require_run()                            # the run in the run database (models, results, plot data)
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from condobuyuq2026.input_deck import DECK_PATH, load_deck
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

    def require_run(self) -> RunHandle:
        """The run handle; raises if this context isn't attached to a run."""
        if self.run is None:
            raise RuntimeError("this RunContext has no run attached (see RunContext.run)")
        return self.run

    @classmethod
    def from_deck_file(cls, path: Path = DECK_PATH, workspace: Workspace | None = None) -> RunContext:
        """Loads the deck file; workspace defaults to Workspace.default()."""
        return cls(deck=load_deck(path), workspace=workspace or Workspace.default(), deck_path=Path(path))
