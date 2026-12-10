"""The improvements API: saved and ready-made formats, the price of an AI improvement, starting one and reading it.

What the job does with a started improvement is tested in runs_test.py; here the routes are driven as the web app
drives them, with the model replaced by the scripted double.
"""

from __future__ import annotations

from typing import Any

import pytest

from personascore.conftest import PROJECT_ID
from personascore.general.backend import work
from personascore.general.backend.api.client_testing import OTHER_USER, api_client
from personascore.general.backend.config import Settings
from personascore.general.backend.store import Store
from personascore.general.backend.store.projects import Project
from personascore.general.backend.store.store_testing import SCOPE, ai_improvement, scorecard, version
from personascore.general.backend.store.store_testing import job as queued_job
from personascore.improvements.backend import routes
from personascore.improvements.backend.improvements_testing import hero, scripted
from personascore.improvements.backend.writing import Workbench, execute_ai_improvement
from personascore.ontology.backend.enums import JobKind

pytestmark = [pytest.mark.record_store, pytest.mark.component]

FORMATS = f"/api/projects/{PROJECT_ID}/content-formats"
IMPROVEMENTS = f"/api/projects/{PROJECT_ID}/improvements"
AI = f"{IMPROVEMENTS}/ai"
HERO: dict[str, Any] = {
    "name": "Hero",
    "description": "The top of a page.",
    "fields": [
        {"label": "Headline", "kind": "text", "instructions": "The one promise.", "max_length": 60},
        {"label": "Subheadline", "kind": "text", "max_length": 140},
    ],
}
OWN = {"headline": "Analytics for shops", "subheadline": "See your numbers."}


def _start(**fields: Any) -> dict[str, Any]:
    """The body the wizard posts to start a quick improvement of a hero with one scorecard."""
    body: dict[str, Any] = {
        "request_id": "req-1",
        "name": "Home page hero",
        "format": HERO,
        "scorecard_revision_ids": ["card_1"],
        "size": "quick",
    }
    return body | fields


async def _ready(store: Store) -> None:
    await store.scorecards.insert(SCOPE, scorecard("card_1"))
    await store.wallet.open(SCOPE.workspace)
    await store.wallet.post(SCOPE.workspace, "purchase-test", "purchase", 100)


async def test_ready_made_formats_are_offered_complete_with_where_their_limits_come_from(
    store: Store, project: Project, monkeypatch: pytest.MonkeyPatch
):
    async with api_client(store, monkeypatch) as client:
        templates = (await client.get(f"{FORMATS}/templates")).json()
    by_id = {t["id"]: t for t in templates}
    assert templates[0]["id"] == "plain_text" and {"hero", "pricing", "google_search_ad"} <= set(by_id)
    ad = by_id["google_search_ad"]
    headline = ad["fields"][0]
    assert (ad["limits"], headline["key"], headline["max_length"], headline["repeat"]) == (
        "platform",
        "headlines",
        30,
        {"at_least": 3, "at_most": 15},
    )
    assert all(t["use"] and t["fields"] for t in templates)


async def test_a_format_is_saved_listed_saved_over_and_removed(
    store: Store, project: Project, monkeypatch: pytest.MonkeyPatch
):
    async with api_client(store, monkeypatch) as client:
        saved = await client.post(FORMATS, json=HERO)
        assert saved.status_code == 201, saved.text
        fmt = saved.json()
        # The keys content is stored under are made by code from the labels; the founder never names them.
        assert [f["key"] for f in fmt["fields"]] == ["headline", "subheadline"]
        assert [f["id"] for f in (await client.get(FORMATS)).json()] == [fmt["id"]]
        shorter = HERO | {"name": "Short hero", "fields": [HERO["fields"][0] | {"max_length": 40}]}
        again = await client.put(f"{FORMATS}/{fmt['id']}", json=shorter)
        assert (again.status_code, again.json()["name"], again.json()["fields"][0]["max_length"]) == (200, "Short hero", 40)
        assert (await client.delete(f"{FORMATS}/{fmt['id']}")).status_code == 204
        assert (await client.get(FORMATS)).json() == []
        assert (await client.put(f"{FORMATS}/{fmt['id']}", json=HERO)).status_code == 404
        assert (await client.delete(f"{FORMATS}/{fmt['id']}")).status_code == 404


async def test_a_format_that_could_not_be_filled_in_is_refused_with_the_reason(
    store: Store, project: Project, monkeypatch: pytest.MonkeyPatch
):
    backwards = HERO | {"fields": [{"label": "Headline", "kind": "text", "min_length": 50, "max_length": 10}]}
    no_choices = HERO | {"fields": [{"label": "Tone", "kind": "choice", "choices": ["Plain"]}]}
    async with api_client(store, monkeypatch) as client:
        for body, reason in [(backwards, "at least as large"), (no_choices, "two"), (HERO | {"fields": []}, "fields")]:
            refused = await client.post(FORMATS, json=body)
            assert refused.status_code == 422 and reason in refused.text, refused.text


