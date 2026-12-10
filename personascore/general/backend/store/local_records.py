# pyright: strict
"""Lock and atomically publish validated records in a local workspace."""

from __future__ import annotations

import asyncio
import fcntl
import os
import re
import tempfile
from pathlib import Path
from typing import TYPE_CHECKING

from pydantic import BaseModel, Field, JsonValue

from personascore.general.backend.store.contracts import ProjectRecords
from personascore.ontology.backend.scope import ProjectScope

if TYPE_CHECKING:
    from personascore.general.backend.store.scoped import ProjectDocument
    from personascore.ontology.backend.scope import WorkspaceScope


class Record(BaseModel):
    """Versioned encoding for one stored model."""

    version: int = Field(default=1, description="Version of the local record encoding.")
    data: JsonValue = Field(description="Validated snapshot of the stored resource.")


def atomic_write(path: Path, data: bytes, *, overwrite: bool = False) -> None:
    """Publish a complete file and keep an existing name when overwrite is disabled."""
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as staging:
        temporary = Path(staging.name)
        try:
            staging.write(data)
            # Flush content before the atomic publication of the name.
            staging.flush()
            os.fsync(staging.fileno())
            staging.close()
            if overwrite:
                temporary.replace(path)
            else:
                path.hardlink_to(temporary)
            # Sync the directory so the published name survives a power loss.
            directory = os.open(path.parent, os.O_RDONLY)
            try:
                os.fsync(directory)
            finally:
                os.close(directory)
        finally:
            temporary.unlink(missing_ok=True)


def _filename(identifier: str) -> str:
    """Translate only an opaque identifier into a single filename."""
    if re.fullmatch(r"[a-zA-Z0-9_-]+", identifier) is None:
        raise ValueError(f"Invalid record identifier: {identifier!r}")
    return identifier


class FileRepository[M: ProjectDocument](ProjectRecords[M]):
    """A project-scoped local repository. Records are revalidated on both sides of the file boundary."""

    def __init__(self, root: Path, model: type[M]) -> None:
        self._root = root
        self._model = model

    def _folder(self, scope: ProjectScope) -> Path:
        return self._root / _filename(scope.workspace_id) / _filename(scope.project_id)

    def _read(self, scope: ProjectScope, path: Path) -> M:
        record = Record.model_validate_json(path.read_bytes())
        data = self._model.model_validate(record.data)
        if record.version != 1 or data.scope != scope or f"{data.id}.json" != path.name:
            raise ValueError(f"Invalid record version, identity or scope in {path}")
        return data

    async def insert(self, scope: ProjectScope, doc: M) -> M:
        """Persist a new identity, with a single winner on concurrent inserts."""
        data = self._model.model_validate(doc.model_dump())
        if data.scope != scope:
            raise ValueError("Record belongs to another project.")
        folder = self._folder(scope)
        path = folder / f"{_filename(data.id)}.json"
        await asyncio.to_thread(folder.mkdir, parents=True, exist_ok=True)
        record = Record(data=data.model_dump(mode="json"))
        await asyncio.to_thread(atomic_write, path, record.model_dump_json(indent=2).encode() + b"\n")
        return data

    async def get(self, scope: ProjectScope, doc_id: str) -> M | None:
        """Read a record from the provided scope, or return None when it is absent."""
        path = self._folder(scope) / f"{_filename(doc_id)}.json"
        try:
            return await asyncio.to_thread(self._read, scope, path)
        except FileNotFoundError:
            return None

    async def list(self, scope: ProjectScope, *, newest_first: bool = False) -> list[M]:
        """Read records in creation order, using the identity as the tie-breaker."""
        folder = self._folder(scope)

        def read_all() -> list[M]:
            return sorted(
                (self._read(scope, path) for path in folder.glob("*.json")),
                key=lambda data: (data.created_at, data.id),
                reverse=newest_first,
            )

        return await asyncio.to_thread(read_all)

    async def project_scopes(self, scope: WorkspaceScope) -> list[ProjectScope]:
        """Return this collection's project directories under the specified owner."""
        root = self._root / _filename(scope.workspace_id)

        def read_scopes() -> list[ProjectScope]:
            return [
                ProjectScope(workspace_id=scope.workspace_id, project_id=path.name)
                for path in sorted(root.glob("proj_*"))
                if path.is_dir()
            ]

        return await asyncio.to_thread(read_scopes)

    async def replace(self, scope: ProjectScope, before: M, after: M) -> M:
        """Replace the expected version of a record under an exclusive writer lock."""
        data = self._model.model_validate(after.model_dump())
        if before.scope != scope or data.scope != scope or before.id != data.id or before.created_at != data.created_at:
            raise ValueError("A replacement must preserve scope, identity and creation time.")
        path = self._folder(scope) / f"{_filename(data.id)}.json"

        def replace_current() -> None:
            with path.with_suffix(".lock").open("ab") as lock:
                fcntl.flock(lock, fcntl.LOCK_EX)
                # Check the expected value while holding the same lock as every replacement.
                if self._read(scope, path) != before:
                    raise ValueError(f"Record {data.id} changed since it was read.")
                record = Record(data=data.model_dump(mode="json"))
                atomic_write(path, record.model_dump_json(indent=2).encode() + b"\n", overwrite=True)

        await asyncio.to_thread(replace_current)
        return data
