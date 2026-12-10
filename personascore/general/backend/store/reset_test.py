"""`pscore db reset`: which databases it will drop, and that a reset database comes back empty with its indexes."""

from __future__ import annotations

import pytest

from personascore.general.backend.config import Settings, get_settings
from personascore.general.backend.store import Store
from personascore.general.backend.store.orgs import Org
from personascore.general.backend.store.reset import ResetRefusedError, check_resettable, main, reset


@pytest.mark.unit
def test_only_a_local_personascore_database_may_be_reset():
    check_resettable(Settings(env="local", mongodb_db="personascore_dev"))
    with pytest.raises(ResetRefusedError, match="only a local database"):
        check_resettable(Settings(env="cloud", mongodb_db="personascore_dev"))
    with pytest.raises(ResetRefusedError, match="only databases named personascore_"):
        check_resettable(Settings(env="local", mongodb_db="unrelated_dev"))


@pytest.mark.unit
def test_reset_previews_the_app_target_without_opening_a_store(monkeypatch, tmp_path, capsys):
    path = tmp_path / "records.sqlite"
    monkeypatch.setenv("DATA_BACKEND", "sqlite")
    monkeypatch.setenv("SQLITE_PATH", str(path))
    assert main([]) == 1
    assert str(path) in capsys.readouterr().out
    assert not path.exists()


@pytest.mark.mongo
@pytest.mark.component
async def test_reset_empties_the_database_and_rebuilds_its_indexes(store: Store):
    await store.orgs.insert(Org(id="org_a", name="A", created_by="u1"))
    name = await reset(get_settings(), store.db)
    assert name == store.db.name
    assert await store.orgs.get("org_a") is None
    indexes = await store.db["orgs"].index_information()
    assert any(spec["key"] == [("personal_for", 1)] for spec in indexes.values())


@pytest.mark.mongo
@pytest.mark.component
async def test_reset_refuses_a_database_other_than_the_one_the_settings_name(
    store: Store, installation_environment, tmp_path
):
    await store.orgs.insert(Org(id="org_a", name="A", created_by="u1"))
    settings = Settings(
        env="local",
        data_backend=installation_environment["DATA_BACKEND"],
        data_root=tmp_path / "other",
        sqlite_path=tmp_path / "other.db",
        postgresql_url="postgresql://localhost/personascore_other",
        mongodb_db="personascore_other",
    )
    with pytest.raises(ResetRefusedError):
        await reset(settings, store.db)
    assert await store.orgs.get("org_a") is not None


@pytest.mark.unit
def test_reset_checks_the_database_postgresql_will_actually_connect_to():
    """Use the effective libpq database name when applying the development-name guard."""
    settings = Settings(
        data_backend="postgresql",
        postgresql_url="postgresql://localhost/personascore_dev?dbname=unrelated",
    )
    with pytest.raises(ResetRefusedError, match="Only PostgreSQL databases"):
        check_resettable(settings)
