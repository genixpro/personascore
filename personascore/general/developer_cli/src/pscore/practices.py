"""Review navigable screen placement and measure the citation quality of a real research run."""

import json
import re
from pathlib import Path
from typing import Annotated

import typer

from pscore import env
from pscore.ui.scenes import load_scenes

design = typer.Typer(no_args_is_help=True, help="Inspect the screen inventory supporting docs/design/v1.md.")
evals = typer.Typer(no_args_is_help=True, help="Evaluate real research outputs independently of the offline test suite.")
BASELINE = Path("spikes/phase2/results/shape_reliability.json")


def placements(root: Path) -> dict[str, str]:
    """Read the IDs and routes owned by each frontend module."""
    pattern = re.compile(r'\bid:\s*"([^"]+)"\s*,\s*path:\s*"([^"]+)"')
    return dict(
        pair
        for path in sorted(root.glob("personascore/*/frontend/screens.ts"))
        for pair in pattern.findall(path.read_text())
    )


# A scene named `<screen>--<view>` is another view of a registered screen, such as one of its tabs.
VIEW_SEPARATOR = "--"


def coverage_problems(root: Path, scenes: list[str]) -> list[str]:
    """What the screens and their browser scenes lack, as screen and scene names.

    Every screen needs a scene of its own name, and a `<screen>--<view>` scene must name a registered screen. The
    browser gate captures each scene in both themes and at both widths and compares it with the last version
    (pscore/ui/baseline.py), so no reference images are kept.
    """
    expected = placements(root).keys() - {"home"}
    cases = set(scenes)
    orphans = {c for c in cases - expected if c.split(VIEW_SEPARATOR, 1)[0] not in expected}
    return sorted((expected - cases) | orphans)


@design.command(name="placements")
def show_placements() -> None:
    """List the live screen IDs and routes for a design review."""
    typer.echo(json.dumps(placements(env.REPO_ROOT), indent=2))


@design.command()
def check() -> None:
    """Check that registered screens and their reviewed browser cases cover each other."""
    cases = [scene.name for scene in load_scenes()]
    problems = coverage_problems(env.REPO_ROOT, cases)
    if problems:
        raise typer.BadParameter("Screen or browser case missing: " + ", ".join(problems))
    typer.echo(f"{len(cases)} screens and views each have a browser case.")


def grounding_rate(rows: list[dict]) -> float:
    """Return the fraction of text findings backed by a citation to that specific statement."""
    supported = total = 0
    for row in rows:
        if row.get("shape") != "text":
            continue
        statements = row.get("statements", 0)
        own = row.get("statements_with_a_citation_of_their_own", -1)
        if (
            "error" in row
            or not isinstance(statements, int)
            or not isinstance(own, int)
            or not 0 <= own <= statements
            or not statements
        ):
            raise ValueError("Evaluation contains a failed or invalid text run.")
        supported += own
        total += statements
    if not total:
        raise ValueError("No text research statements to evaluate.")
    return supported / total


def read_grounding_rate(path: Path, argument: str) -> float:
    """Read a saved result and identify its source if it cannot be evaluated."""
    try:
        rows = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
            raise ValueError("Expected a JSON array of evaluation results.")
        return grounding_rate(rows)
    except (ValueError, OSError) as exc:
        raise typer.BadParameter(f"{path.name}: {exc}", param_hint=argument) from exc


@evals.command("scorecard-quality")
def scorecard_quality(
    distances_only: Annotated[bool, typer.Option(help="Sweep distance cutoffs without grading the fixed rubrics.")] = False,
) -> None:
    """Run the paid scorecard evaluation and write .local/evals/scorecard-quality.json."""
    output = env.LOCAL_DIR / "evals" / "scorecard-quality.json"
    command = ["uv", "run", "python", "spikes/scorecards/calibration_eval.py", str(output)]
    if distances_only:
        command.append("--distances-only")
    raise typer.Exit(env.run(command))


@evals.command()
def run() -> None:
    """Run the paid Vertex research shape evaluation and write its counts under .local/evals."""
    folder = env.LOCAL_DIR / "evals"
    folder.mkdir(parents=True, exist_ok=True)
    raise typer.Exit(
        env.run(["uv", "run", "python", "spikes/phase2/shape_reliability.py", "4", str(folder / "candidate.json")])
    )


@evals.command()
def compare(
    candidate: Annotated[Path, typer.Argument(help="JSON results from pscore evals run.")],
    baseline: Annotated[
        Path | None, typer.Option(help="Saved results from the same case. Defaults to the release baseline.")
    ] = None,
) -> None:
    """Compare statement-level grounding against a saved release baseline and fail on regression."""
    before = read_grounding_rate(baseline or env.REPO_ROOT / BASELINE, "--baseline")
    after = read_grounding_rate(candidate, "candidate")
    typer.echo(f"Statements with their own citations: baseline {before:.1%}, candidate {after:.1%}")
    raise typer.Exit(int(after < before))
