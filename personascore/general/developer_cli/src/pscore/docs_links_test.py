"""Check the Markdown links readers click and ignore examples and external URLs."""

from pathlib import Path

import pytest

from pscore import docs_links

pytestmark = pytest.mark.unit


def test_reports_broken_files_anchors_and_html_assets_with_their_lines(tmp_path: Path) -> None:
    (tmp_path / "README.md").write_text(
        "# Start\n\n"
        "[Missing file](missing.md)\n\n"
        "[Missing heading](guide.md#unknown)\n\n"
        "<p>\n"
        '  <img src="cover.png" alt="Cover">\n'
        "</p>\n"
    )
    (tmp_path / "guide.md").write_text("# Guide\n")
    findings = docs_links.check(tmp_path, [Path("README.md"), Path("guide.md")])
    assert [str(finding) for finding in findings] == [
        "README.md:3: missing target missing.md",
        "README.md:5: missing anchor #unknown in guide.md",
        "README.md:8: missing target cover.png",
    ]


def test_accepts_folders_images_reference_links_and_duplicate_headings(tmp_path: Path) -> None:
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "cover.png").touch()
    (tmp_path / "docs" / "guide file.md").write_text('# **Try** `it`\n\n# Try it\n\n<a id="exact"></a>\n')
    (tmp_path / "README.md").write_text(
        "[Folder](docs/) ![Cover](docs/cover.png) [Second][section] [HTML](docs/guide%20file.md#exact)\n\n"
        "[section]: <docs/guide file.md#try-it-1>\n"
    )
    assert docs_links.check(tmp_path, [Path("README.md"), Path("docs/guide file.md")]) == []


def test_skips_code_and_external_urls(tmp_path: Path) -> None:
    (tmp_path / "README.md").write_text(
        "[External](https://docs.invalid/missing#anchor)\n"
        '<img src="//media.invalid/cover.png">\n\n'
        "`[inline](missing.md)`\n\n"
        "```md\n"
        "[fenced](also-missing.md)\n"
        '<a href="ignored.md">Example</a>\n'
        "```\n"
    )
    assert docs_links.check(tmp_path, [Path("README.md")]) == []
