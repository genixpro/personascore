# pyright: strict
"""Checking a model's quoted figures against the pages the provider cited for them.

Shared by the structured research sections (demographic_research.py, psychographic_research.py): each decides what a
record's quotes must show, and this module finds the text to check them against, reading as few pages as it can.
"""

from __future__ import annotations

import asyncio
import re
import unicodedata
from collections.abc import Awaitable, Callable, Sequence

from personascore.personas.backend.grounding import CitedPage

ReadEvidence = Callable[[str], Awaitable[str]]
PAGE_READS = 12
"""The most cited pages one check reads, when the provider's own excerpts do not attest to a record."""


def normalized(text: str) -> str:
    """Text compared the way quotes are: Unicode-normalized, case-folded, with single spaces."""
    text = unicodedata.normalize("NFKC", text).replace("\N{MINUS SIGN}", "-").casefold()
    return " ".join(text.split())


def numbers(text: str) -> list[float]:
    """The numbers written in a text, with thousands separators removed."""
    clean = re.sub(r"(?<=\d),(?=\d{3}\b)", "", text)
    return [float(match) for match in re.findall(r"(?<![\d.])-?\d+(?:\.\d+)?(?!\.\d|\d)", clean)]


def has_number(text: str, value: float) -> bool:
    """Whether the text states this number."""
    return value in numbers(text)


def has_percent(text: str, value: float) -> bool:
    """Whether the text states this number as a percentage."""
    matches = re.finditer(r"(-?\d+(?:\.\d+)?)\s*(?:%|percent\b)", text)
    return any(float(match[1]) == value for match in matches)


def quoted_from(quotes: Sequence[str], evidence: Sequence[str], *, loose: bool = False) -> bool:
    """Whether every quote, normalized, occurs in one of the evidence texts.

    `loose` compares letters and digits alone, so a table row the provider saw as "85. Cautiousness -" matches the
    reader's "| 85 | Cautiousness -": the same words and numbers in the same order, laid out differently.
    """
    form = _letters_and_digits if loose else normalized
    texts = [form(text) for text in evidence]
    return all(len(quote) >= 3 and any(quote in text for text in texts) for quote in (form(q) for q in quotes))


def _letters_and_digits(text: str) -> str:
    return re.sub(r"[\W_]+", "", normalized(text))


async def verify_pages[C](
    items: Sequence[tuple[C, list[CitedPage]]],
    resolved: dict[str, str | None],
    read: ReadEvidence,
    check: Callable[[C, Sequence[str]], bool],
    *,
    limit: int = PAGE_READS,
) -> list[tuple[C, CitedPage]]:
    """Each record with the first cited page that attests to it, by the provider's excerpts or by reading the page."""
    hits: dict[int, CitedPage] = {}
    needs_page: dict[int, list[tuple[str, CitedPage]]] = {}
    for index, (record, pages) in enumerate(items):
        for page in pages:
            url = resolved.get(page.url)
            if not url:
                continue
            # Provider excerpts must attest to the full record before they can replace a page read.
            if check(record, page.excerpts):
                hits[index] = page
                break
            needs_page.setdefault(index, []).append((url, page))

    # Do not read pages on the network when the provider already returned sufficient source text.
    pending = [(index, pages) for index, pages in needs_page.items() if index not in hits]
    urls = list(dict.fromkeys(url for _, pages in pending for url, _ in pages))[:limit]
    cache = dict(zip(urls, await asyncio.gather(*(read(url) for url in urls)), strict=True))
    # Keep the first attesting citation only, so competing pages cannot jointly verify a value.
    for index, pages in pending:
        record = items[index][0]
        for url, page in pages:
            if check(record, [cache.get(url, "")]):
                hits[index] = page
                break
    return [(items[index][0], page) for index, page in sorted(hits.items())]
