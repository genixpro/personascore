# pyright: strict
"""Run the paid scorecard calibration evaluation separately from offline tests."""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from itertools import product
from pathlib import Path

from personascore.general.backend.llm.runtime import LlmRun
from personascore.general.backend.store.scorecards import Anchor
from personascore.scorecards.backend.calibration import (
    COSINE_FLOOR,
    PASS_SCORE,
    WORD_FLOOR,
    assess,
    cosine_distance,
    word_distance,
)
from personascore.scorecards.backend.rubrics import FIRST_IMPRESSION, META_CRITERIA

# Hand-labeled adjacent cases. Shared terms are intentional in the good examples: context may stay the same.
TRAIN = (
    (
        False,
        "A named customer reports good results. The page has a testimonial.",
        "A named customer reports great results. The page has a testimonial.",
    ),
    (
        False,
        "The case study gives a measured outcome without a baseline.",
        "The customer story quantifies the result but leaves out the starting point.",
    ),
    (False, "A trial needs a credit card and an email address.", "A trial needs a credit card and an email address."),
    (
        False,
        "Pricing starts at twenty dollars per seat. The estimate excludes onboarding.",
        "The starting price is twenty dollars per seat. Onboarding is outside the estimate.",
    ),
    (
        False,
        "The dashboard can be requested from the sales team.",
        "To see the dashboard a prospective buyer must reach out to sales.",
    ),
    (
        True,
        (
            "The page names a company that uses the product. No available artifact connects it to the claim about "
            "reduced waiting time."
        ),
        (
            "A support lead quantifies waiting time after switching. The case study identifies the queue and "
            "reporting interval but leaves out the old figure."
        ),
    ),
    (
        True,
        (
            "A demo requires a form with five mandatory fields. The site does not give a sample for readers who "
            "skip that form."
        ),
        (
            "A recorded walkthrough opens before any signup. Its captions disclose which screens are illustrative "
            "rather than running on live data."
        ),
    ),
    (
        True,
        (
            "A pricing page gives a starting fee but omits the unit charged. Readers cannot tell how the cost will "
            "change with headcount."
        ),
        (
            "A worked estimate shows the cost for ten seats. It tells buyers that onboarding is a separate charge, "
            "whose amount still requires a quote."
        ),
    ),
    (
        True,
        (
            "The security page says the service is encrypted at rest. The site gives no separate explanation of how "
            "customers control the keys."
        ),
        (
            "A setup guide shows how an administrator delegates use of a customer-managed key. It states which data "
            "paths remain outside that option."
        ),
    ),
    (
        True,
        "A user can export reports as a spreadsheet. They would have to rebuild relationships between reports manually.",
        (
            "The product exports records with stable IDs and a table of relationships. An example shows what an "
            "administrator can reconstruct with them."
        ),
    ),
)
HOLDOUT = (
    (
        False,
        "The reviewer says refunds are easy. The process is described as painless.",
        "The reviewer describes an effortless refund. They found the process easy.",
    ),
    (
        False,
        "The page refers to dozens of teams. It offers no named example.",
        "There are references to tens of teams. No customer is identified.",
    ),
    (
        False,
        "The program offers a free sandbox for testing sample records.",
        "Readers can use the complimentary sandbox to try sample records.",
    ),
    (
        True,
        "A feature list mentions exports and shows where to click. There is no sample output for readers to inspect.",
        "A sample export lists column types and supplies realistic rows. It shows which data is redacted before sharing.",
    ),
    (
        True,
        "A logo strip attributes use to three enterprises. It never says which part of the service those companies use.",
        (
            "A report describes one enterprise's rollout and reports the outcome. The sample size and measurement "
            "period are visible next to the result."
        ),
    ),
    (
        True,
        (
            "An onboarding guide describes the first four setup steps in an ordinary workspace. It is silent when a "
            "required permission is unavailable."
        ),
        (
            "A decision tree follows both successful and blocked setup attempts. Each branch states what the "
            "operator can verify and where to seek help."
        ),
    ),
)


