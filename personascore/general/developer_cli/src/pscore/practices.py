"""Review navigable screen placement and measure the citation quality of a real research run."""

import json
import re
from pathlib import Path
from typing import Annotated

import typer

from pscore import env
from pscore.ui.scenes import load_scenes

design = typer.Typer(help="Inspect the screen inventory supporting docs/design/v1.md.")
evals = typer.Typer(help="Evaluate real research outputs independently of the offline test suite.")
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


def missing_references(root: Path, extra: frozenset[str] = frozenset()) -> list[str]:
    """Require both themes and viewports for each destination and each `extra` scene; home redirects to projects."""
    return [
        f"{name}-{theme}-{width}.png"
        for name in sorted((placements(root).keys() - {"home"}) | extra)
        for theme in ("dark", "light")
        for width in (1440, 390)
        if not (root / "docs/ui-snapshots" / f"{name}-{theme}-{width}.png").is_file()
    ]


def coverage_problems(root: Path, scenes: list[str]) -> list[str]:
    """What the screens and their browser scenes lack, screens and scenes first, then references.

    Every screen needs a scene of its own name; a `<screen>--<view>` scene must name a registered screen; and
    every scene needs its four references.
    """
    expected = placements(root).keys() - {"home"}
    cases = set(scenes)
    views = frozenset(c for c in cases if VIEW_SEPARATOR in c)
    orphans = {c for c in cases - expected if c.split(VIEW_SEPARATOR, 1)[0] not in expected}
    return sorted((expected - cases) | orphans) + missing_references(root, views - orphans)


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
        raise typer.BadParameter("Screen or screenshot missing: " + ", ".join(problems))
    typer.echo(f"{len(cases)} screens and views have a browser case and four reference images each.")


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
    candidate: Path, baseline: Annotated[Path, typer.Option(help="Saved result from the same case.")] = BASELINE
) -> None:
    """Compare statement-level grounding against a saved release baseline and fail on regression."""
    try:
        before, after = (grounding_rate(json.loads(path.read_text())) for path in (baseline, candidate))
    except (ValueError, OSError) as exc:
        raise typer.BadParameter(str(exc)) from exc
    typer.echo(f"Statements with their own citations: baseline {before:.1%}, candidate {after:.1%}")
    raise typer.Exit(int(after < before))
