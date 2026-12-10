"""Where a rendered screen's headings, buttons, links and fields sit, and how that differs from the last version.

The screenshot comparison (browser_driver.pixel_change) must tolerate anti-aliasing noise, so it passes any change
under 0.1% of the screen's pixels: on 2026-12-09 it let "Try again" move 340px along an error card. Positions carry
no rendering noise, so this second comparison can be tight. The last version's landmarks are kept with its cached
captures, one `<scene>-<theme>-<width>.json` beside each screenshot.

A landmark is named by its accessible text, so a relabelled button reads as one gone and one new.
"""

import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Literal, cast

Kind = Literal["heading", "button", "link", "field"]

TOLERANCE_PX = 3
"""Drift allowed in any edge. Font rendering moves an edge by a pixel at most; a real change moves it further."""

LANDMARK_SCRIPT = """() => {
  // Visible headings, buttons, links and fields in the viewport, as the screenshot shows them.
  const kinds = [['h1,h2,h3,h4', 'heading'], ['button,[role=button]', 'button'], ['a[href]', 'link'],
                 ['input:not([type=hidden]),textarea,select', 'field']];
  const name = (el) => {
    const own = el.getAttribute('aria-label') || (el.labels && el.labels[0] && el.labels[0].innerText) ||
      el.innerText || el.getAttribute('placeholder') || '';
    return own.replace(/\\s+/g, ' ').trim().slice(0, 60);
  };
  const found = [];
  for (const [selector, kind] of kinds) {
    for (const el of document.querySelectorAll(selector)) {
      const r = el.getBoundingClientRect();
      if (!r.width || !r.height || r.bottom <= 0 || r.top >= innerHeight) continue;
      if (getComputedStyle(el).visibility === 'hidden') continue;
      found.push({kind, name: name(el), x: Math.round(r.left), y: Math.round(r.top),
                  width: Math.round(r.width), height: Math.round(r.height)});
    }
  }
  // Reading order, so repeated names pair up row by row.
  return found.sort((a, b) => a.y - b.y || a.x - b.x);
}"""


@dataclass(frozen=True)
class Landmark:
    """One heading, button, link or field: what it is, its name, and its box in CSS pixels."""

    kind: Kind
    name: str
    x: int
    y: int
    width: int
    height: int


def landmark_changes(reference: list[Landmark], current: list[Landmark]) -> list[str]:
    """Each landmark moved, resized, gone or new beyond TOLERANCE_PX, as words; empty when the layout held.

    Landmarks pair by kind and name, the nth of a name with the nth, since rows often repeat a button's name.
    """
    remaining = list(current)
    changes: list[str] = []
    gone: list[Landmark] = []
    for old in reference:
        match = next((new for new in remaining if (new.kind, new.name) == (old.kind, old.name)), None)
        if match is None:
            gone.append(old)
            continue
        remaining.remove(match)
        changes.extend(_difference(old, match))
    changes.extend(f"{old.kind} '{old.name}' is gone" for old in gone)
    changes.extend(f"{new.kind} '{new.name}' is new" for new in remaining)
    return changes


def _difference(old: Landmark, new: Landmark) -> list[str]:
    """How one landmark's box changed, if beyond tolerance: a move, a resize, or both."""
    what = f"{old.kind} '{old.name}'"
    moves = _axis(new.x - old.x, "right", "left") + _axis(new.y - old.y, "down", "up")
    sizes = _axis(new.width - old.width, "wider", "narrower") + _axis(new.height - old.height, "taller", "shorter")
    found: list[str] = []
    if moves:
        found.append(f"{what} moved {' and '.join(moves)}")
    if sizes:
        found.append(f"{what} resized {' and '.join(sizes)}")
    return found


def _axis(delta: int, positive: str, negative: str) -> list[str]:
    """`["340px right"]` for a change beyond tolerance along one axis, else nothing."""
    if abs(delta) <= TOLERANCE_PX:
        return []
    return [f"{abs(delta)}px {positive if delta > 0 else negative}"]


def write_marks(path: Path, marks: list[Landmark]) -> None:
    """Store one capture's landmarks, one to a line."""
    path.write_text("[\n" + ",\n".join(f"  {json.dumps(asdict(m))}" for m in marks) + "\n]\n")


def read_marks(path: Path) -> list[Landmark]:
    """One capture's stored landmarks; none when the capture kept none."""
    if not path.is_file():
        return []
    stored = cast(list[dict[str, object]], json.loads(path.read_text()))
    return [Landmark(**cast(dict[str, int], m)) for m in stored]
