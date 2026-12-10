# pyright: strict
"""Single-host document storage with interprocess, atomic multi-collection commits."""

from __future__ import annotations

import fcntl
from contextlib import contextmanager
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal, cast

from bson import json_util
from bson.errors import BSONError
from pydantic import BaseModel, ConfigDict, Field

from personascore.general.backend.store.local_records import atomic_write

if TYPE_CHECKING:
    from collections.abc import Generator


type Collections = dict[str, dict[str, dict[str, Any]]]

_JSON = json_util.CANONICAL_JSON_OPTIONS.with_options(tz_aware=True)


class _Snapshot(BaseModel):
    """On-disk schema for all records in a committed transaction."""

    model_config = ConfigDict(strict=True, extra="forbid")
    version: Literal[1] = Field(description="Filesystem snapshot encoding version.")
    collections: Collections = Field(description="Collections of records indexed by their storage identities.")


def _keys(value: object, *, encode: bool) -> object:
    """Escape literal Extended JSON keys in user data before the BSON codec sees them."""
    if isinstance(value, dict):
        converted: dict[str, Any] = {}
        for key, item in cast("dict[str, Any]", value).items():
            # Prefix both reserved names and the escape itself to make decoding unambiguous.
            field = key
            if encode and key.startswith(("$", "~")):
                field = "~" + key
            elif not encode:
                field = key.removeprefix("~")
            converted[field] = _keys(item, encode=encode)
        return converted
    if isinstance(value, (list, tuple)):
        return [_keys(item, encode=encode) for item in cast("list[Any] | tuple[Any, ...]", value)]
    return value


class FilesystemEngine:
    """Open an exclusive transaction on the installation's complete document snapshot.

    Every caller locks a stable file before reading. A commit fsyncs a new snapshot and atomically
    replaces the old one, so a crashed writer cannot expose changes to only some collections.
    """

    def __init__(self, root: Path) -> None:
        self.root = root
        self._path = root / "records.json"

    @contextmanager
    def transaction(self) -> Generator[Collections]:
        """Commit all changes together on normal exit and discard them on exception."""
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        with (self.root / "records.lock").open("ab") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            try:
                before = self._path.read_bytes()
            except FileNotFoundError:
                before = None
            collections: Collections = {}
            # A malformed existing snapshot must never be mistaken for a new, empty installation.
            if before is not None:
                try:
                    document = json_util.loads(before, json_options=_JSON)
                    snapshot = _Snapshot.model_validate(_keys(document, encode=False))
                except (ValueError, TypeError, KeyError, BSONError, OverflowError) as error:
                    raise ValueError(f"Invalid filesystem database at {self._path}: {error}") from error
                collections = snapshot.collections
            # Exceptions from the caller skip publication and release the lock with the old snapshot intact.
            yield collections
            snapshot = _Snapshot.model_validate({"version": 1, "collections": collections})
            encoded = _keys({"version": snapshot.version, "collections": snapshot.collections}, encode=True)
            after = (json_util.dumps(encoded, json_options=_JSON, indent=2) + "\n").encode()
            if after != before:
                atomic_write(self._path, after, overwrite=True)
