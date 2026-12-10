"""Committees: a named group of personas with a weight each, kept within its project and pruned with its personas."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from personascore.conftest import WORKSPACE_ID
from personascore.general.backend.store import Store
from personascore.general.backend.store.committees import CommitteeMember
from personascore.general.backend.store.store_testing import SCOPE, committee
from personascore.ontology.backend.scope import ProjectScope


@pytest.mark.unit
def test_a_committee_names_each_persona_once():
    twice = [
        CommitteeMember(persona_id="per_1", authoring_weight=2),
        CommitteeMember(persona_id="per_1", authoring_weight=3),
    ]
    with pytest.raises(ValidationError, match="more than once"):
        committee(members=twice)


@pytest.mark.unit
def test_a_member_weight_is_on_the_persona_weight_scale():
    with pytest.raises(ValidationError):
        CommitteeMember(persona_id="per_1", authoring_weight=5)
    assert CommitteeMember(persona_id="per_1", authoring_weight=0).authoring_weight == 0


@pytest.mark.unit
def test_a_committee_name_is_trimmed_and_required():
    assert committee(name="  Procurement  ").name == "Procurement"
    with pytest.raises(ValidationError):
        committee(name="   ")


@pytest.mark.record_store
@pytest.mark.component
async def test_removing_a_persona_drops_it_from_every_committee_of_its_project_only(store: Store):
    sibling = ProjectScope(workspace_id=WORKSPACE_ID, project_id="proj_sibling")
    await store.committees.insert(SCOPE, committee("com_1"))
    await store.committees.insert(SCOPE, committee("com_2", name="Finance"))
    await store.committees.insert(sibling, committee("com_3", project_id="proj_sibling"))
    await store.committees.remove_member(SCOPE, "per_1")
    for committee_id in ("com_1", "com_2"):
        found = await store.committees.get(SCOPE, committee_id)
        assert found is not None
        assert [m.persona_id for m in found.members] == ["per_2"]
    untouched = await store.committees.get(sibling, "com_3")
    assert untouched is not None and len(untouched.members) == 2


@pytest.mark.record_store
@pytest.mark.component
async def test_a_committee_left_with_no_members_stays_until_someone_edits_or_deletes_it(store: Store):
    """Pruning never deletes a committee the founder named; it reads as empty, and judging with it is refused."""
    await store.committees.insert(SCOPE, committee(members=[CommitteeMember(persona_id="per_1", authoring_weight=2)]))
    await store.committees.remove_member(SCOPE, "per_1")
    found = await store.committees.get(SCOPE, "com_1")
    assert found is not None and found.members == []
