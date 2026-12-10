# pyright: strict
"""Installation settings owned by store."""

from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from personascore.general.backend.config_sources import REPO_ROOT

type RecordStoreBackend = Literal["filesystem", "mongodb", "postgresql", "sqlite"]


class RecordSettings(BaseModel):
    """Settings declared in the `[records]` section."""

    record_store_backend: RecordStoreBackend | None = Field(default=None, description="Repository storage engine.")
    record_store_root: Path = Field(default=Path(".local/data"), description="Filesystem repository directory.")
    sqlite_path: Path = Field(default=Path(".local/personascore_dev.sqlite3"), description="SQLite database path.")
    postgresql_url: str = Field(default="", repr=False, description="PostgreSQL connection URI.")
    mongodb_uri: str = Field(default="mongodb://localhost:27017", repr=False, description="MongoDB connection string.")
    mongodb_db: str = Field(
        default="personascore_dev", description="Database name. `pscore dev` writes one into `.env` for local work."
    )


class ArtifactSettings(BaseModel):
    """Settings declared in the `[artifacts]` section."""

    artifact_store_backend: Literal["local", "gcs"] = Field(
        default="local",
        description="Where stored files are kept: `local` (a folder, `artifact_store_root`) "
        "or `gcs` (the bucket `gcs_bucket`).",
    )
    artifact_store_root: str = Field(
        default=str(REPO_ROOT / ".local" / "files"),
        description="Folder for stored files when `artifact_store_backend` is `local`.",
    )
    gcs_bucket: str = Field(
        default="personascore-files",
        description="Cloud Storage bucket for stored files when `artifact_store_backend` is `gcs`.",
    )
