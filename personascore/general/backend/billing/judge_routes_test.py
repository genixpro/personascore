"""The owner builds a Judge and the project uses the price shown in its workspace."""

import pytest

from personascore.conftest import PROJECT_ID, WORKSPACE_ID
from personascore.general.backend.api.client_testing import OTHER_USER, api_client
from personascore.ontology.backend.enums import MemberRole

pytestmark = [pytest.mark.component, pytest.mark.record_store]


async def test_workspace_owner_creates_previews_revises_and_archives(store, project, monkeypatch):
    path = f"/api/workspaces/{WORKSPACE_ID}/judges"
    async with api_client(store, monkeypatch) as client:
        library = (await client.get(path)).json()
        assert library["owner"] and library["judges"][0]["credits_per_scorecard"] == "1"
        config = {"models": [{"model": "gpt-6-luna", "effort": "high", "repeats": 1}], "criteria_per_call": 3}
        body = {"name": "Quick", "config": config}
        price = (await client.post(path + "/preview", json=config)).json()
        saved = (await client.post(path, json=body)).json()
        assert saved["credits_per_scorecard"] == price and float(price) > 0
        route = f"{path}/{saved['id']}"
        assert (await client.put(route, json=body | {"name": "Quick review"})).json()["revision"] == 2
        assert (await client.put(route, json=body)).status_code == 409
        assert (
            await client.post(path + "/preview", json=config | {"models": [{**config["models"][0], "model": "unknown"}]})
        ).status_code == 422
        assert (await client.put(route, json=body | {"revision": 2, "archived": True})).status_code == 200
        assert [judge["id"] for judge in (await client.get(f"/api/projects/{PROJECT_ID}/judges")).json()["judges"]] == [
            "standard",
            "premium",
        ]
    await store.memberships.add(WORKSPACE_ID, OTHER_USER.user_id, MemberRole.member)
    async with api_client(store, monkeypatch, user=OTHER_USER) as client:
        assert not (await client.get(path)).json()["owner"]
        assert (await client.post(path, json=body)).status_code == 403
        assert (await client.put(route, json=body)).status_code == 403


async def test_estimate_prices_the_judge_and_each_model_on_its_own(store, project, monkeypatch):
    path = f"/api/workspaces/{WORKSPACE_ID}/judges"
    luna = {"model": "gpt-6-luna", "effort": "medium", "repeats": 1}
    haiku = {"model": "claude-haiku-5-5", "effort": "medium", "repeats": 3}
    async with api_client(store, monkeypatch) as client:
        config = {"models": [luna, haiku], "criteria_per_call": 2}
        estimate = (await client.post(path + "/estimate", json=config)).json()
        assert estimate["credits_per_scorecard"] == (await client.post(path + "/preview", json=config)).json()
        # Each entry costs what a Judge made of that entry alone would, in the order given.
        alone = [(await client.post(path + "/preview", json=config | {"models": [m]})).json() for m in (luna, haiku)]
        assert estimate["models"] == alone and alone[0] != alone[1]
        unknown = config | {"models": [luna, {**haiku, "model": "unknown"}]}
        assert (await client.post(path + "/estimate", json=unknown)).status_code == 422
        many = config | {"models": [luna] * 11}
        assert (await client.post(path + "/estimate", json=many)).status_code == 422


async def test_deployment_model_selection_controls_edits_and_new_quotes(store, project, monkeypatch):
    from personascore.general.backend.config import Settings

    settings = Settings(judge_models=["gpt-6-luna"])
    async with api_client(store, monkeypatch, settings=settings) as client:
        path = f"/api/workspaces/{WORKSPACE_ID}/judges"
        catalog = (await client.get(path)).json()
        assert set(catalog["models"]) == {"gpt-6-luna"}
        config = {"models": [{"model": "claude-haiku-5-5", "repeats": 1, "effort": "medium"}], "criteria_per_call": 1}
        assert (await client.post(path + "/preview", json=config)).status_code == 422


async def test_self_hosted_judge_library_offers_the_configured_model_at_zero_credits(store, project, monkeypatch):
    from personascore.general.backend.config import Settings

    settings = Settings(
        deployment_preset="local",
        auth_mode="password",
        standard_judge_model="openai:operator-model",
        openai_api_key="offline",
    )
    async with api_client(store, monkeypatch, settings=settings) as client:
        path = f"/api/workspaces/{WORKSPACE_ID}/judges"
        catalog = (await client.get(path)).json()
        assert set(catalog["models"]) == {settings.standard_judge_model}
        assert catalog["judges"][0]["credits_per_scorecard"] == "0"
        config = catalog["judges"][0]["config"]
        assert (await client.post(path + "/preview", json=config)).json() == "0"
        free = (await client.post(path + "/estimate", json=config)).json()
        assert free == {"credits_per_scorecard": "0", "models": ["0"]}
        config["models"][0]["model"] = "openai:unconfigured"
        assert (await client.post(path + "/preview", json=config)).status_code == 422
