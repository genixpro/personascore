"""Compatibility checks protect customers who pin v1 in their integrations."""

import pytest

from pscore import public_api
from pscore.public_api import compatible

pytestmark = pytest.mark.unit


def test_removing_a_published_method_reports_its_path():
    previous = {"paths": {"/projects": {"get": {"operationId": "projects"}}}, "components": {}}
    assert compatible(previous, {"paths": {"/projects": {}}, "components": {}}) == ["paths//projects/get removed"]


def test_an_optional_property_can_be_added_to_the_response():
    previous = {"paths": {}, "components": {"record": {"properties": {"id": {"type": "string"}}}}}
    current = {"paths": {}, "components": {"record": {"properties": {"id": {"type": "string"}, "name": {"type": "string"}}}}}
    assert compatible(previous, current) == []


def test_sid_cutover_accepts_only_the_approved_identity_change():
    """An in-place identity cutover cannot hide removal or unrelated narrowing."""
    project = {"type": "string", "pattern": "^[a-z0-9]+(?:-[a-z0-9]+)*$"}
    old = {
        "paths": {},
        "components": {
            "schemas": {"Project": {"properties": {"id": {"type": "string", "pattern": "^proj_[A-Za-z0-9_-]+$"}}}}
        },
    }
    new = {
        "paths": {},
        "components": {"schemas": {"Project": {"properties": {"id": project}}}},
        "x-personascore-identifiers": "semantic-v1",
    }
    assert compatible(old, new) == []
    project["pattern"] = "^anything$"
    assert compatible(old, new) == ["components/schemas/Project/properties/id/pattern changed"]


def test_an_approved_cutover_does_not_allow_a_different_contract_change(monkeypatch):
    """An approved release pair cannot hide a later break on either side."""
    old = {"paths": {"/scores": {"get": {}, "post": {}}}, "components": {}}
    approved = {"paths": {"/scores": {"post": {}}}, "components": {}}
    unrelated = {"paths": {}, "components": {}}
    monkeypatch.setattr(public_api, "SCORING_CUTOVER", (public_api.fingerprint(old), public_api.fingerprint(approved)))
    assert public_api.release_problems(old, approved) == []
    assert public_api.release_problems(old, unrelated) == ["paths//scores removed"]


def test_clean_root_must_match_the_approved_private_contract():
    """A first commit with missing history cannot silently introduce a breaking contract."""
    contract = {"paths": {}, "components": {}}
    approved = public_api.fingerprint(contract)
    assert public_api.root_problems(contract, approved) == []
    assert public_api.root_problems({"paths": {"changed": {}}, "components": {}}, approved)