async def test_checking_a_format_gives_every_field_its_key_and_keeps_the_keys_it_had(
    store: Store, project: Project, monkeypatch: pytest.MonkeyPatch
):
    """The key is where a field's content is kept, so renaming a field must not move content already typed."""
    plan = {"label": "Plans", "kind": "group", "fields": [{"label": "Plan name", "kind": "text"}]}
    renamed = {"label": "Main headline", "kind": "text", "key": "headline"}
    body = HERO | {"fields": [renamed, {"label": "Main headline", "kind": "text"}, plan]}
    async with api_client(store, monkeypatch) as client:
        checked = await client.post(f"{FORMATS}/check", json=body)
        assert checked.status_code == 200, checked.text
        fields = checked.json()["fields"]
        assert [f["key"] for f in fields] == ["headline", "main_headline", "plans"]
        assert fields[2]["fields"][0]["key"] == "plan_name"
        refused = await client.post(f"{FORMATS}/check", json=HERO | {"fields": [plan | {"fields": []}]})
        assert refused.status_code == 422 and "a group needs at least one field" in refused.text
        assert await store.content_formats.list(SCOPE) == []


async def test_a_project_keeps_a_bounded_number_of_formats(store: Store, project: Project, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(routes, "MAX_SAVED", 1)
    async with api_client(store, monkeypatch) as client:
        assert (await client.post(FORMATS, json=HERO)).status_code == 201
        full = await client.post(FORMATS, json=HERO)
        assert (full.status_code, full.json()["detail"]) == (409, routes.TOO_MANY)


async def test_the_quote_says_what_the_most_an_improvement_can_cost_is_made_of(
    store: Store, project: Project, monkeypatch: pytest.MonkeyPatch
):
    await store.scorecards.insert(SCOPE, scorecard("card_1"))
    async with api_client(store, monkeypatch) as client:
        asked = {"scorecard_revision_ids": ["card_1"], "size": "standard", "has_starting": True}
        quote = (await client.post(f"{AI}/quote", json=asked)).json()
        # 15 new versions and the founder's version once, then three finalists and that version again.
        assert (quote["maximum_credits"], quote["gradings"], quote["scorecards"], quote["versions"], quote["rounds"]) == (
            "20",
            20,
            1,
            15,
            3,
        )
        # A new workspace holds 8 credits, so the quote says how many more this needs.
        assert quote["shortfall_credits"] == "12"
        missing = await client.post(f"{AI}/quote", json=asked | {"scorecard_revision_ids": ["card_none"]})
        assert missing.status_code == 409


async def test_an_improvement_is_started_followed_and_read_with_its_versions_best_first(
    store: Store, project: Project, monkeypatch: pytest.MonkeyPatch, queue: work.MemoryQueue
):
    await _ready(store)
    async with api_client(store, monkeypatch) as client:
        started = await client.post(AI, json=_start(starting=OWN, goal="Make a head of product read on."))
        assert started.status_code == 201, started.text
        opt = started.json()
        assert (
            opt["name"],
            opt["ai"]["format_name"],
            opt["ai"]["rounds"],
            opt["ai"]["rounds_done"],
            opt["ai"]["final_check_completed"],
        ) == (
            "Home page hero",
            "Hero",
            2,
            0,
            False,
        )
        assert (opt["scorecards"], opt["ai"]["job"]["state"], opt["ai"]["job"]["total"]) == (
            [{"scorecard_revision_id": "card_1", "name": "First impression"}],
            "queued",
            13,
        )
        assert len(queue.tasks) == 1
        # Sending the same request again starts nothing new.
        assert (await client.post(AI, json=_start(starting=OWN))).json()["id"] == opt["id"]
        waiting = (await client.get(f"{IMPROVEMENTS}/{opt['id']}")).json()
        assert ([c["label"] for c in waiting["versions"]], waiting["outcome"]) == (["Your version"], None)

        round_1 = [hero("Dashboards for shops"), hero("Know your numbers")]
        scores = {"Analytics for shops": [40, 44], "Know your numbers": [70, 74], "Dashboards for shops": 55}
        script = scripted([round_1, []], scores, store=store)
        await execute_ai_improvement(Workbench(store, script.llm, Settings()), SCOPE, opt["id"])

        done = (await client.get(f"{IMPROVEMENTS}/{opt['id']}")).json()
        progress = done["ai"]
        assert (
            progress["job"]["state"],
            progress["rounds_done"],
            progress["final_check_completed"],
            done["best_score"],
        ) == (
            "done",
            2,
            True,
            72.0,
        )
        assert [(c["content"]["headline"], c["score"], c["checks"]) for c in done["versions"]] == [
            ("Know your numbers", 72.0, 2),
            ("Dashboards for shops", 55.0, 2),
            ("Analytics for shops", 42.0, 2),
        ]
        best = done["versions"][0]
        assert (done["best_version_id"], done["starting_version_id"], done["outcome"]) == (
            best["id"],
            done["versions"][2]["id"],
            "better",
        )
        assert (best["low"], best["high"], best["origin"], [f["key"] for f in done["fields"]]) == (
            70.0,
            74.0,
            "fresh",
            ["headline", "subheadline"],
        )
        note = best["gradings"][0]["criterion_results"][0]
        assert (note["score"], note["improvement"], best["gradings"][0]["scorecard_revision_id"]) == (
            70,
            "Sharpen relevance.",
            "card_1",
        )
        listed = (await client.get(IMPROVEMENTS)).json()
        assert [(o["id"], o["mode"], o["best_score"], o["ai"]["job"]["state"]) for o in listed] == [
            (opt["id"], "ai", 72.0, "done")
        ]


@pytest.mark.parametrize(
    ("own", "best", "expected"),
    [((40, 44), (41, 47), "within_noise"), ((60, 64), (50, 52), "not_better"), ((40, 44), (45, 50), "better")],
)
async def test_better_is_only_claimed_when_the_ranges_do_not_overlap(
    store: Store, project: Project, monkeypatch: pytest.MonkeyPatch, own, best, expected
):
    """A gap smaller than the spread between two gradings of the same content is not a difference the judges see."""
    winner = "ver_own" if expected == "not_better" else "ver_new"
    opt = ai_improvement(
        "imp_1", job_id="job_o", starting_version_id="ver_own", best_version_id=winner, final_check_completed=True
    )
    await store.improvements.insert(SCOPE, opt)
    await store.jobs.insert(SCOPE, queued_job("job_o", kind=JobKind.ai_improvement, target_id="imp_1"))
    for cid, (low, high) in [("ver_own", own), ("ver_new", best)]:
        scored = {"check_scores": [low, high], "score": (low + high) / 2, "low": low, "high": high}
        await store.improvement_versions.insert(SCOPE, version(cid, **scored))
    async with api_client(store, monkeypatch) as client:
        assert (await client.get(f"{IMPROVEMENTS}/imp_1")).json()["outcome"] == expected


async def test_an_improvement_that_cannot_start_is_refused_with_the_reason(
    store: Store, project: Project, monkeypatch: pytest.MonkeyPatch, queue: work.MemoryQueue
):
    await _ready(store)
    async with api_client(store, monkeypatch) as client:
        too_long = await client.post(AI, json=_start(starting=OWN | {"headline": "x" * 61}))
        assert too_long.status_code == 409 and "Headline is 61 characters; the most is 60." in too_long.json()["detail"]
        assert (await client.post(AI, json=_start(scorecard_revision_ids=["card_none"]))).status_code == 409
        assert (await client.post(AI, json=_start(scorecard_revision_ids=[]))).status_code == 422
        assert (await client.post(AI, json=_start(format=HERO | {"fields": []}))).status_code == 422
        assert (await client.post(AI, json=_start(size="enormous"))).status_code == 422
        assert (await client.get(f"{IMPROVEMENTS}/imp_missing")).status_code == 404
        assert (await client.post(AI, json=_start())).status_code == 201
        busy = await client.post(AI, json=_start(request_id="req-2"))
        assert (busy.status_code, "already under way" in busy.json()["detail"]) == (409, True)


async def test_too_few_credits_refuses_the_start_with_how_many_more_are_needed(
    store: Store, project: Project, monkeypatch: pytest.MonkeyPatch, queue: work.MemoryQueue
):
    await store.scorecards.insert(SCOPE, scorecard("card_1"))
    async with api_client(store, monkeypatch) as client:
        short = await client.post(AI, json=_start())
        assert short.status_code in (402, 409) and "more credits" in short.text
        assert (await client.get(IMPROVEMENTS)).json() == []


async def test_another_organization_cannot_reach_a_project_s_formats_or_improvements(
    store: Store, project: Project, monkeypatch: pytest.MonkeyPatch, queue: work.MemoryQueue
):
    await _ready(store)
    async with api_client(store, monkeypatch) as client:
        fmt = (await client.post(FORMATS, json=HERO)).json()
        opt = (await client.post(AI, json=_start())).json()
    async with api_client(store, monkeypatch, user=OTHER_USER) as client:
        assert (await client.get(f"{FORMATS}/templates")).status_code == 404
        assert (await client.get(FORMATS)).status_code == 404
        assert (await client.post(f"{FORMATS}/check", json=HERO)).status_code == 404
        assert (await client.post(FORMATS, json=HERO)).status_code == 404
        assert (await client.put(f"{FORMATS}/{fmt['id']}", json=HERO)).status_code == 404
        assert (await client.delete(f"{FORMATS}/{fmt['id']}")).status_code == 404
        quote = {"scorecard_revision_ids": ["card_1"]}
        assert (await client.post(f"{AI}/quote", json=quote)).status_code == 404
        assert (await client.get(IMPROVEMENTS)).status_code == 404
        assert (await client.post(AI, json=_start(request_id="req-9"))).status_code == 404
        assert (await client.get(f"{IMPROVEMENTS}/{opt['id']}")).status_code == 404
    # Nothing the stranger tried changed anything.
    assert len(await store.content_formats.list(SCOPE)) == 1 and len(await store.improvements.list(SCOPE)) == 1
