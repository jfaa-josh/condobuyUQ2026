"""Main entry point (as opposed to run/manual/'s one-off, source-specific API build scripts).

A run (condobuyuq2026.pipeline.run.execute_run): the inputs (input_deck.yaml, or a saved session from the inputs
store with --session); a preflight check of the inputs and the workspace files (if anything is wrong, every
problem is listed and nothing runs); the forecast data's freshness check (warning only; --refresh re-runs stale
run/manual build scripts -- live API calls, off by default); then every stage in dependency order
(condobuyuq2026.pipeline.stages) --

  build stages  founding fits copied into the run, forecast checks, derived latents, rental priors, the manager
                comparison, carrying-cost priors
  case stages   per rent case (lease, portfolio, its taxes) and per buy scenario (acquisition, classification,
                financing, carrying costs, rental operations, personal use, taxes, exit, ΔW)
  run outputs   the summary across scenarios, every warning, the run manifest (condobuyuq2026.pipeline.outputs)

Everything a run produces -- results, the models it used, the data for every plot -- goes into the run database
(<workspace>/condobuy.sqlite); plots are drawn on demand (condobuyuq2026.plotting.registry.render_plot), never during a
run. Any exception marks the run "failed". A single stage can be re-run later from a saved run
(condobuyuq2026.pipeline.run.rerun_stage). The same runs can be started from the API server (run/serve.py).

Run with: uv run python run/main.py                    (input_deck.yaml; offline)
          uv run python run/main.py --session ID[@REV]  (a saved session, condobuyuq2026.sessions)
          uv run python run/main.py --refresh          (also refreshes stale forecast_models -- live API calls)
"""

import argparse
import sys

from condobuyuq2026.context import RunContext
from condobuyuq2026.pipeline.run import PreflightError, execute_run
from condobuyuq2026.sessions import load_session
from condobuyuq2026.store import Store
from condobuyuq2026.workspace import Workspace


def main(refresh: bool, session: str | None = None) -> None:
    if session is None:
        ctx = RunContext.from_deck_file()
    else:
        session_id, _, revision = session.partition("@")
        if revision and not revision.isdigit():
            sys.exit(f"--session: expected ID or ID@REVISION (a whole number), got {session!r}")
        with Store(Workspace.default()) as store:
            ctx = RunContext.from_session(load_session(store, session_id, int(revision) if revision else None))
    try:
        execute_run(ctx, refresh)
    except PreflightError as error:  # nothing was run or written: list every problem, no traceback
        sys.exit(str(error))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Run the condobuyUQ2026 pipeline.")
    parser.add_argument(
        "--refresh",
        action="store_true",
        help="Re-run stale forecast_models' build scripts (live API calls). Off by default.",
    )
    parser.add_argument("--session", help="Run a saved session (ID or ID@REVISION) instead of input_deck.yaml.")
    args = parser.parse_args()
    main(args.refresh, args.session)
