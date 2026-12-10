"""An installation selects exactly one data location, independent of its working directory."""

from pathlib import Path

import pytest

from personascore.general.backend.config import Settings
from personascore.general.backend.store import connection
from personascore.general.backend.store.store import database_ready

pytestmark = pytest.mark.component


@pytest.mark.parametrize(("backend", "field"), [("filesystem", "record_store_root"), ("sqlite", "sqlite_path")])
def test_relative_storage_paths_follow_installation(tmp_path, monkeypatch, backend, field):
    installation = tmp_path / "install"
    elsewhere = tmp_path / "caller"
    elsewhere.mkdir()
    monkeypatch.chdir(elsewhere)
    monkeypatch.setattr(connection, "REPO_ROOT", installation)
    db = connection.document_database(Settings.model_validate({"record_store_backend": backend, field: "records"}))
    assert Path(db.name) == installation / "records"


@pytest.mark.parametrize("uri", ["", "sqlite:///wrong", "postgresql://localhost", "postgresql://localhost/%zz"])
def test_invalid_postgres_configuration_explains_the_setting(uri):
    with pytest.raises(ValueError, match="POSTGRESQL_URL"):
        connection.document_database(Settings(record_store_backend="postgresql", postgresql_url=uri))


async def test_unusable_filesystem_store_is_unready_without_fallback(tmp_path, monkeypatch):
    from personascore.general.backend.store import store

    path = tmp_path / "blocked"
    path.write_text("existing file")
    monkeypatch.setattr(store, "get_settings", lambda: Settings(record_store_backend="filesystem", record_store_root=path))
    assert not await database_ready()
    assert path.read_text() == "existing file"
