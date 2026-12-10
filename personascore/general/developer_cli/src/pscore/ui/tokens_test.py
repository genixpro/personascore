"""Design tokens: loading, the generated CSS and TypeScript, and contrast."""

import json
from pathlib import Path

import pytest

from pscore.ui import tokens as tk

REPO = Path(__file__).resolve().parents[6]


def write(
    tmp_path: Path, sections: list[dict], contrast: list[dict] | None = None, imports: list[str] | None = None
) -> Path:
    path = tmp_path / "tokens.json"
    path.write_text(json.dumps({"imports": imports or [], "sections": sections, "contrast": contrast or []}))
    return path


# The tests here are at different levels, so each carries its own tags and the file has no pytestmark
# (docs/engineering/testing.md, "Writing tags").


@pytest.mark.component
@pytest.mark.sync
def test_the_committed_token_files_match_tokens_json():
    assert tk.stale(REPO) == [], "run `pscore ui tokens` and commit tokens.css and tokens.gen.ts"


@pytest.mark.component
@pytest.mark.policy
def test_every_listed_pair_is_readable_in_both_themes():
    results = tk.check_contrast(tk.load(tk.paths(REPO)[0]))
    assert results
    assert [r for r in results if not r.ok] == []


@pytest.mark.unit
def test_references_become_variables_and_dark_values_an_override_block(tmp_path):
    source = write(
        tmp_path,
        [
            {
                "title": "base",
                "tokens": {"ink": "#14213d", "paper": {"value": "#ffffff", "dark": "#18223d", "note": "ground"}},
            },
            {"title": "roles", "tokens": {"text": "{ink}", "rule": "2px solid {ink}"}},
        ],
    )
    css = tk.render_css(tk.load(source))
    assert "  --ps-paper: #ffffff; /* ground */" in css
    assert "  --ps-rule: 2px solid var(--ps-ink);" in css
    dark = css.split('[data-ps-theme="dark"] {')[1]
    assert "color-scheme: dark;" in dark
    assert "--ps-paper: #18223d;" in dark
    assert "--ps-ink" not in dark
    ts = tk.render_ts(tk.load(source))
    assert '  | "rule";' in ts
    assert "export function token(name: TokenName): string" in ts


@pytest.mark.unit
def test_the_dark_theme_applies_on_screen_only_so_a_page_always_prints_in_light_ink(tmp_path):
    """A printer leaves the page white, so cream ink from the dark theme would print nearly invisible."""
    source = write(tmp_path, [{"title": "base", "tokens": {"paper": {"value": "#ffffff", "dark": "#18223d"}}}])
    css = tk.render_css(tk.load(source))
    assert '@media screen {\n  [data-ps-theme="dark"] {' in css
    assert css.rstrip().endswith("}\n}"), "the dark block closes inside the screen query"


@pytest.mark.unit
def test_a_reference_to_a_token_that_changes_in_the_dark_is_declared_again_in_the_dark_block(tmp_path):
    """Dark scopes must redeclare references to theme-dependent values."""
    source = write(
        tmp_path,
        [
            {"title": "base", "tokens": {"tint": {"value": "#f2f4f7", "dark": "#1f2b4b"}, "ink": "#14213d"}},
            {"title": "roles", "tokens": {"open-bg": "{tint}", "rule": "2px solid {ink}"}},
        ],
    )
    dark = tk.render_css(tk.load(source)).split('[data-ps-theme="dark"] {')[1]
    assert "  --ps-open-bg: var(--ps-tint);" in dark, f"expected open-bg declared again in the dark block, got {dark}"
    assert "--ps-rule" not in dark, "a reference to a token with no dark value needs no dark declaration"


