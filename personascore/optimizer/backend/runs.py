# pyright: strict
"""Optimizations: pricing and starting one, and the background job that writes, judges and refines candidates.

An optimization is asked for by a route (`start_optimization`), which checks it may start, holds its price, records
it with a queued job, and queues the task. The task (`optimize_task`) does the work through
`execute_optimization`, which takes everything it touches as arguments so tests run it with a scripted model.

The work is a small evolutionary loop (docs/design/content-optimization.md):

1. each round the generator writes new candidates, from the goal alone at first and afterwards from the best so
   far with what the judges said would improve them;
2. every new candidate is graded once with every chosen scorecard, and code computes its score;
3. at the end the best few, and the founder's own version, are graded once more (the final check), and the winner
   is the best of those checked twice.

The final check is what keeps the result honest. The highest of many noisy scores overstates its candidate, so the
winner is never chosen on one grading: a candidate that was lucky once falls back when it is graded again, and the
founder's version is given the same second grading before the two are compared.

The task may be delivered more than once (personascore.general.backend.work). It takes a lease on its
optimization, and one whose job has already ended is left alone, so a second delivery does nothing. Every ending
is recorded on the job, the failures included, and what was not graded is given back when the job ends
(billing/usage.py, `settle`).
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Annotated, Protocol, Self

from pydantic import BaseModel, ConfigDict, Field, JsonValue, StringConstraints, model_validator

from personascore.general.backend.billing.usage import offer, reserve
from personascore.general.backend.config import Settings, get_settings
from personascore.general.backend.llm.errors import ModelUnavailable
from personascore.general.backend.llm.runtime import LlmRun
from personascore.general.backend.store import Store
from personascore.general.backend.store.formats import ContentFormatDefinition
from personascore.general.backend.store.jobs import Job
from personascore.general.backend.store.optimizations import (
    GOAL_MAX,
    MAX_SCORECARDS,
    NAME_MAX,
    Candidate,
    CandidateEvaluation,
    ContentOptimization,
    ContentOptimizationPlan,
    ContentOptimizationState,
    PinnedScorecardRevision,
    RepositoryOptimizationState,
    Standing,
)
from personascore.general.backend.store.projects import Project
from personascore.general.backend.store.score_selection import ScoreSelectionError, select_scorecards
from personascore.general.backend.store.scorecards import ScorecardRevision
from personascore.general.backend.store.wallet import Quote
from personascore.general.backend.work import enqueue, task
from personascore.general.backend.work.jobs import JobProgress, expire_lost_jobs
from personascore.ontology.backend.enums import CandidateOrigin, JobKind, OptimizationSize
from personascore.ontology.backend.ids import ScorecardRevisionId, new_id
from personascore.ontology.backend.scope import ProjectScope, WorkspaceScope
from personascore.ontology.backend.stored import now
from personascore.optimizer.backend.content import Content, check_content
from personascore.optimizer.backend.generating import SAID_MOST, Earlier, same, write
from personascore.optimizer.backend.judging import Subject, judge
from personascore.optimizer.backend.scoring import check_score, ranked, summary

log = logging.getLogger(__name__)

TASK = "optimizer.content_optimization"
FINALISTS = 3
"""How many of the best candidates are graded again in the final check."""
PARENTS = 3
"""How many of the best candidates so far the generator is shown when it writes the next round."""
CONCURRENCY = 8
"""How many gradings are asked for at once."""

OUTAGE = "The model could not be reached. Nothing is wrong with your content; try again in a few minutes."
UNEXPECTED = "Something went wrong while optimizing. Try again."
PROJECT_GONE = "The project was removed before the optimization ran."
CARD_GONE = "One of the optimization's scorecards could not be found."
NOTHING_WRITTEN = "No candidate that fits the format could be written. Loosen the format's limits, then try again."
NOTHING_JUDGED = "No candidate could be judged. Try again."
ALREADY_RUNNING = "An optimization is already under way for this project. Wait for it to finish."
CARD_TWICE = "The same scorecard is chosen twice."


@dataclass(frozen=True)
class Plan:
    """How much work one size of optimization does."""

    rounds: int
    per_round: int


SIZES: dict[OptimizationSize, Plan] = {
    OptimizationSize.quick: Plan(rounds=2, per_round=4),
    OptimizationSize.standard: Plan(rounds=3, per_round=5),
    OptimizationSize.thorough: Plan(rounds=5, per_round=6),
}


class OptimizationRefusedError(Exception):
    """An optimization may not start. The message says why, in words for the user."""


class ContentOptimizationRequest(BaseModel):
    """What the founder asked for in the wizard: everything an optimization is started from."""

    model_config = ConfigDict(extra="forbid", use_enum_values=True)

    request_id: str = Field(pattern=r"^[A-Za-z0-9_-]{1,64}$", description="The wizard's id for this request.")
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=NAME_MAX)] = Field(
        description='What to call the optimization: "Home page hero".'
    )
    goal: Annotated[str, StringConstraints(strip_whitespace=True, max_length=GOAL_MAX)] = Field(
        default="", description="What the content should achieve, in the founder's words."
    )
    format: ContentFormatDefinition = Field(description="The format every candidate must fit.")
    scorecard_revision_ids: list[ScorecardRevisionId] = Field(
        min_length=1, max_length=MAX_SCORECARDS, description="The scorecards that judge the candidates."
    )
    size: OptimizationSize = Field(default=OptimizationSize.standard, description="How much work to do.")
    starting: dict[str, JsonValue] | None = Field(
        default=None, description="The founder's current version, scored beside the candidates; null for none."
    )
    quote_id: str | None = Field(default=None, max_length=64, description="The quote the founder confirmed.")

    @model_validator(mode="after")
    def _each_scorecard_once(self) -> Self:
        """A scorecard chosen twice would count twice in every score."""
        if len(set(self.scorecard_revision_ids)) != len(self.scorecard_revision_ids):
            raise ValueError(CARD_TWICE)
        return self


# ---------------------------------------------------------------------------- pricing and starting


@dataclass(frozen=True)
class Terms:
    """What an optimization will be judged by and cost, resolved the same way to price it and to start it."""

    cards: list[PinnedScorecardRevision]
    subject: str
    gradings: int


def planned_gradings(scorecards: int, size: OptimizationSize, *, has_starting: bool) -> int:
    """The most gradings an optimization of this size can make with this many scorecards.

    Every candidate is graded once with every scorecard: each round's new candidates, and the founder's version
    if there is one. The final check then grades the finalists, and the founder's version, once more.
    """
    plan = SIZES[size]
    own = int(has_starting)
    candidates = plan.rounds * plan.per_round + own
    return scorecards * (candidates + FINALISTS + own)


async def resolve_terms(
    store: Store, scope: ProjectScope, scorecard_revision_ids: list[str], size: OptimizationSize, *, has_starting: bool
) -> Terms:
    """The chosen scorecards as they are now, and what the optimization would cost.

    Raises OptimizationRefusedError when a scorecard is missing, archived, superseded by a newer revision or chosen
    twice: the same rule a page's scoring run selects its cards by (store/score_selection.py).
    """
    if len(scorecard_revision_ids) > MAX_SCORECARDS:
        raise OptimizationRefusedError(f"Choose at most {MAX_SCORECARDS} scorecards.")
    try:
        chosen = await select_scorecards(store, scope, scorecard_revision_ids)
    except ScoreSelectionError as e:
        raise OptimizationRefusedError(str(e)) from e
    cards = [PinnedScorecardRevision(scorecard_revision_id=c.id, name=c.name) for c in chosen]
    own = "with" if has_starting else "without"
    revision_ids = "+".join(card.scorecard_revision_id for card in cards)
    subject = f"optimize {OptimizationSize(size).value} {revision_ids} {own} a starting version"
    return Terms(cards, subject, planned_gradings(len(cards), size, has_starting=has_starting))


async def price(
    store: Store,
    settings: Settings,
    scope: ProjectScope,
    scorecard_revision_ids: list[str],
    size: OptimizationSize,
    *,
    has_starting: bool,
) -> Quote:
    """A quote for an optimization with these scorecards and this size: the most it can cost."""
    terms = await resolve_terms(store, scope, scorecard_revision_ids, size, has_starting=has_starting)
    pinned = [c.scorecard_revision_id for c in terms.cards]
    return await offer(
        store, settings, scope, "optimize", terms.subject, scorecard_revision_ids=pinned, gradings=terms.gradings
    )


async def start_optimization(
    store: Store, settings: Settings, project: Project, user_id: str, request: ContentOptimizationRequest
) -> tuple[ContentOptimization, Job]:
    """Record an optimization, hold its price and queue its job. A repeated request returns the one it started.

    Raises OptimizationRefusedError when the founder's version does not fit the format, a scorecard cannot be used,
    one is already under way, or the workspace has used the day's optimizations; and BillingConflictError when
    the quote is stale or the workspace has too few scores.
    """
    scope = project.scope
    existing = await store.content_optimizations.for_request(scope, request.request_id)
    job = await store.jobs.get(scope, existing.job_id) if existing else None
    if existing and job:
        return existing, job
    size = OptimizationSize(request.size)
    # Everything that can refuse the start is checked before the price is held, so a refusal costs nothing.
    starting: Content | None = None
    if request.starting is not None:
        starting, problems = check_content(request.format.fields, request.starting)
        if problems:
            raise OptimizationRefusedError("Your current version does not fit the format. " + " ".join(problems))
    terms = await resolve_terms(store, scope, list(request.scorecard_revision_ids), size, has_starting=starting is not None)
    # An optimization left unfinished by a restart must not block the project for ever.
    await expire_lost_jobs(store, scope)
    if await store.jobs.count_active(scope, JobKind.content_optimization):
        raise OptimizationRefusedError(ALREADY_RUNNING)
    cap = settings.max_optimizations_per_day
    if await store.content_optimizations.count_since(scope.workspace, now() - timedelta(hours=24)) >= cap:
        raise OptimizationRefusedError(
            f"This workspace has started {cap} optimizations in the last 24 hours, the most it can. Try again later."
        )
    quote = await reserve(
        store,
        settings,
        scope,
        "optimize",
        terms.subject,
        tier="standard",
        quote_id=request.quote_id,
        scorecard_revision_ids=[c.scorecard_revision_id for c in terms.cards],
        gradings=terms.gradings,
    )
    optimization_id = new_id("opt")
    own = (
        Candidate(
            id=new_id("cand"),
            workspace_id=scope.workspace_id,
            project_id=scope.project_id,
            optimization_id=optimization_id,
            round=0,
            origin=CandidateOrigin.starting,
            idea="Your version",
            content=starting,
        )
        if starting is not None
        else None
    )
    plan = SIZES[size]
    # The quote id doubles as the job id (billing/usage.py), so the hold and the job settle together.
    job = Job(
        id=quote.job_id,
        quote_id=quote.id,
        workspace_id=scope.workspace_id,
        project_id=scope.project_id,
        kind=JobKind.content_optimization,
        target_id=optimization_id,
        total=terms.gradings,
        created_by=user_id,
    )
    optimization = ContentOptimization(
        id=optimization_id,
        workspace_id=scope.workspace_id,
        project_id=scope.project_id,
        job_id=job.id,
        request_id=request.request_id,
        name=request.name,
        goal=request.goal,
        format=request.format,
        cards=terms.cards,
        size=size,
        rounds=plan.rounds,
        per_round=plan.per_round,
        finalists=FINALISTS,
        model=quote.model,
        effort=quote.effort,
        baseline_candidate_id=own.id if own else None,
        created_by=user_id,
    )
    # The job first: an optimization without one could never be shown as started or failed.
    await store.jobs.insert(scope, job)
    await store.content_optimizations.insert(scope, optimization)
    if own is not None:
        await store.candidates.insert(scope, own)
    await store.events.append(scope.project_id, ["content_optimizations", "jobs"])
    payload = {"workspace_id": scope.workspace_id, "project_id": scope.project_id, "optimization_id": optimization_id}
    await enqueue(TASK, payload, dedupe=optimization_id)
    return optimization, job


# ---------------------------------------------------------------------------- the job


@dataclass(frozen=True)
class Workbench:
    """Everything an optimization's work touches outside its own records, so a test can hand in a scripted model."""

    store: Store
    llm: LlmRun
    settings: Settings


