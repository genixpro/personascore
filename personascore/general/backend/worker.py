# pyright: strict
"""Worker entry point (the Cloud Run Job, and by hand).

    python -m personascore.general.backend.worker --task <name> --payload '{"job_id": "job_abc"}'
                                                    run one queued task (what Cloud Tasks asks for)
    python -m personascore.general.backend.worker --sweep
                                                    run every registered sweeper once

A task reports through its own records (its job document and the project's events), not the exit code: a task that
fails is retried by the queue, and failing the job execution as well would only repeat it.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import sys

from personascore.general.backend import work
from personascore.general.backend.billing import judge_refresh
from personascore.general.backend.store import Store, close_clients, get_files
from personascore.general.backend.work import jobs
from personascore.improvements.backend import writing as improvements
from personascore.personas.backend import characters, research, suggestions
from personascore.scorecards.backend import avatars as scorecard_avatars
from personascore.scorecards.backend import drafts as scorecard_drafts
from personascore.scorecards.backend import portraits as persona_portraits
from personascore.scorecards.backend import runs as scoring_runs
from personascore.sites.backend import document_intake, document_maintenance
from personascore.workspace.backend import analysis

# Modules that register tasks with @work.task or sweepers with @work.sweeper must be imported here, as well as by
# the API: in the cloud the worker is its own process, and a queued task whose module it never imported fails with
# UnknownTaskError. Add each module's import here as it gains background work.
TASK_MODULES = (
    jobs,
    judge_refresh,
    document_intake,
    document_maintenance,
    characters,
    persona_portraits,
    research,
    suggestions,
    analysis,
    scoring_runs,
    scorecard_drafts,
    scorecard_avatars,
    improvements,
)


def main(argv: list[str] | None = None) -> int:
    """Parse the command line, do the work, and return the process exit code."""
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    # The module docstring doubles as the help's description; RawDescriptionHelpFormatter keeps its layout.
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--task", help="name of a queued task to run (see personascore.general.backend.work)")
    p.add_argument("--payload", default="{}", help="the task's arguments, as JSON (with --task)")
    p.add_argument("--sweep", action="store_true", help="run every registered sweeper once")
    p.add_argument("--consume", action="store_true", help="serve the durable single-server work queue")
    args = p.parse_args(argv)
    if sum((bool(args.task), args.sweep, args.consume)) != 1:
        p.error("give exactly one of --task, --sweep, or --consume")
    # Parsed before any work starts, so a malformed payload is a usage error rather than a half-run task.
    try:
        payload: object = json.loads(args.payload)
    except json.JSONDecodeError as e:
        p.error(f"--payload is not valid JSON: {e}")
    if not isinstance(payload, dict):
        p.error("--payload must be a JSON object")
    # One asyncio.run for the whole command: database clients are bound to the event loop that made them, so
    # everything, including close_clients, must run inside this single loop.
    try:
        asyncio.run(_work(args.task, payload, consume=args.consume))  # pyright: ignore[reportUnknownArgumentType]  # checked to be a dict above
    except work.UnknownTaskError as e:
        p.error(str(e))
    return 0


async def _work(task: str | None, payload: dict[str, object], *, consume: bool = False) -> None:
    """Run the named task in this process, or every sweeper when no task is named."""
    store, files = Store(), get_files()
    try:
        # Each job execution is a fresh process, possibly against a database no web instance has indexed yet.
        await store.ensure_indexes()
        if consume:
            from personascore.general.backend.work.consumer import consume as serve  # noqa: PLC0415

            await serve(store)
        elif task:
            # Dispatch in this process: the job execution *is* the delivery, so queuing again would loop.
            await work.dispatch(task, payload)
        else:
            await work.run_sweepers()
    # Close the database clients while their event loop is still running (store.py binds them to it), and the file
    # store's HTTP sessions with them. Only the Cloud Storage store has sessions to close (the local one and test
    # fakes have no `close`), so it is looked up rather than added to the FileStore protocol.
    finally:
        await document_intake.close_quarantine()
        await close_clients()
        close_files = getattr(files, "close", None)
        if close_files is not None:
            await close_files()


if __name__ == "__main__":
    sys.exit(main())
