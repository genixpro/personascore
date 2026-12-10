"""Validate local links in repository Markdown."""

import re
import subprocess
from dataclasses import dataclass, field
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urlsplit

from markdown_it import MarkdownIt

from pscore.checks import Finding

MARKDOWN = MarkdownIt("commonmark").enable("table")


@dataclass
class Page:
    """Targets and anchors with source locations for one Markdown file."""

    links: list[tuple[int, str]] = field(default_factory=list)
    anchors: set[str] = field(default_factory=set)


class _HTML(HTMLParser):
    def __init__(self, page: Page, first_line: int) -> None:
        super().__init__()
        self.page = page
        self.first_line = first_line

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        """Include links and assets in README HTML and explicitly named anchors."""
        line = self.first_line + self.getpos()[0] - 1
        for key, value in attrs:
            if value and key in ("href", "src"):
                self.page.links.append((line, value))
            elif value and (key == "id" or (tag == "a" and key == "name")):
                self.page.anchors.add(value)


def _heading_id(title: str, used: set[str]) -> str:
    """Use GitHub's lowercase heading fragments and numbered duplicates."""
    base = re.sub(r"[^\w -]", "", title.lower().strip()).replace(" ", "-")
    slug = base
    suffix = 1
    while slug in used:
        slug = f"{base}-{suffix}"
        suffix += 1
    return slug


def _parse(text: str) -> Page:
    page = Page()
    tokens = MARKDOWN.parse(text)
    headings: set[str] = set()
    for index, token in enumerate(tokens):
        if token.type == "heading_open":
            children = tokens[index + 1].children or []
            title = "".join(child.content for child in children if child.type in {"text", "code_inline", "image"})
            headings.add(_heading_id(title, headings))
        if token.map is None:
            continue
        first_line = token.map[0] + 1
        if token.type == "html_block":
            _HTML(page, first_line).feed(token.content)
        for child in token.children or []:
            if child.type == "html_inline":
                _HTML(page, first_line).feed(child.content)
            if destination := child.attrGet("href") or child.attrGet("src"):
                lines = token.content.splitlines()
                offset = next((n for n, line in enumerate(lines) if unquote(destination) in unquote(line)), 0)
                page.links.append((first_line + offset, destination))
    page.anchors.update(headings)
    return page


def sources(root: Path) -> list[Path]:
    """Include tracked and newly written Markdown and skip ignored output."""
    files = subprocess.check_output(
        ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard", "--", "*.md"],
        cwd=root,
        text=True,
    )
    return sorted({Path(name) for name in files.split("\0") if name and (root / name).is_file()})


def check(root: Path, sources: list[Path]) -> list[Finding]:
    """Find missing repository targets and Markdown headings."""
    root = root.resolve()
    pages = {root / source: _parse((root / source).read_text(encoding="utf-8")) for source in sources}
    findings: list[Finding] = []
    for source in sorted(pages):
        for line, destination in sorted(pages[source].links):
            link = urlsplit(destination)
            if link.scheme or link.netloc:
                continue
            path = unquote(link.path)
            parent = root if path.startswith("/") else source.parent
            target = (parent / path.lstrip("/")).resolve() if path else source
            location = f"{source.relative_to(root)}:{line}"
            if not target.is_relative_to(root) or not target.exists():
                findings.append(Finding(location, f"missing target {destination}"))
            elif link.fragment and target in pages and unquote(link.fragment) not in pages[target].anchors:
                findings.append(Finding(location, f"missing anchor #{unquote(link.fragment)} in {target.relative_to(root)}"))
    return findings