@dataclass
class _Tally:
    """How many gradings have been delivered so far, shared by the gradings running at once."""

    done: int = 0
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    # Set by the first grading to find the model down, so the rest stop asking instead of each retrying for itself.
    outage: ModelUnavailable | None = None


class OptimizationFailedError(ValueError):
    """The optimization cannot go on. The message is the reason shown to the user."""


async def execute_optimization(bench: Workbench, scope: ProjectScope, optimization_id: str) -> None:
    """Do a queued optimization's work. Every ending is recorded on the job; nothing is raised for a retry."""
    store = bench.store
    optimization = await store.content_optimizations.get(scope, optimization_id)
    job = await store.jobs.get(scope, optimization.job_id) if optimization else None
    # Not there (the project was reset), or already finished or expired: a repeated delivery has nothing to do.
    if optimization is None or job is None or not job.active:
        return
    progress = JobProgress(store, job, bench.llm)
    try:
        await _execute(bench, scope, optimization, progress)
    except OptimizationFailedError as e:
        await progress.fail(str(e))
    except ModelUnavailable:
        log.warning("optimization %s stopped: the model is unavailable", optimization_id)
        await progress.fail(OUTAGE)
    except Exception:
        log.exception("optimization %s failed", optimization_id)
        await progress.fail(UNEXPECTED)


