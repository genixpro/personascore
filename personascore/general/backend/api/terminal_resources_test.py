"""Hosted commands use live member-scoped operations and portable records."""

import re
from pathlib import Path

import pytest

from personascore.conftest import PROJECT_ID
from personascore.general.backend.api.app import create_app
from personascore.general.backend.api.client_testing import OTHER_USER, api_client
from personascore.general.backend.store import Store
from personascore.general.backend.store.projects import Project

pytestmark = pytest.mark.component


def test_remote_command_catalog_matches_web_routes():
    """Every named remote operation resolves to its advertised HTTP method and resource."""
    from importlib.util import module_from_spec, spec_from_file_location

    root = Path(__file__).resolve().parents[4]
    spec = spec_from_file_location("catalog", root / "personascore/general/developer_cli/src/pscore/remote_catalog.py")
    assert spec and spec.loader
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    paths = create_app().openapi()["paths"]
    missing = []
    for name, (verb, route, description) in module.OPERATIONS.items():
        assert description.strip(), name
        candidates = (path for path, methods in paths.items() if verb.lower() in methods)
        if not any(re.fullmatch(re.sub(r"{\w+}", "[^/]+", path), route) for path in candidates):
            missing.append(name)
    assert not missing, missing


@pytest.mark.record_store
async def test_member_imports_portable_persona_and_other_account_cannot_list_research(
    store: Store, project: Project, monkeypatch
):
    path = f"/api/projects/{PROJECT_ID}/cli"
    async with api_client(store, monkeypatch) as client:
        created = await client.post(path + "/personas", json={"name": "Buyer"})
        assert created.status_code == 201
        personas = (await client.get(f"/api/projects/{PROJECT_ID}/personas")).json()
        assert any(item["id"] == created.json()["id"] for item in personas)
    async with api_client(store, monkeypatch, user=OTHER_USER) as client:
        assert (await client.get(path + "/research")).status_code == 404
