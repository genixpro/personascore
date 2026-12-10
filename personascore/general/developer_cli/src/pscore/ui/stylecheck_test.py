"""The CSS rules: Stylelint's report as ratchet findings, and undefined custom properties."""

import json

import pytest

from pscore.ui import stylecheck as sc

# Stylelint's report and CSS files in tmp_path; Stylelint itself is not run.
pytestmark = pytest.mark.unit


def test_stylelint_warnings_become_findings_with_repository_paths(tmp_path):
    report = json.dumps(
        [
            {
                "source": str(tmp_path / "personascore/ui/Button.css"),
                "warnings": [{"line": 3, "rule": "color-no-hex", "text": 'Disallowed hex color "#fff"'}],
            },
            {"source": str(tmp_path / "personascore/ui/Clean.css"), "warnings": []},
        ]
    )
    [finding] = sc.parse_report(report, tmp_path)
    assert (finding.check, finding.path, finding.line, finding.rule) == (
        "stylelint",
        "personascore/ui/Button.css",
        3,
        "color-no-hex",
    )


def test_undefined_custom_properties_are_found(tmp_path):
    app = tmp_path / "personascore"
    (app / "ui").mkdir(parents=True)
    (app / "ui" / "tokens.css").write_text(":root { --ps-ink: #000; --ps-edge: #ccc; }")
    (app / "ui" / "Shell.tsx").write_text('el.style.setProperty("--app-header-h", "48px");')
    (app / "ui" / "page.css").write_text(
        ".a { color: var(--ps-ink); top: var(--app-header-h); }\n"
        ".b { width: var(--trigger-width); border-color: var(--ps-edg); }\n"
    )
    [problem] = sc.undefined_variables(app)
    assert problem.startswith("personascore/ui/page.css:2: var(--ps-edg) is not defined")


def test_dependencies_and_the_cli_environment_are_not_the_app(tmp_path):
    app = tmp_path / "personascore"
    venv = app / "general" / "developer_cli" / ".venv" / "lib"
    venv.mkdir(parents=True)
    (venv / "report.css").write_text(".x { color: var(--their-own); }")
    assert sc.undefined_variables(app) == []


def _app(tmp_path, files: dict[str, str]):
    """An app folder holding the given CSS files, by path under personascore/."""
    app = tmp_path / "personascore"
    for rel, text in files.items():
        (app / rel).parent.mkdir(parents=True, exist_ok=True)
        (app / rel).write_text(text)
    return app


def test_a_screen_may_not_draw_its_own_surface_or_shadow(tmp_path):
    """Surfaces come from the kit, so every screen's cards look the same (docs/design/visual-system.md)."""
    app = _app(
        tmp_path,
        {
            "personas/frontend/Screen.css": (
                ".a { background: var(--ps-raised); }\n"
                ".b:hover { box-shadow: var(--ps-shadow-card-hover); }\n"
                ".c { border-radius: var(--ps-radius-card); background: var(--ps-tint-strong); }\n"
            ),
            "general/frontend/ui/layout/Panel.css": (
                ".l-panel { background: var(--ps-raised); box-shadow: var(--ps-shadow-card); }"
            ),
        },
    )
    problems = sc.visual_system_violations(app)
    assert problems == [
        "personascore/personas/frontend/Screen.css:1: background from var(--ps-raised): surfaces come from the kit",
        "personascore/personas/frontend/Screen.css:2: box-shadow: shadows come from the kit",
    ]


def test_the_reds_stay_with_severity_the_danger_button_and_the_sheet(tmp_path):
    """Red means High severity, an irreversible action or the reviewer's pen, and nothing else."""
    app = _app(
        tmp_path,
        {
            "general/frontend/ui/display/Chips.css": ".sev-high { background: var(--ps-high); color: var(--ps-on-high); }",
            "general/frontend/ui/controls/Button.css": ".btn-danger { color: var(--ps-danger); }",
            "general/frontend/ui/paper/Paper.css": ".p-grade { color: var(--ps-sheet-pen); }",
            "scorecards/frontend/RunSheet.css": ".mark { color: var(--ps-sheet-pen); }",
            "personas/frontend/Screen.css": ".warn { color: var(--ps-high); }\n.x { border-color: var(--ps-danger); }",
        },
    )
    assert sc.visual_system_violations(app) == [
        "personascore/personas/frontend/Screen.css:1: var(--ps-high) is kept for High severity chips",
        "personascore/personas/frontend/Screen.css:2: var(--ps-danger) is kept for the danger button",
    ]


def test_timings_and_easings_come_from_the_motion_tokens(tmp_path):
    """One motion scale for the app: a literal duration, delay or curve in a transition or animation is refused."""
    app = _app(
        tmp_path,
        {
            "personas/frontend/Screen.css": (
                ".a { transition: box-shadow var(--ps-duration-quick) var(--ps-ease-out); }\n"
                ".b { animation: spin 0.8s linear infinite; }\n"
                ".c { transition: transform 120ms ease; }\n"
                ".d { animation: in var(--ps-duration-base) cubic-bezier(0.1, 1, 0.3, 1); }\n"
                ".e { animation-delay: .1s; animation-name: in-2s; }\n"
                ".f { animation: dots calc(var(--ps-duration-calm) * 2) linear infinite; }\n"
                "@media (prefers-reduced-motion: reduce) { .a, .b, .c, .d, .e, .f { animation: none; transition: none; } }\n"
            ),
            # The tokens are where the literal values live.
            "general/frontend/styles/tokens.css": ":root { --ps-duration-quick: 120ms; --ps-ease-out: ease-out; }",
        },
    )
    assert sc.motion_violations(app) == [
        "personascore/personas/frontend/Screen.css:2: 0.8s: timings come from the motion tokens (duration-*, delay-*)",
        "personascore/personas/frontend/Screen.css:3: 120ms: timings come from the motion tokens (duration-*, delay-*)",
        "personascore/personas/frontend/Screen.css:3: ease: curves come from the motion tokens (ease-*)",
        "personascore/personas/frontend/Screen.css:4: cubic-bezier(: curves come from the motion tokens (ease-*)",
        "personascore/personas/frontend/Screen.css:5: .1s: timings come from the motion tokens (duration-*, delay-*)",
    ]


def test_a_stylesheet_that_moves_things_says_what_happens_under_reduced_motion(tmp_path):
    """Every animation or transition has a prefers-reduced-motion rule beside it (docs/design/visual-system.md)."""
    app = _app(
        tmp_path,
        {
            "personas/frontend/Moves.css": ".a { transition: opacity var(--ps-duration-quick) var(--ps-ease-out); }",
            "personas/frontend/Still.css": ".b { transition: none; animation: none; }",
            "personas/frontend/Careful.css": (
                ".c { animation: in var(--ps-duration-base) var(--ps-ease-out); }\n"
                "@media (prefers-reduced-motion: reduce) { .c { animation: none; } }\n"
            ),
        },
    )
    assert sc.motion_violations(app) == [
        "personascore/personas/frontend/Moves.css:1: moves without a prefers-reduced-motion rule in this stylesheet",
    ]