@pytest.mark.unit
@pytest.mark.parametrize(
    ("sections", "message"),
    [
        ([{"title": "a", "tokens": {"ink": "{missing}"}}], "not a token"),
        ([{"title": "a", "tokens": {"ink": "#000"}}, {"title": "b", "tokens": {"ink": "#111"}}], "defined twice"),
        ([{"title": "a", "tokens": {"Ink": "#000"}}], "lowercase"),
        ([{"title": "a", "tokens": {"ink": {"value": "#000", "light": "#111"}}}], "optionally dark and note"),
    ],
)
def test_mistakes_in_tokens_json_are_reported(tmp_path, sections, message):
    with pytest.raises(ValueError, match=message):
        tk.load(write(tmp_path, sections))


@pytest.mark.unit
@pytest.mark.parametrize("url", ["https://fonts.googleapis.com/css2?family=X", "http://example.com/a.css", "//cdn/x.css"])
def test_a_stylesheet_imported_from_the_network_is_refused(tmp_path, url):
    """Bundle font stylesheets so snapshots are reproducible offline."""
    sections = [{"title": "a", "tokens": {"ink": "#000"}}]
    with pytest.raises(ValueError, match="bundled"):
        tk.load(write(tmp_path, sections, imports=[url]))


@pytest.mark.unit
def test_a_package_import_is_written_as_a_css_import(tmp_path):
    """A package stylesheet (a self-hosted font) becomes an @import that the web build resolves and bundles."""
    source = write(tmp_path, [{"title": "a", "tokens": {"ink": "#000"}}], imports=["@fontsource/x/400.css"])
    css = tk.render_css(tk.load(source))
    assert '@import "@fontsource/x/400.css";' in css, f"expected the package import in tokens.css, got {css[:300]}"


@pytest.mark.unit
def test_contrast_follows_references_per_theme_and_flags_a_weak_pair(tmp_path):
    source = write(
        tmp_path,
        [
            {
                "title": "a",
                "tokens": {
                    "ink": {"value": "#000000", "dark": "#777777"},
                    "ground": {"value": "#ffffff", "dark": "#888888"},
                    "text": "{ink}",
                },
            }
        ],
        [{"text": "text", "on": "ground", "min": 4.5}],
    )
    light, dark = tk.check_contrast(tk.load(source))
    assert (light.theme, light.ratio, light.ok) == ("light", 21.0, True)
    assert dark.theme == "dark"
    assert not dark.ok


@pytest.mark.unit
def test_colours_are_read_in_the_usual_forms():
    assert tk.parse_colour("#fff") == (1.0, 1.0, 1.0, 1.0)
    assert tk.parse_colour("rgb(20 33 61 / 0.35)")[3] == 0.35
    assert tk.parse_colour("rgba(30, 63, 174, 0.24)")[3] == 0.24
    with pytest.raises(ValueError, match="not a colour"):
        tk.parse_colour("cobalt")


@pytest.mark.unit
def test_a_token_reached_twice_is_not_a_cycle(tmp_path):
    """A value may name the same token twice, or reach it through two references; only a true cycle is refused.

    Resolution tracks the chain of references being followed, not every token seen, so a diamond (two roads to
    one token) resolves.
    """
    source = write(
        tmp_path,
        [
            {"title": "base", "tokens": {"ink": "#14213d"}},
            {"title": "roles", "tokens": {"text": "{ink}", "rule": "1px solid {ink}", "pair": "{text} {rule} {ink}"}},
        ],
    )
    tokens = tk.load(source)
    assert tk.resolve(tokens, "pair", "light") == "#14213d 1px solid #14213d #14213d", (
        "expected every reference to ink to resolve, including the repeated ones"
    )


@pytest.mark.unit
def test_a_reference_cycle_is_refused(tmp_path):
    """A token that leads back to itself is reported, rather than recursing forever."""
    source = write(tmp_path, [{"title": "a", "tokens": {"a": "{b}", "b": "{a}"}}])
    try:
        tokens = tk.load(source)
    except ValueError:
        return  # load() may already refuse the cycle, which is just as good
    with pytest.raises(ValueError, match="refers to itself"):
        tk.resolve(tokens, "a", "light")