async def _scorecards(store: Store, scope: ProjectScope, optimization: ContentOptimization) -> list[ScorecardRevision]:
    """The scorecard revisions fixed at the start, in the order they were chosen."""
    found: list[ScorecardRevision] = []
    for pinned in optimization.cards:
        # Revisions are never deleted, so a missing one is not an edit.
        card = await store.scorecards.get(scope, pinned.scorecard_revision_id)
        if card is None:
            raise OptimizationFailedError(CARD_GONE)
        found.append(card)
    return found


def _earlier(candidates: list[Candidate]) -> list[Earlier]:
    """The best candidates so far as the generator is shown them, each with what would improve it most."""
    shown: list[Earlier] = []
    for c in ranked(candidates)[:PARENTS]:
        # The improvements for the questions it scored lowest on, each said once.
        notes = sorted((q for g in c.gradings for q in g.criterion_results), key=lambda q: q.score)
        said = list(dict.fromkeys(q.improvement for q in notes))[:SAID_MOST]
        shown.append(Earlier(content=c.content, score=c.score or 0, said=said))
    return shown


async def _execute(bench: Workbench, scope: ProjectScope, optimization: ContentOptimization, progress: JobProgress) -> None:
    store = bench.store
    project = await store.projects.get(WorkspaceScope(workspace_id=scope.workspace_id), scope.project_id)
    if project is None:
        raise OptimizationFailedError(PROJECT_GONE)
    # The scorecards are read once, so every candidate in every round meets the same questions.
    cards = await _scorecards(store, scope, optimization)
    state = RepositoryOptimizationState(optimization, store.content_optimizations, store.candidates)
    await optimize_content(bench.llm, project, optimization, cards, state, progress=progress)
    await progress.finish()