async def measure(llm: LlmRun, pairs: tuple[tuple[bool, str, str], ...]) -> list[tuple[bool, float, float]]:
    """Measure both distances on each labeled pair using the production embedding model."""
    rows: list[tuple[bool, float, float]] = []
    for good, left, right in pairs:
        a, b = await asyncio.gather(llm.embed_for_similarity(left), llm.embed_for_similarity(right))
        rows.append((good, word_distance(left, right), cosine_distance(a, b)))
    return rows


def confusion(rows: list[tuple[bool, float, float]], word: float, cosine: float) -> tuple[int, int]:
    """Count retained good pairs and rejected bad pairs for the combined rule."""
    retained = sum(good and w >= word and c >= cosine for good, w, c in rows)
    rejected = sum(not good and (w < word or c < cosine) for good, w, c in rows)
    return retained, rejected


def choose_floors(rows: list[tuple[bool, float, float]]) -> tuple[float, float]:
    """Maximize bad-pair rejection while retaining at least 95% of good pairs."""
    candidates = product((0.15, 0.20, 0.25, 0.30), (0.02, 0.04, 0.06, 0.08))
    good_count = sum(good for good, _, _ in rows)
    ranked: list[tuple[int, int, float, float]] = []
    for word, cosine in candidates:
        retained, rejected = confusion(rows, word, cosine)
        if retained >= good_count * 0.95:
            ranked.append((rejected, retained, -word, -cosine))
    # A distance rule that rejects sound anchors cannot ship.
    if not ranked:
        raise ValueError("No threshold retained 95% of good anchor pairs")
    _, _, word, cosine = max(ranked)
    return -word, -cosine


async def evaluate(output: Path, *, distances_only: bool) -> None:
    """Record distances, the holdout result and a live review of the built-in rubric."""
    llm = LlmRun()
    passed = True
    try:
        train = await measure(llm, TRAIN)
        holdout = await measure(llm, HOLDOUT)
        word, cosine = choose_floors(train)
        report: dict[str, object] = {
            "model": "gemini-embedding-001",
            "word_floor": word,
            "cosine_floor": cosine,
            "train": train,
            "holdout": holdout,
            "holdout_confusion": confusion(holdout, word, cosine),
        }
        # The fixed examples must pass the same checks as generated ones.
        if not distances_only:
            context = "Judge the first impression a prospective buyer would get from an unfamiliar product website."
            first = await assess(llm, llm.settings.model_analysis, FIRST_IMPRESSION, context, 1, cache={})
            meta = await assess(
                llm, llm.settings.model_analysis, META_CRITERIA, "A rubric for reviewing rubrics.", 1, cache={}
            )
            weak = [
                c.model_copy(update={"anchors": [Anchor(score=a.score, text="It looks good.") for a in c.anchors]})
                for c in FIRST_IMPRESSION
            ]
            bad = await assess(llm, llm.settings.model_analysis, weak, context, 1, cache={})
            report.update(
                first_impression=first.model_dump(), meta_self_check=meta.model_dump(), weak_rubric=bad.model_dump()
            )
            retained, rejected = confusion(holdout, word, cosine)
            # A release uses the measured floors and must separate the strong/weak controls.
            passed = (
                (word, cosine) == (WORD_FLOOR, COSINE_FLOOR)
                and retained == sum(good for good, _, _ in holdout)
                and rejected == sum(not good for good, _, _ in holdout)
                and all(r.score is not None and r.score >= PASS_SCORE and not r.issues for r in (first, meta))
                and bad.score is not None
                and bad.score < PASS_SCORE
                and bool(bad.issues)
            )
        await asyncio.to_thread(_write_report, output, report)
    finally:
        await llm.aclose()
    if not passed:
        raise SystemExit("Scorecard calibration evaluation failed. Inspect the report.")


def _write_report(output: Path, report: dict[str, object]) -> None:
    """Write the reproducible evaluation result outside the offline test suite."""
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2) + "\n")
    sys.stdout.write(f"{output}\n")


def main() -> None:
    """Run the paid evaluation from pscore."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--distances-only", action="store_true")
    args = parser.parse_args()
    asyncio.run(evaluate(args.output, distances_only=args.distances_only))


if __name__ == "__main__":
    main()
