# pyright: strict
"""Discover local workspace files without starting the web stack."""

from __future__ import annotations

import asyncio
from contextlib import suppress
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from personascore.general.backend.llm.calls import LlmCall
from personascore.general.backend.store.local_records import FileRepository, atomic_write
from personascore.general.backend.store.local_scorecards import FileScorecards
from personascore.general.backend.store.scoped import ProjectDocument
from personascore.ontology.backend.ids import WorkspaceId, new_id
from personascore.ontology.backend.scope import ProjectScope


class PortableWorkspaceFile(BaseModel):
    """On-disk marker for an initialized workspace."""

    version: Literal[1] = Field(default=1, description="Portable workspace layout version.")
    workspace_id: WorkspaceId = Field(description="Stable scope of this workspace.")


@dataclass(frozen=True)
class PortableWorkspace:
    """Link local repositories to the directory chosen by the caller."""

    root: Path
    data: PortableWorkspaceFile

    @classmethod
    def open(cls, directory: Path, *, create: bool = False) -> PortableWorkspace:
        """Open an explicit directory, creating the marker only for workspace init."""
        root = directory.resolve() / ".personascore"
        marker = root / "workspace.json"
        if create:
            root.mkdir(parents=True, exist_ok=True)
            data = PortableWorkspaceFile(workspace_id=new_id("workspace"))
            with suppress(FileExistsError):
                atomic_write(marker, data.model_dump_json(indent=2).encode() + b"\n")
        if not marker.is_file():
            raise ValueError(f"Initialize the workspace with pscore workspace init {directory}")
        return cls(root=root, data=PortableWorkspaceFile.model_validate_json(marker.read_bytes()))

    def scope(self, project_id: str) -> ProjectScope:
        """Bind a project ID to this workspace's workspace."""
        return ProjectScope(workspace_id=self.data.workspace_id, project_id=project_id)

    def records[M: ProjectDocument](self, name: str, model: type[M]) -> FileRepository[M]:
        """Open the named collection in this workspace."""
        return FileRepository(self.root / name, model)

    @property
    def scorecards(self) -> FileScorecards:
        """Open the workspace's scorecard library."""
        return FileScorecards(self.root)

    async def record_call(self, call: LlmCall) -> None:
        """Save one provider call in the workspace's usage ledger."""
        if call.workspace_id != self.data.workspace_id:
            raise ValueError("Model call belongs to another workspace.")
        row = LlmCall.model_validate(call.model_dump())
        folder = self.root / "usage"
        await asyncio.to_thread(folder.mkdir, exist_ok=True)
        await asyncio.to_thread(atomic_write, folder / f"{row.id}.json", row.model_dump_json(indent=2).encode() + b"\n")

    def read_evidence(self, relative: str, digest: str) -> bytes:
        """Read a managed PDF after verifying its identity and location."""
        path = (self.root / relative).resolve()
        if path.parent != (self.root / "evidence").resolve():
            raise ValueError("The run refers to evidence outside this workspace.")
        data = path.read_bytes()
        if sha256(data).hexdigest() != digest:
            raise ValueError("The stored evidence does not match this run.")
        return data

    def save_evidence(self, digest: str, pdf: bytes, suffix: str = ".pdf") -> Path:
        """Publish captured evidence once before publishing a report that refers to it."""
        folder = self.root / "evidence"
        folder.mkdir(exist_ok=True)
        path = folder / f"{digest}{suffix}"
        try:
            atomic_write(path, pdf)
        except FileExistsError:
            if path.read_bytes() != pdf:
                raise ValueError(f"Stored evidence was changed: {path}") from None
        return path