class OptimizationProgress(Protocol):
    """Report the progress of an optimizer loop without choosing its execution mode."""

    async def start(self, stage: str) -> None:
        """Report the first stage of work."""

    async def set(self, **fields: object) -> None:
        """Report a stage or increment the progress tally."""


async def optimize_content(
    llm: LlmRun,
    project: Project,
    optimization: ContentOptimizationPlan,
    cards: list[ScorecardRevision],
    state: ContentOptimizationState,
    *,
    progress: OptimizationProgress,
) -> None:
    """Write, grade and refine content against the same pinned scorecards on both surfaces."""
    scope = optimization.scope
    tally = _Tally()
    rounds = optimization.rounds
    await progress.start(f"Round 1 of {rounds}: writing candidates")

    async def judged(candidates: list[Candidate], check: int) -> None:
        await _judge_all(llm, state, optimization, cards, candidates, check=check, tally=tally, progress=progress)

    for n in range(1, rounds + 1):
        # Round one's stage was set when the job started.
        if n > 1:
            await progress.set(stage=f"Round {n} of {rounds}: writing candidates")
        so_far = await state.candidates()
        written = await write(
            llm,
            optimization.format,
            goal=optimization.goal,
            brief=project.product.description,
            count=optimization.per_round,
            earlier=_earlier(so_far),
            seen={same(c.content) for c in so_far},
            model=optimization.model,
            effort=optimization.effort,
        )
        # The founder's version alone is nothing to choose between; later rounds may come up short and go on.
        if not written and n == 1:
            raise OptimizationFailedError(NOTHING_WRITTEN)
        shown = ranked(so_far)[:PARENTS]
        new = [
            Candidate(
                id=new_id("cand"),
                workspace_id=scope.workspace_id,
                project_id=scope.project_id,
                optimization_id=optimization.id,
                round=n,
                origin=CandidateOrigin.refined if shown else CandidateOrigin.fresh,
                parent_ids=[c.id for c in shown],
                idea=w.idea,
                content=w.content,
            )
            for w in written
        ]
        for candidate in new:
            await state.append(candidate)
        await progress.set(stage=f"Round {n} of {rounds}: judging {len(new)} candidates")
        # The founder's version is judged with the first round, so it is on the board from the start.
        await judged(new + [c for c in so_far if not c.gradings and n == 1], 1)
        best = ranked(await state.candidates())
        leader = best[0] if best else None
        await state.standing(
            Standing(
                rounds_done=n, best_candidate_id=leader.id if leader else None, best_score=leader.score if leader else None
            )
        )

    everyone = await state.candidates()
    finalists = ranked(everyone)[: optimization.finalists]
    if not finalists:
        raise OptimizationFailedError(NOTHING_JUDGED)
    # The founder's version is checked again whether or not it is among the best, so the comparison is like for like.
    own = [c for c in everyone if c.id == optimization.baseline_candidate_id and c.score is not None and c not in finalists]
    await progress.set(stage="Final check: judging the best again")
    await judged(finalists + own, 2)

    everyone = await state.candidates()
    # Only a candidate graded twice can win; if the check produced no second score at all, the first scores stand.
    checked = [c for c in everyone if len(c.check_scores) > 1]
    best = ranked(checked) or ranked(everyone)
    await state.standing(
        Standing(
            rounds_done=rounds, best_candidate_id=best[0].id, best_score=best[0].score, final_check_completed=bool(checked)
        )
    )
    # Fewer gradings than planned were needed (a short round, a grading with no usable answer): the bar ends full.
    await progress.set(total=tally.done)


