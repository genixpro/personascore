"""`pscore db reset`: which databases it will drop, and that a reset database comes back empty with its indexes."""

from __future__ import annotations

import pytest

from personascore.general.backend.config import Settings
from personascore.general.backend.store import Store
from personascore.general.backend.store.orgs import Org
from personascore.general.backend.store.reset import ResetRefusedError, check_resettable, reset


@pytest.mark.unit
def test_only_a_local_personascore_database_may_be_reset():
    check_resettable(Settings(env="local", mongodb_db="personascore_dev"))
    with pytest.raises(ResetRefusedError, match="only a local database"):
        check_resettable(Settings(env="cloud", mongodb_db="personascore_dev"))
    with pytest.raises(ResetRefusedError, match="only databases named personascore_"):
        check_resettable(Settings(env="local", mongodb_db="unrelated_dev"))


@pytest.mark.mongo
@pytest.mark.component
async def test_reset_empties_the_database_and_rebuilds_its_indexes(store: Store):
    await store.orgs.insert(Org(id="org_a", name="A", created_by="u1"))
    name = await reset(Settings(env="local", mongodb_db=store.db.name), store.db)
    assert name == store.db.name
    assert await store.orgs.get("org_a") is None
    indexes = await store.db["orgs"].index_information()
    assert any(spec["key"] == [("personal_for", 1)] for spec in indexes.values())


@pytest.mark.mongo
@pytest.mark.component
async def test_reset_refuses_a_database_other_than_the_one_the_settings_name(store: Store):
    await store.orgs.insert(Org(id="org_a", name="A", created_by="u1"))
    with pytest.raises(ResetRefusedError, match="Asked to drop"):
        await reset(Settings(env="local", mongodb_db="personascore_other"), store.db)
    assert await store.orgs.get("org_a") is not None
