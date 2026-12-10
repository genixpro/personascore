"""The foreground CLI preserves workspace projects and renders portable card definitions."""

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from personascore.general.backend.terminal_cli import app

pytestmark = [pytest.mark.component]
runner = CliRunner()


def test_workspace_commands_read_a_project_saved_by_a_previous_invocation(tmp_path: Path):
    """Project IDs from machine output work for follow-up operations."""
    assert runner.invoke(app, ["workspace", "init", str(tmp_path)]).exit_code == 0
    created = runner.invoke(app, ["project", "create", "Shop", "--workspace-dir", str(tmp_path), "--output", "json"])
    assert created.exit_code == 0, created.output
    project = json.loads(created.stdout)
    shown = runner.invoke(
        app, ["project", "show", "--workspace-dir", str(tmp_path), "--project", project["id"], "--output", "json"]
    )
    assert shown.exit_code == 0, shown.output
    assert json.loads(shown.stdout)["name"] == "Shop"


def test_scorecard_template_exports_a_reusable_yaml_file(tmp_path: Path):
    """Templates are usable independently of any workspace or model."""
    card = tmp_path / "buyer.yaml"
    exported = runner.invoke(app, ["scorecard", "template", "--out", str(card)])
    assert exported.exit_code == 0, exported.output
    assert "criteria:" in card.read_text()
    assert not (tmp_path / ".personascore").exists()


def _invoke(*args: str):
    result = runner.invoke(app, list(args))
    assert result.exit_code == 0, result.output
    return result


@pytest.fixture
def saved_project(tmp_path: Path) -> list[str]:
    """Initialize a workspace and return the common options for a project in it."""
    _invoke("workspace", "init", str(tmp_path))
    created = _invoke("project", "create", "Shop", "--workspace-dir", str(tmp_path), "--output", "json")
    return ["--workspace-dir", str(tmp_path), "--project", json.loads(created.stdout)["id"]]


def test_a_committee_can_use_a_persona_imported_into_its_project(tmp_path: Path, saved_project: list[str]):
    """A persona defined in YAML is a valid saved committee member."""
    persona = tmp_path / "buyer.yaml"
    persona.write_text("name: Buyer\n")
    bought = _invoke("persona", "add", str(persona), *saved_project, "--output", "json")
    member = json.loads(bought.stdout)["id"]
    committee = tmp_path / "team.json"
    committee.write_text(json.dumps({"name": "Team", "members": [{"persona_id": member, "authoring_weight": 2}]}))
    result = _invoke("committee", "add", str(committee), *saved_project, "--output", "json")
    assert json.loads(result.stdout)["members"] == [
        {"persona_ref": {"kind": "project", "persona_id": member}, "authoring_weight": 2}
    ]