async def _judge_all(
    llm: LlmRun,
    state: ContentOptimizationState,
    optimization: ContentOptimizationPlan,
    cards: list[ScorecardRevision],
    candidates: list[Candidate],
    *,
    check: int,
    tally: _Tally,
    progress: OptimizationProgress,
) -> None:
    """Grade each of these candidates once with every scorecard, storing each candidate's result as it completes."""
    gate = asyncio.Semaphore(CONCURRENCY)

    async def one(card: ScorecardRevision, candidate: Candidate) -> CandidateEvaluation | None:
        async with gate:
            # Another grading already found the model down: asking again would only wait out its retries.
            if tally.outage is not None:
                raise tally.outage
            subject = Subject(format=optimization.format, goal=optimization.goal, content=candidate.content)
            try:
                return await judge(
                    llm,
                    subject,
                    card,
                    check=check,
                    model=optimization.model,
                    effort=optimization.effort,
                )
            except ModelUnavailable as e:
                tally.outage = e
                raise

    async def whole(candidate: Candidate) -> None:
        answers = await asyncio.gather(*(one(card, candidate) for card in cards), return_exceptions=True)
        # A grading with no usable answer returns None; one whose call failed returns the failure.
        made = [a for a in answers if a is not None and not isinstance(a, BaseException)]
        failed = next((a for a in answers if isinstance(a, BaseException)), None)
        score = None if failed else check_score(optimization.cards, made)
        scores = [*candidate.check_scores, *([score] if score is not None else [])]
        totals = summary(scores)
        # What was delivered is kept even when another scorecard's call failed: it was answered, and it is charged.
        evaluated = Candidate.model_validate(
            {
                **candidate.model_dump(),
                "gradings": [*candidate.gradings, *made],
                "check_scores": scores,
                "score": totals[0] if totals else None,
                "low": totals[1] if totals else None,
                "high": totals[2] if totals else None,
            }
        )
        await state.evaluated(evaluated)
        # Count answers only after the adapter has accepted the validated result.
        async with tally.lock:
            tally.done += len(made)
            await progress.set(done=tally.done)
        if failed is not None:
            raise failed

    results = await asyncio.gather(*(whole(c) for c in candidates), return_exceptions=True)
    for result in results:
        if isinstance(result, BaseException):
            raise result


@task(TASK)
async def optimize_task(workspace_id: str, project_id: str, optimization_id: str) -> None:
    """The queued task: run `execute_optimization` with the real model, under a lease on the optimization."""
    store, settings = Store(), get_settings()
    scope = ProjectScope(workspace_id=workspace_id, project_id=project_id)
    optimization = await store.content_optimizations.get(scope, optimization_id)
    if optimization is None:
        return
    async with store.leases.hold(f"optimization:{optimization_id}") as held:
        # Someone else is already working on it: a duplicate delivery.
        if held is None:
            return
        llm = LlmRun(store, workspace_id=workspace_id, project_id=project_id, job_id=optimization.job_id)
        try:
            await execute_optimization(Workbench(store, llm, settings), scope, optimization_id)
        finally:
            await llm.aclose()
