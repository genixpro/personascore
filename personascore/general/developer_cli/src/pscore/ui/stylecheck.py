"""The web app's CSS rules: Stylelint's findings, and custom properties that nothing defines.

Stylelint (configured in .stylelintrc.json) requires design tokens for colours, font sizes and families,
radii, shadows, layers and spacing. Its findings are ratcheted like ruff's and Oxlint's
(quality-baseline.toml, `stylelint`): older files may keep the typed values they had when the rule
arrived, new ones may not, and the counts only go down.

Separately, every `var(--name)` in the app's CSS must name a custom property some CSS file defines, one
the app sets from script, or one React Aria sets on its elements.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from pscore.core.ratchet import Finding

# The check's name in quality-baseline.toml and in `pscore analyze baseline`.
CHECK = "stylelint"
# Custom properties that are set at run time rather than declared in CSS.
RUNTIME_PROPERTIES = frozenset(
    {
        "--trigger-width",  # React Aria: the width of a Select's or ComboBox's trigger, on its popover
        "--trigger-anchor-point",  # React Aria: where a popover's trigger is
        "--visual-viewport-height",  # React Aria: the visible height, on modal overlays
        "--page-height",  # React Aria: the document's height, on modal overlays
    }
)
# A custom property declaration (`--ps-x: ...`). Deliberately loose: it may also match inside a comment,
# which can only hide a missing definition, never report a false one.
_DEFINE = re.compile(r"(--[a-zA-Z0-9-]+)\s*:")
_USE = re.compile(r"var\(\s*(--[a-zA-Z0-9-]+)")
# A quoted custom property name in TypeScript, for example a style object key or a setProperty argument.
_SET_FROM_SCRIPT = re.compile(r"""["'](--[a-zA-Z0-9-]+)["']""")


def parse_report(report: str, root: Path) -> list[Finding]:
    """Stylelint's JSON report as findings, with paths relative to the repository."""
    found: list[Finding] = []
    for result in json.loads(report or "[]"):
        source = Path(result["source"])
        # Stylelint reports absolute paths; the ratchet keys its counts by repository-relative path.
        rel = source.relative_to(root).as_posix() if source.is_absolute() else source.as_posix()
        # A file-level problem can come without a line; 0 keeps it countable.
        found.extend(Finding(CHECK, rel, int(w.get("line", 0)), w["rule"], w["text"]) for w in result.get("warnings", []))
    return found


SKIP = frozenset({"node_modules", ".venv", "developer_cli"})


def _ours(path: Path) -> bool:
    """A file of the web app, not of a dependency or the CLI's own environment."""
    return not SKIP.intersection(path.parts)


def css_files(app: Path) -> list[Path]:
    """The app's stylesheets."""
    return sorted(p for p in app.rglob("*.css") if _ours(p))


def undefined_variables(app: Path) -> list[str]:
    """`file:line: ...` for every var() whose custom property nothing defines."""
    # Collect every definition first, across all files: a property defined in one stylesheet (tokens.css)
    # is used in many others.
    defined = set(RUNTIME_PROPERTIES)
    for css in css_files(app):
        defined.update(_DEFINE.findall(css.read_text()))
    for script in [*app.rglob("*.tsx"), *app.rglob("*.ts")]:
        if _ours(script):
            defined.update(_SET_FROM_SCRIPT.findall(script.read_text()))
    missing: list[str] = []
    for css in css_files(app):
        # Relative to the repository root (the parent of personascore/), so the paths match the other gates' output.
        rel = css.relative_to(app.parent).as_posix()
        for number, line in enumerate(css.read_text().splitlines(), start=1):
            missing.extend(
                f"{rel}:{number}: var({name}) is not defined anywhere; use a token from tokens.json"
                for name in _USE.findall(line)
                if name not in defined
            )
    return missing


# The visual system (docs/design/visual-system.md): surfaces and shadows come from the kit, and red keeps its three
# meanings. The kit's own stylesheets and the tokens are where these are defined, so they are exempt.
KIT = ("general/frontend/ui/", "general/frontend/styles/")
# Fills that make a surface: the page, the sidebar's frame, a card and the paper sheet. A screen that needs one asks
# the kit for it (a Panel, a featured Panel, a Sheet) instead of painting it, so cards look the same everywhere. An
# inset is a fill inside a card (a well, the ground behind a portrait), so a screen may use it.
SURFACE_TOKENS = frozenset({"surface", "frame", "raised", "sheet"})
_SURFACE_FILL = re.compile(r"\bbackground(?:-color)?\s*:[^;}]*var\(\s*--ps-([a-z0-9-]+)")
_SHADOW = re.compile(r"\bbox-shadow\s*:(?!\s*none\b)")
# Each red, with where it may be used and what it is kept for. The sheet's red pen also marks sheets drawn outside
# the kit (the score result and the revision review), which live beside their screens in scorecards/.
RED_TOKENS: dict[str, tuple[tuple[str, ...], str]] = {
    "high": (("general/frontend/ui/display/Chips.css",), "High severity chips"),
    "on-high": (("general/frontend/ui/display/Chips.css",), "High severity chips"),
    "danger": (("general/frontend/ui/controls/Button.css",), "the danger button"),
    "sheet-pen": (("general/frontend/ui/paper/", "scorecards/frontend/"), "the reviewer's pen on a sheet"),
}
_TOKEN = re.compile(r"var\(\s*--ps-([a-z0-9-]+)")


def visual_system_violations(app: Path) -> list[str]:
    """`file:line: ...` for every screen surface or shadow drawn outside the kit, and every red used out of place."""
    problems: list[str] = []
    for css in css_files(app):
        inside = css.relative_to(app).as_posix()
        rel = css.relative_to(app.parent).as_posix()
        in_kit = inside.startswith(KIT)
        for number, line in enumerate(css.read_text().splitlines(), start=1):
            if not in_kit:
                problems.extend(
                    f"{rel}:{number}: background from var(--ps-{name}): surfaces come from the kit"
                    for name in _SURFACE_FILL.findall(line)
                    if name in SURFACE_TOKENS
                )
                if _SHADOW.search(line):
                    problems.append(f"{rel}:{number}: box-shadow: shadows come from the kit")
            # The tokens themselves are defined in styles/, where one red may name another.
            for name in [] if inside.startswith(KIT[1]) else _TOKEN.findall(line):
                if name in RED_TOKENS and not inside.startswith(RED_TOKENS[name][0]):
                    problems.append(f"{rel}:{number}: var(--ps-{name}) is kept for {RED_TOKENS[name][1]}")
    return problems


# Motion (docs/design/visual-system.md): every timing and curve comes from the motion tokens, so the app moves on
# one scale, and a stylesheet that moves anything says what happens for people who ask for reduced motion. `linear`
# and `steps()` are allowed: they are mechanical, not a choice of feel. The tokens themselves are defined in styles/.
_MOTION_DECLARATION = re.compile(r"\b(?:transition|animation)(?:-[a-z-]+)?\s*:([^;}]*)")
# A time, standing alone: not inside a name such as `in-2s` or a var(--ps-duration-…) reference.
_TIME = re.compile(r"(?<![\w-])(\d*\.?\d+m?s)\b")
_CURVE = re.compile(r"(?<![\w-])(cubic-bezier\(|ease(?:-in-out|-in|-out)?(?![\w-]))")
_MOVES = re.compile(r"\b(?:transition|animation)(?:-name)?\s*:(?!\s*none\b)")
_REDUCED_MOTION = "prefers-reduced-motion"


def motion_violations(app: Path) -> list[str]:
    """`file:line: ...` for every literal timing or curve in motion, and every moving stylesheet without a reduced rule."""
    problems: list[str] = []
    for css in css_files(app):
        inside = css.relative_to(app).as_posix()
        if inside.startswith(KIT[1]):
            continue
        rel = css.relative_to(app.parent).as_posix()
        text = css.read_text()
        first_move = 0
        for number, line in enumerate(text.splitlines(), start=1):
            if not first_move and _MOVES.search(line):
                first_move = number
            for value in _MOTION_DECLARATION.findall(line):
                # var(--ps-…) names hold words like `ease-out`; only the literal text is judged.
                literal = re.sub(r"var\([^)]*\)", "", value)
                problems.extend(
                    f"{rel}:{number}: {time}: timings come from the motion tokens (duration-*, delay-*)"
                    for time in _TIME.findall(literal)
                )
                problems.extend(
                    f"{rel}:{number}: {curve}: curves come from the motion tokens (ease-*)"
                    for curve in _CURVE.findall(literal)
                )
        if first_move and _REDUCED_MOTION not in text:
            problems.append(f"{rel}:{first_move}: moves without a prefers-reduced-motion rule in this stylesheet")
    return problems