def test_a_suggestion_is_reusable_as_a_persona_definition(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Machine output carries the same validated definition persona add accepts."""
    from personascore.general.backend import terminal_cli
    from personascore.general.backend.store.suggestions import PersonaSuggestion
    from personascore.ontology.backend.enums import BuyingRole

    async def suggest(*_args):
        return [PersonaSuggestion(id="suggestion_1", name="Buyer", buying_role=BuyingRole.user, weight=3, reason="Buys it")]

    monkeypatch.setattr(terminal_cli, "suggest_personas", suggest)
    brief = tmp_path / "brief.yaml"
    brief.write_text("brief: A tool for buyers\n")
    result = _invoke("persona", "suggest", "--product-file", str(brief), "--output", "json")
    definition = json.loads(result.stdout)[0]
    assert definition["name"] == "Buyer" and "reason" not in definition
    assert definition["default_committee_weight"] == 3 and "weight" not in definition
    assert "Generating persona suggestions" in result.stderr


def _research_double(monkeypatch: pytest.MonkeyPatch) -> None:
    from personascore.general.backend import terminal_cli
    from personascore.general.backend.store.research import PersonaResearchReport

    async def research(_llm, settings, role, project):
        return PersonaResearchReport(
            id="res_test",
            workspace_id=role.workspace_id,
            project_id=project.id,
            persona_id=role.id,
            foreground=True,
            model=settings.model_analysis,
            claims=[],
            created_by="local",
            role_summary="Checks the brief.",
        )

    monkeypatch.setattr(terminal_cli, "research_persona", research)


def test_portable_research_emits_foreground_provenance(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """A brief and a persona file are sufficient to call research."""
    _research_double(monkeypatch)
    persona = tmp_path / "buyer.yaml"
    persona.write_text("name: Buyer\n")
    brief = tmp_path / "brief.yaml"
    brief.write_text("brief: A tool for buyers\n")
    research = _invoke("persona", "research", "--product-file", str(brief), "--persona", str(persona), "--output", "json")
    result = json.loads(research.stdout)
    assert result["foreground"] and result["job_id"] is None


def test_workspace_research_persists_as_a_project_record(
    tmp_path: Path,
    saved_project: list[str],
    monkeypatch: pytest.MonkeyPatch,
):
    """Research of a saved persona leaves evidence in the workspace for future commands."""
    _research_double(monkeypatch)
    persona = tmp_path / "buyer.json"
    persona.write_text('{"name":"Buyer"}')
    added = _invoke("persona", "add", str(persona), *saved_project, "--output", "json")
    role = json.loads(added.stdout)
    assert json.loads(_invoke("persona", "show", role["id"], *saved_project, "--output", "json").stdout) == role
    _invoke("persona", "research", "--persona-id", role["id"], *saved_project, "--output", "json")
    research = next((tmp_path / ".personascore" / "research").rglob("res_test.json"))
    assert json.loads(research.read_text())["data"]["persona_id"] == role["id"]
    shown = _invoke("persona", "research-show", "res_test", *saved_project, "--output", "json")
    assert json.loads(shown.stdout)["id"] == "res_test"


def _fake_grader(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    from pypdf import PdfWriter

    from personascore.general.backend import terminal_cli, terminal_context
    from personascore.ontology.backend.enums import CardTemplate
    from personascore.scorecards.backend.grading import Finding
    from personascore.scorecards.backend.grading_testing import replying_with_findings
    from personascore.scorecards.backend.templates import template_criteria

    findings = [
        Finding(criterion=c.id, score=80, page=1, evidence="A claim", improvement="Add proof")
        for c in template_criteria(CardTemplate.first_impression)
    ]

    def scripted(*_args, **_kwargs):
        return replying_with_findings(findings)

    monkeypatch.setattr(terminal_cli, "LlmRun", scripted)
    monkeypatch.setattr(terminal_context, "LlmRun", scripted)
    file = tmp_path / "capture.pdf"
    writer = PdfWriter()
    writer.add_blank_page(width=1440, height=900)
    writer.write(file)
    return file


def test_one_off_grading_outputs_evidence_without_initializing_a_workspace(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """The PDF path and one card are sufficient to run a scriptable score."""
    file = _fake_grader(tmp_path, monkeypatch)
    card = tmp_path / "card.yaml"
    _invoke("scorecard", "template", "--out", str(card))
    result = _invoke("score", "run", "--pdf", str(file), "--scorecard-file", str(card), "--output", "json")
    report = json.loads(result.stdout)
    evaluation = report["evaluations"][0]
    assert evaluation["score"] == 80 and evaluation["criterion_results"][0]["evidence"] == "A claim"
    assert evaluation["sample_scores"] and evaluation["scorecard_revision_id"] is None
    assert not (tmp_path / ".personascore").exists()


def test_scoring_then_reading_the_saved_run_preserves_revision_and_evidence(
    tmp_path: Path,
    saved_project: list[str],
    monkeypatch: pytest.MonkeyPatch,
):
    """A later invocation can retrieve the same pinned revision and captured PDF."""
    file = _fake_grader(tmp_path, monkeypatch)
    yaml_card = tmp_path / "card.yaml"
    _invoke("scorecard", "template", "--out", str(yaml_card))
    added = _invoke("scorecard", "add", str(yaml_card), *saved_project, "--output", "json")
    scorecard_revision_id = json.loads(added.stdout)["id"]
    result = _invoke(
        "score", "run", "--pdf", str(file), "--scorecard-revision", scorecard_revision_id, *saved_project, "--output", "json"
    )
    saved = json.loads(result.stdout)
    copy = tmp_path / "exported.pdf"
    read = _invoke("score", "show", saved["id"], *saved_project, "--output", "json", "--evidence-out", str(copy))
    assert copy.read_bytes() == file.read_bytes()
    assert json.loads(read.stdout) == saved
    assert saved["report"]["evaluations"][0]["scorecard_revision_id"] == scorecard_revision_id
    assert (tmp_path / ".personascore" / saved["evidence"]).read_bytes() == file.read_bytes()


def test_score_reports_input_errors_on_stderr(tmp_path: Path):
    """Invalid file input fails without producing broken JSON on stdout."""
    missing = tmp_path / "missing.yaml"
    result = runner.invoke(app, ["score", "run", "--scorecard-file", str(missing), "--output", "json"])
    assert result.exit_code == 1 and not result.stdout
    assert "missing.yaml" in result.stderr


def test_writing_an_export_requires_explicit_overwrite(tmp_path: Path):
    """A repeated command retains an existing file until the caller selects overwrite."""
    card = tmp_path / "card.json"
    card.write_text("original")
    refused = runner.invoke(app, ["scorecard", "template", "--out", str(card)])
    assert refused.exit_code == 2 and card.read_text() == "original"
    _invoke("scorecard", "template", "--out", str(card), "--overwrite")
    assert json.loads(card.read_text())["criteria"]


def test_revising_a_card_preserves_the_old_versions_for_scoring(tmp_path: Path, saved_project: list[str]):
    """A revised card receives a new identity and its original remains retrievable."""
    card = tmp_path / "card.yaml"
    _invoke("scorecard", "template", "--out", str(card))
    original = json.loads(_invoke("scorecard", "add", str(card), *saved_project, "--output", "json").stdout)
    card.write_text(card.read_text().replace("First impression", "Revised card"))
    revision = json.loads(
        _invoke(
            "scorecard",
            "publish-revision",
            original["scorecard_id"],
            "--base-scorecard-revision-id",
            original["id"],
            "--scorecard-file",
            str(card),
            *saved_project,
            "--output",
            "json",
        ).stdout
    )
    assert revision["revision_number"] == 2 and revision["scorecard_id"] == original["scorecard_id"]
    read = _invoke("scorecard", "show", original["id"], *saved_project, "--output", "json")
    assert json.loads(read.stdout) == original
    stale = runner.invoke(
        app,
        [
            "scorecard",
            "publish-revision",
            original["scorecard_id"],
            "--base-scorecard-revision-id",
            original["id"],
            "--scorecard-file",
            str(card),
            *saved_project,
        ],
    )
    assert stale.exit_code == 1 and "current revision" in stale.stderr


def test_archiving_removes_a_card_from_the_active_library(tmp_path: Path, saved_project: list[str]):
    """Archived and historical revisions keep their identities for existing runs."""
    card = tmp_path / "card.yaml"
    _invoke("scorecard", "template", "--out", str(card))
    original = json.loads(_invoke("scorecard", "add", str(card), *saved_project, "--output", "json").stdout)
    archived = json.loads(
        _invoke("scorecard", "archive", original["scorecard_id"], *saved_project, "--output", "json").stdout
    )
    active = _invoke("scorecard", "list", *saved_project, "--output", "json")
    archived_list = _invoke("scorecard", "list", "--archived", *saved_project, "--output", "json")
    assert json.loads(active.stdout) == []
    assert json.loads(archived_list.stdout) == [archived]
    assert archived["id"] == original["id"]


def test_analyzing_a_site_produces_a_brief_ready_to_save(
    tmp_path: Path,
    saved_project: list[str],
    monkeypatch: pytest.MonkeyPatch,
):
    """A proposal can replace the product brief by explicit operator choice."""
    from personascore.general.backend import terminal_authoring
    from personascore.workspace.backend.analysis import ProductReading

    async def reading(*_args):
        return ProductReading(could_read=True, description="Shop tool", category="Analytics", alternatives=["One"])

    monkeypatch.setattr(terminal_authoring, "read_product", reading)
    brief = tmp_path / "brief.yaml"
    _invoke("project", "analyze", "https://example.com", "--out", str(brief))
    _invoke("project", "set-product", str(brief), *saved_project)
    project = json.loads(_invoke("project", "show", *saved_project, "--output", "json").stdout)
    assert project["product"]["description"] == "Shop tool"


def test_working_with_formats_preserves_validated_content(tmp_path: Path):
    """The format emitted by a template can validate a starting candidate."""
    listing = _invoke("content-format", "templates", "--output", "json")
    assert any(item["id"] == "plain_text" for item in json.loads(listing.stdout))
    definition = tmp_path / "format.yaml"
    _invoke("content-format", "template", "plain_text", "--out", str(definition))
    content = tmp_path / "content.json"
    fields = json.loads(_invoke("content-format", "template", "plain_text", "--output", "json").stdout)["fields"]
    example = {fields[0]["key"]: "A short pitch"}
    content.write_text(json.dumps(example))
    checked = _invoke("content-format", "check", str(definition), str(content), "--output", "json")
    assert json.loads(checked.stdout) == example


def test_ai_writes_uses_the_final_check_and_persists_the_report(
    tmp_path: Path,
    saved_project: list[str],
    monkeypatch: pytest.MonkeyPatch,
):
    """A saved AI writes improvement ranks versions with the normal second grading."""
    from personascore.general.backend import terminal_writing
    from personascore.improvements.backend.improvements_testing import hero, scripted

    card = tmp_path / "card.yaml"
    card_model = json.loads(_invoke("scorecard", "template", "--output", "json").stdout)
    card.write_text(json.dumps(card_model))
    scorecard_revision_id = json.loads(
        _invoke("scorecard", "add", str(card.with_suffix(".yaml")), *saved_project, "--output", "json").stdout
    )["id"]
    fmt = tmp_path / "hero.json"
    _invoke("content-format", "template", "hero", "--out", str(fmt))
    saved_format = _invoke("content-format", "save", str(fmt), *saved_project, "--output", "json")
    format_id = json.loads(saved_format.stdout)["id"]
    assert json.loads(_invoke("content-format", "list", *saved_project, "--output", "json").stdout)[0]["id"] == format_id
    _invoke("content-format", "save", str(fmt), "--replace", format_id, *saved_project)

    def candidate(headline: str):
        entry = hero(headline)
        entry["content"]["button_label"] = "Try it"
        return entry

    starting = tmp_path / "starting.json"
    starting.write_text(json.dumps(candidate("Current text")["content"]))
    script = scripted(
        [[candidate("Better result")], [candidate("Another choice")]],
        {"Better result": [90, 70], "Another choice": [55, 55]},
        criteria=[criterion["id"] for criterion in card_model["criteria"]],
    )
    monkeypatch.setattr(terminal_writing, "foreground_llm", lambda *_: script.llm)
    result = _invoke(
        "improve",
        "write",
        "Landing page",
        "--format-id",
        format_id,
        "--scorecard-revision",
        scorecard_revision_id,
        "--size",
        "quick",
        "--starting",
        str(starting),
        *saved_project,
        "--output",
        "json",
    )
    report = json.loads(result.stdout)
    assert report["improvement"]["best_score"] == 80 and report["improvement"]["ai"]["final_check_completed"]
    restored = _invoke("improve", "show", report["id"], *saved_project, "--output", "json")
    assert json.loads(restored.stdout) == report


def test_drafting_a_scorecard_uses_the_saved_committee(
    tmp_path: Path,
    saved_project: list[str],
    monkeypatch: pytest.MonkeyPatch,
):
    """The workspace draft is informed by the committee's validated persona and seat weight."""
    from personascore.general.backend import terminal_authoring
    from personascore.general.backend.store.scorecards import CALIBRATED_SCORES, Anchor, CalibrationRecord, Criterion

    persona = tmp_path / "buyer.yaml"
    persona.write_text("name: Buyer\n")
    bought = _invoke("persona", "add", str(persona), *saved_project, "--output", "json")
    member = json.loads(bought.stdout)["id"]
    committee = tmp_path / "team.json"
    committee.write_text(json.dumps({"name": "Team", "members": [{"persona_id": member, "authoring_weight": 2}]}))
    result = _invoke("committee", "add", str(committee), *saved_project, "--output", "json")
    team_id = json.loads(result.stdout)["id"]

    async def draft(*_args, inputs):
        ((p, _research, weight),) = inputs.sources
        assert p.name == "Buyer" and weight == 2
        criterion = Criterion(
            id="evidence",
            title="Is the claim supported?",
            weight=1,
            anchors=[Anchor(score=score, text=f"Example for score {score}") for score in CALIBRATED_SCORES],
        )
        return [criterion], CalibrationRecord(policy=1, rubric_version=1, outcome="passed")

    monkeypatch.setattr(terminal_authoring, "draft_rubric", draft)
    result = _invoke(
        "scorecard", "draft", "Buyer", "Check evidence", "--committee", team_id, *saved_project, "--output", "json"
    )
    assert json.loads(result.stdout)["authoring_source"]["committee_id"] == team_id


def test_an_improvement_decision_can_use_two_comparable_local_pdfs(
    tmp_path: Path,
    saved_project: list[str],
    monkeypatch: pytest.MonkeyPatch,
):
    """A stable subject lets a team compare different evidence files without losing their identities."""
    pdf = _fake_grader(tmp_path, monkeypatch)
    revised = tmp_path / "revision.pdf"
    revised.write_bytes(pdf.read_bytes())
    card = tmp_path / "card.yaml"
    _invoke("scorecard", "template", "--out", str(card))
    common = ["--comparison-label", "pricing", "--scorecard-file", str(card), *saved_project, "--output", "json"]
    baseline = json.loads(_invoke("score", "run", "--pdf", str(pdf), *common).stdout)
    goal = json.loads(
        _invoke("improve", "start", "Improve proof", baseline["id"], *saved_project, "--output", "json").stdout
    )
    assert goal["mode"] == "human" and goal["starting_version_id"] == baseline["id"]
    too_early = runner.invoke(
        app,
        [
            "improve",
            "decide",
            goal["id"],
            baseline["id"],
            "Ship",
            *saved_project,
            "--output",
            "json",
        ],
    )
    assert too_early.exit_code == 1 and "later score" in too_early.stderr
    changed = json.loads(_invoke("score", "run", "--pdf", str(revised), *common).stdout)
    closed = _invoke("improve", "decide", goal["id"], changed["id"], "Ship", *saved_project, "--output", "json")
    assert json.loads(closed.stdout)["decision"] == {"version_id": changed["id"], "note": "Ship"}
    listed = _invoke("improve", "list", *saved_project, "--output", "json")
    assert json.loads(listed.stdout) == [json.loads(closed.stdout)]


def test_portable_ai_writes_uses_definitions_without_a_workspace(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """A set of standalone inputs produces a ranked report without creating local memory."""
    from personascore.general.backend import terminal_writing
    from personascore.improvements.backend.improvements_testing import scripted

    card = tmp_path / "card.json"
    _invoke("scorecard", "template", "--out", str(card))
    brief = tmp_path / "brief.yaml"
    brief.write_text("brief: Shop analytics\n")
    fmt = tmp_path / "format.json"
    _invoke("content-format", "template", "plain_text", "--out", str(fmt))
    script = scripted(
        [[{"idea": "Clearer", "content": {"text": "Shop analytics in one place."}}], []],
        {},
        criteria=[item["id"] for item in json.loads(card.read_text())["criteria"]],
    )
    monkeypatch.setattr(terminal_writing, "foreground_llm", lambda *_: script.llm)
    report = _invoke(
        "improve",
        "write",
        "Pitch",
        "--product-file",
        str(brief),
        "--scorecard-file",
        str(card),
        "--format",
        str(fmt),
        "--output",
        "json",
        "--size",
        "quick",
    )
    assert json.loads(report.stdout)["improvement"]["best_score"] == 50
    assert not (tmp_path / ".personascore").exists()


def test_editing_a_saved_committee_keeps_omitted_members(tmp_path: Path, saved_project: list[str]):
    """A partial edit leaves the saved roster in place."""
    seed = tmp_path / "persona.yaml"
    seed.write_text("name: Buyer\n")
    persona = json.loads(_invoke("persona", "add", str(seed), *saved_project, "--output", "json").stdout)
    definition = tmp_path / "team.json"
    definition.write_text(json.dumps({"name": "Team", "members": [{"persona_id": persona["id"], "authoring_weight": 1}]}))
    before = json.loads(_invoke("committee", "add", str(definition), *saved_project, "--output", "json").stdout)
    definition.write_text(json.dumps({"name": "New name"}))
    result = _invoke("committee", "edit", before["id"], str(definition), *saved_project, "--output", "json")
    edited = json.loads(result.stdout)
    assert (edited["name"], edited["members"]) == ("New name", before["members"])


def test_projects_can_be_discovered_from_a_workspace_directory(tmp_path: Path, saved_project: list[str]):
    """Listing opens only initialized project records within the workspace."""
    workspace = saved_project[1]
    listed = _invoke("project", "list", "--workspace-dir", workspace, "--output", "json")
    assert [item["id"] for item in json.loads(listed.stdout)] == [saved_project[-1]]


def test_installation_project_shares_identity_and_records_with_web(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """A local caller can create a web project without a running HTTP server or portable workspace."""
    from personascore.general.backend.config import get_settings

    monkeypatch.setenv("RECORD_STORE_BACKEND", "filesystem")
    monkeypatch.setenv("RECORD_STORE_ROOT", str(tmp_path / "records"))
    monkeypatch.setenv("AUTH_DEV_USER", "operator@example.org")
    get_settings.cache_clear()
    try:
        project = json.loads(_invoke("project", "create", "Shared", "--output", "json").stdout)
        assert project["created_by"] == "dev:operator@example.org"
        listed = json.loads(_invoke("project", "list", "--output", "json").stdout)
        assert [item["id"] for item in listed] == [project["id"]]
        brief = tmp_path / "brief.json"
        brief.write_text('{"description":"Updated from CLI"}')
        _invoke("project", "set-product", str(brief), "--project", project["id"])
        shown = json.loads(_invoke("project", "show", "--project", project["id"], "--output", "json").stdout)
        assert shown["product"]["description"] == "Updated from CLI"
        selected = ["--project", project["id"], "--output", "json"]
        seed = tmp_path / "persona.yaml"
        seed.write_text("name: Buyer")
        persona = json.loads(_invoke("persona", "add", str(seed), *selected).stdout)
        assert persona["created_by"] == project["created_by"]
        assert json.loads(_invoke("persona", "show", persona["id"], *selected).stdout) == persona
        committee = tmp_path / "committee.json"
        committee.write_text(
            json.dumps({"name": "Buyers", "members": [{"persona_id": persona["id"], "authoring_weight": 1}]})
        )
        group = json.loads(_invoke("committee", "add", str(committee), *selected).stdout)
        committee.write_text('{"name":"Team"}')
        edited = json.loads(_invoke("committee", "edit", group["id"], str(committee), *selected).stdout)
        assert edited["name"] == "Team" and edited["members"] == group["members"]
        fmt = tmp_path / "format.json"
        _invoke("content-format", "template", "hero", "--out", str(fmt))
        saved = json.loads(_invoke("content-format", "save", str(fmt), *selected).stdout)
        assert json.loads(_invoke("content-format", "list", *selected).stdout)[0]["id"] == saved["id"]
        monkeypatch.setenv("AUTH_DEV_USER", "other@example.org")
        get_settings.cache_clear()
        denied = runner.invoke(app, ["project", "show", "--project", project["id"]])
        assert denied.exit_code == 1
        assert "not found" in denied.output.lower()
    finally:
        get_settings.cache_clear()


@pytest.mark.record_store
def test_installation_grades_are_visible_with_their_evidence(installation_environment, tmp_path, monkeypatch):
    """CLI job submission publishes the same score, PDF and paid job that web clients read."""
    from personascore.general.backend.config import get_settings
    from personascore.general.backend.store import get_files
    from personascore.general.backend.work import LocalQueue
    from personascore.general.backend.work.queue import set_queue
    from personascore.scorecards.backend import runs

    for name, value in {
        **installation_environment,
        "ARTIFACT_STORE_ROOT": str(tmp_path / "files"),
        "AUTH_DEV_USER": "operator@example.org",
    }.items():
        monkeypatch.setenv(name, value)
    get_settings.cache_clear()
    get_files.cache_clear()
    set_queue(LocalQueue())
    try:
        from personascore.general.backend import terminal_cli

        pdf = _fake_grader(tmp_path, monkeypatch)
        monkeypatch.setattr(runs, "LlmRun", terminal_cli.LlmRun)
        project = json.loads(_invoke("project", "create", "Shop", "--output", "json").stdout)
        selected = ["--project", project["id"], "--output", "json"]
        path = tmp_path / "card.yaml"
        _invoke("scorecard", "template", "--out", str(path))
        card = json.loads(_invoke("scorecard", "add", str(path), *selected).stdout)
        run = json.loads(_invoke("score", "run", "--pdf", str(pdf), "--scorecard-revision", card["id"], *selected).stdout)
        assert run["job"]["state"] == "done"
        assert run["evaluation_summaries"][0]["score"] == 80
        evidence = tmp_path / "retrieved.pdf"
        detail = json.loads(_invoke("score", "show", run["id"], "--evidence-out", str(evidence), *selected).stdout)
        assert detail == run
        assert evidence.read_bytes() == pdf.read_bytes()
        from fastapi.testclient import TestClient

        from personascore.general.backend.api.app import create_app

        with TestClient(create_app()) as client:
            root = f"/api/projects/{project['id']}"
            assert client.get(f"{root}/score-runs/{run['id']}").json() == detail
            assert client.get(f"{root}/scoring-evidence/{detail['evidence']['id']}/pdf").content == evidence.read_bytes()
    finally:
        get_settings.cache_clear()
        get_files.cache_clear()
        set_queue(None)


def test_installed_persona_suggestions_are_saved_for_the_web(tmp_path, monkeypatch):
    """The installation CLI obeys the web brief requirement and leaves the proposal in the project."""
    import asyncio

    from personascore.general.backend import terminal_cli
    from personascore.general.backend.config import get_settings
    from personascore.general.backend.store import Store
    from personascore.general.backend.store.suggestions import PersonaSuggestion
    from personascore.general.backend.work import LocalQueue
    from personascore.general.backend.work.queue import set_queue
    from personascore.ontology.backend.enums import BuyingRole
    from personascore.ontology.backend.scope import ProjectScope
    from personascore.personas.backend import suggestions

    monkeypatch.setenv("RECORD_STORE_BACKEND", "filesystem")
    monkeypatch.setenv("RECORD_STORE_ROOT", str(tmp_path / "data"))
    monkeypatch.setenv("AUTH_DEV_USER", "operator@example.org")
    get_settings.cache_clear()
    set_queue(LocalQueue())

    async def suggest(*_args):
        return [
            PersonaSuggestion(id="suggestion_1", name="Buyer", buying_role=BuyingRole.user, weight=2, reason="Chooses it.")
        ]

    monkeypatch.setattr(terminal_cli, "suggest_personas", suggest)
    monkeypatch.setattr(suggestions, "suggest_personas", suggest)
    try:
        project = json.loads(_invoke("project", "create", "Project", "--output", "json").stdout)
        args = ["persona", "suggest", "--project", project["id"], "--output", "json"]
        assert runner.invoke(app, args).exit_code == 1
        brief = tmp_path / "brief.json"
        brief.write_text('{"description":"For busy buyers"}')
        _invoke("project", "set-product", str(brief), "--project", project["id"])
        assert json.loads(_invoke(*args).stdout)[0]["name"] == "Buyer"

        async def saved():
            return await Store().persona_suggestion_sets.latest(ProjectScope(project["workspace_id"], project["id"]))

        proposal = asyncio.run(saved())
        assert proposal is not None and proposal.suggestions[0].name == "Buyer"
    finally:
        set_queue(None)
        get_settings.cache_clear()


@pytest.fixture
def installation_project(tmp_path, monkeypatch):
    """A fresh installation with a shared project and a worker running on the CLI's event loop."""
    from personascore.general.backend.config import get_settings
    from personascore.general.backend.store import get_files
    from personascore.general.backend.work import LocalQueue
    from personascore.general.backend.work.queue import set_queue

    monkeypatch.setenv("RECORD_STORE_BACKEND", "filesystem")
    monkeypatch.setenv("RECORD_STORE_ROOT", str(tmp_path / "records"))
    monkeypatch.setenv("AUTH_DEV_USER", "buyer@example.org")
    monkeypatch.setenv("ARTIFACT_STORE_ROOT", str(tmp_path / "files"))
    get_files.cache_clear()
    set_queue(LocalQueue())
    get_settings.cache_clear()
    try:
        yield json.loads(_invoke("project", "create", "Shared", "--output", "json").stdout)
    finally:
        get_files.cache_clear()
        get_settings.cache_clear()
        set_queue(None)


def test_installed_research_informs_a_committee_draft(installation_project, tmp_path, monkeypatch):
    """Research, rubric drafting and publication bind to the same project records and worker jobs."""
    from personascore.general.backend.store.research import PersonaResearchReport
    from personascore.ontology.backend.enums import CardTemplate
    from personascore.personas.backend import research
    from personascore.scorecards.backend import drafts
    from personascore.scorecards.backend.templates import template_calibration, template_criteria

    options = ["--project", installation_project["id"], "--output", "json"]
    seed = tmp_path / "role.yaml"
    seed.write_text("name: Buyer")
    role = json.loads(_invoke("persona", "add", str(seed), *options).stdout)

    async def research_answer(_llm, settings, persona, project, *, job, **_kwargs):
        return PersonaResearchReport(
            id="res_answer",
            workspace_id=project.workspace_id,
            project_id=project.id,
            persona_id=persona.id,
            job_id=job.id,
            model=settings.model_analysis,
            claims=[],
            created_by=job.created_by,
            role_summary="Checks evidence before buying.",
        )

    monkeypatch.setattr(research, "research_persona", research_answer)
    report = json.loads(_invoke("persona", "research", "--persona-id", role["id"], *options).stdout)
    assert report["created_by"] == installation_project["created_by"] and report["job_id"]
    assert json.loads(_invoke("persona", "research-show", report["id"], *options).stdout) == report

    team_file = tmp_path / "team.json"
    team_file.write_text(json.dumps({"name": "Buyers", "members": [{"persona_id": role["id"], "authoring_weight": 2}]}))
    team = json.loads(_invoke("committee", "add", str(team_file), *options).stdout)

    async def draft_answer(*_args, inputs, **_kwargs):
        ((persona, saved_research, weight),) = inputs.sources
        assert (persona.id, saved_research.id, weight) == (role["id"], report["id"], 2)
        return template_criteria(CardTemplate.first_impression), template_calibration()

    monkeypatch.setattr(drafts, "draft_rubric", draft_answer)
    rubric = tmp_path / "rubric.json"
    _invoke("scorecard", "draft", "Evidence", "Assess evidence", "--committee", team["id"], "--out", str(rubric), *options)
    assert json.loads(rubric.read_text())["authoring_source"]["committee_id"] == team["id"]
    original = json.loads(_invoke("scorecard", "add", str(rubric), *options).stdout)
    updated = json.loads(
        _invoke(
            "scorecard",
            "publish-revision",
            original["scorecard_id"],
            "--base-scorecard-revision-id",
            original["id"],
            "--scorecard-file",
            str(rubric),
            *options,
        ).stdout
    )
    assert updated["revision_number"] == 2 and updated["scorecard_id"] == original["scorecard_id"]
    _invoke("scorecard", "archive", updated["scorecard_id"], *options)
    assert json.loads(_invoke("scorecard", "list", *options).stdout) == []
    assert json.loads(_invoke("scorecard", "show", original["id"], *options).stdout) == original


def test_installed_ai_writes_prices_then_persists_imported_rubric_and_ranking(installation_project, tmp_path, monkeypatch):
    """A funded AI writes improvement pins the supplied rubric and exposes the same result on later reads."""
    import asyncio

    from personascore.general.backend import terminal_cli
    from personascore.general.backend.store import Store
    from personascore.improvements.backend import writing
    from personascore.improvements.backend.improvements_testing import hero, scripted
    from personascore.ontology.backend.scope import WorkspaceScope
    from personascore.scorecards.backend import runs as scoring

    options = ["--project", installation_project["id"], "--output", "json"]
    card, fmt = tmp_path / "card.json", tmp_path / "format.json"
    _invoke("scorecard", "template", "--out", str(card))
    _invoke("content-format", "template", "hero", "--out", str(fmt))
    scorecard_revision_id = json.loads(_invoke("scorecard", "add", str(card), *options).stdout)["id"]
    format_id = json.loads(_invoke("content-format", "save", str(fmt), *options).stdout)["id"]
    common = ["improve", "write", "Pricing", "--format-id", format_id, "--size", "quick", *options]
    for _ in range(2):
        refused = runner.invoke(app, [*common, "--scorecard-file", str(card)])
        assert refused.exit_code == 1 and "more credits" in refused.stderr
    # The retry uses one stable, reusable revision in addition to the explicitly added scorecard.
    stored = json.loads(_invoke("scorecard", "list", *options).stdout)
    assert len(stored) == 2
    (imported_id,) = [row["id"] for row in stored if row["id"] != scorecard_revision_id]

    async def fund():
        store = Store()
        await store.wallet.post(
            WorkspaceScope(installation_project["workspace_id"]), "fund", "grant", 100, grant_reason="test"
        )

    asyncio.run(fund())

    def candidate(headline):
        item = hero(headline)
        item["content"]["button_label"] = "Try it"
        return item

    script = scripted(
        [[candidate("Better result")], [candidate("Runner up")]],
        {"Better result": 80, "Runner up": 55},
        criteria=[criterion["id"] for criterion in json.loads(card.read_text())["criteria"]],
    )
    monkeypatch.setattr(writing, "LlmRun", lambda *_args, **_kwargs: script.llm)
    detail = json.loads(_invoke(*common, "--scorecard-file", str(card)).stdout)
    assert detail["ai"]["final_check_completed"] and detail["best_score"] == 80 and detail["ai"]["job"]["state"] == "done"
    assert json.loads(_invoke("improve", "show", detail["id"], *options).stdout) == detail
    assert detail["scorecards"][0]["scorecard_revision_id"] == imported_id
    pinned = json.loads(_invoke("scorecard", "show", imported_id, *options).stdout)
    assert pinned["criteria"] == json.loads(card.read_text())["criteria"]

    # A different serialization and command must still pin exactly the same project revision.
    item = json.loads(card.read_text())
    card.write_text(json.dumps(dict(reversed(list(item.items())))))
    pdf = _fake_grader(tmp_path, monkeypatch)
    monkeypatch.setattr(scoring, "LlmRun", terminal_cli.LlmRun)
    scored = json.loads(_invoke("score", "run", "--scorecard-file", str(card), "--pdf", str(pdf), *options).stdout)
    assert scored["scorecard_revision_ids"] == [imported_id]


def test_native_image_keeps_original_and_cover(tmp_path: Path, saved_project: list[str], monkeypatch: pytest.MonkeyPatch):
    from PIL import Image

    _fake_grader(tmp_path, monkeypatch)
    document = tmp_path / "Cover draft.png"
    Image.new("RGB", (800, 400), "green").save(document)
    card = tmp_path / "card.yaml"
    _invoke("scorecard", "template", "--out", str(card))
    saved = json.loads(
        _invoke(
            "score", "run", "--file", str(document), "--scorecard-file", str(card), *saved_project, "--output", "json"
        ).stdout
    )
    root = tmp_path / ".personascore"
    assert (root / saved["original"]).read_bytes() == document.read_bytes()
    with Image.open(root / saved["cover"]) as cover:
        assert cover.format == "WEBP" and cover.size == (320, 160)
    assert saved["report"]["pages"] == 1


def test_installed_native_cli_records_scanned_original_and_cover(installation_project, tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from personascore.general.backend import terminal_cli
    from personascore.general.backend.api.app import create_app
    from personascore.scorecards.backend import runs
    from personascore.sites.backend import document_intake

    pdf = _fake_grader(tmp_path, monkeypatch)
    monkeypatch.setattr(runs, "LlmRun", terminal_cli.LlmRun)

    async def scanner(data, suffix):
        assert data == b"Private draft" and suffix == ".txt"
        return document_intake.Rendered(pdf=pdf.read_bytes(), cover=b"cover", pages=1)

    monkeypatch.setattr(document_intake, "render", scanner)
    draft = tmp_path / "Pricing.txt"
    draft.write_bytes(b"Private draft")
    card = tmp_path / "card.yaml"
    _invoke("scorecard", "template", "--out", str(card))
    project = installation_project["id"]
    run = json.loads(
        _invoke(
            "score", "run", "--file", str(draft), "--scorecard-file", str(card), "--project", project, "--output", "json"
        ).stdout
    )
    assert run["scoring_input"]["filename"] == "Pricing.txt" and run["has_cover"] and run["job"]["state"] == "done"
    with TestClient(create_app()) as client:
        root = f"/api/projects/{project}"
        assert client.get(f"{root}/score-runs/{run['id']}/cover").content == b"cover"
        assert client.get(f"{root}/documents/{run['scoring_input']['document_id']}/original").content == draft.read_bytes()


def test_doctor_describes_missing_operator_credentials_without_loading_a_model(monkeypatch):
    monkeypatch.setenv("DEPLOYMENT_PRESET", "local")
    from personascore.general.backend.config import get_settings

    get_settings.cache_clear()
    try:
        result = runner.invoke(app, ["doctor"])
        assert result.exit_code == 0
        assert "OPENAI_API_KEY" in result.output
        assert "unmetered" in result.output
    finally:
        get_settings.cache_clear()


def test_doctor_checks_the_gcp_worker_configuration_without_calling_it(monkeypatch):
    from personascore.general.backend.config import get_settings

    monkeypatch.setenv("DEPLOYMENT_PRESET", "gcp")
    monkeypatch.setenv("GCP_PROJECT", "")
    monkeypatch.setenv("OPENAI_API_KEY", "")
    get_settings.cache_clear()
    try:
        result = runner.invoke(app, ["doctor"])
        assert result.exit_code == 0, result.output
        assert "scoring: configure OPENAI_API_KEY" in result.output
        assert "research: configure GCP_PROJECT" in result.output
    finally:
        get_settings.cache_clear()
