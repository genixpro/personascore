# pyright: strict
"""What a task is, and what a queue offers: the types every queue backend shares.

Kept apart from queue.py, which picks a backend and imports Cloud Tasks' backend (cloud_tasks.py) lazily: the
backends import these types from here rather than from queue.py, so no backend and queue.py import each other.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Protocol


@dataclass(frozen=True)
class Task:
    """One unit of background work: the handler's name, its keyword arguments, when to run it, and a dedupe key."""

    name: str
    payload: dict[str, Any] = field(default_factory=dict)
    run_at: datetime | None = None  # None: as soon as possible
    dedupe: str | None = None  # a second task with the same name and dedupe key is dropped

    @property
    def dedupe_name(self) -> str | None:
        """A name the queue can use to recognise a duplicate (letters, digits, - and _ only)."""
        if not self.dedupe:
            return None
        # Cloud Tasks task ids allow only letters, digits, hyphens and underscores, and at most 500 characters, so
        # anything else becomes "-" and the result is cut short of the limit. Two keys that differ only in a
        # replaced character would collide; callers build keys from ids and numbers, where that cannot happen.
        return re.sub(r"[^A-Za-z0-9_-]", "-", f"{self.name}-{self.dedupe}")[:400]


class WorkQueue(Protocol):
    """What every queue backend offers. A Protocol, so the backends share no base class and tests can pass any."""

    async def put(self, task: Task) -> bool:
        """Queue a task. False when a task with the same dedupe key is already queued."""
        ...
