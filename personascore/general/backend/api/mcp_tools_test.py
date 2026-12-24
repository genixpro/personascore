"""The agent discovers a typed workflow without needing the REST reference."""

import pytest

from personascore.general.backend.api.app import create_app
from personascore.general.backend.api.mcp_tools import operations

pytestmark = [pytest.mark.unit]


def test_every_app_api_action_has_a_tool_or_documented_handoff():
    """A new product route must make an explicit decision about its agent path."""
    tools = operations()
    by_route = {(operation.method.lower(), operation.path.replace("/api/v1/", "/api/")) for operation in tools.values()}
    by_route.update(
        {
            ("get", "/api/me"),  # get_connection is the corresponding discovery tool.
            ("post", "/api/workspaces/{workspace_id}/projects"),  # Public create_project handles the same action.
            ("get", "/api/workspaces/{workspace_id}/projects"),  # list_projects applies the connection's project reach.
            (
                "post",
                "/api/workspaces/{workspace_id}/api-keys",
            ),  # Prepared and redeemed through private credential delivery.
            (
                "post",
                "/api/workspaces/{workspace_id}/api-keys/{key_id}/rotate",
            ),  # Uses the same delivery boundary as issuance.
        }
    )
    handoffs = {
        # These first-party routes exchange or revoke a personal terminal session. Agent grants stay workspace-scoped.
        ("post", "/api/cli/approve"),
        ("post", "/api/cli/exchange"),
        ("post", "/api/cli/refresh"),
        ("post", "/api/cli/disconnect"),
        ("get", "/api/cli/sessions"),
        ("delete", "/api/cli/sessions/{session}"),
        # Portable terminal authoring uses the account session. Agents use their typed project tools.
        ("post", "/api/projects/{project_id}/cli/personas"),
        ("get", "/api/projects/{project_id}/cli/research"),
        ("get", "/api/projects/{project_id}/cli/research/{research_id}"),
        ("post", "/api/projects/{project_id}/cli/scorecards"),
        ("put", "/api/projects/{project_id}/cli/scorecards/{scorecard_id}/revisions/{scorecard_revision_id}"),
        ("get", "/api/projects/{project_id}/cli/jobs/{job_id}"),
        ("put", "/api/projects/{project_id}/documents/{document_id}/content"),  # Host or browser transfers binary bytes.
        ("post", "/api/projects/{project_id}/documents/{document_id}/transfer"),  # Authenticated transfer handoff.
        ("get", "/api/projects/{project_id}/documents/{document_id}/original"),  # Private download.
        ("get", "/api/projects/{project_id}/documents/{document_id}/cover"),  # Picker preview.
        ("get", "/api/projects/{project_id}/score-runs/{run_id}/cover"),  # History preview.
        # Workspace Judge management opens in the owner's Judges screen. Agents read the project library.
        ("get", "/api/workspaces/{workspace_id}/judges"),
        ("post", "/api/workspaces/{workspace_id}/judges/preview"),
        ("post", "/api/workspaces/{workspace_id}/judges/estimate"),
        ("post", "/api/workspaces/{workspace_id}/judges"),
        ("put", "/api/workspaces/{workspace_id}/judges/{judge_id}"),
        ("post", "/api/auth/login"),  # Human login and logout always belong to the browser.
        ("post", "/api/auth/logout"),
        ("get", "/api/auth/oidc/start"),
        ("get", "/api/auth/oidc/callback"),
        ("get", "/api/config"),  # Browser bootstrap.
        ("get", "/api/workspaces/{workspace_id}/address"),  # Browser address normalization.
        ("get", "/api/projects/{project_id}/address"),
        ("patch", "/api/projects/{project_id}/personas/{persona_id}/favorite"),  # Browser roster action.
        ("get", "/api/invitations/{token}"),  # Requires the invitee's verified identity.
        ("post", "/api/invitations/{token}"),
        ("get", "/api/agent-consent/{ticket}"),  # OAuth consent is an interactive browser handoff.
        ("post", "/api/workspaces/{workspace_id}/agent-connections"),
        ("post", "/api/billing/stripe/webhook"),  # Stripe callback, never a user action.
    }
    actual = {(method, path) for path, actions in create_app().openapi()["paths"].items() for method in actions}
    assert actual <= by_route | handoffs, sorted(actual - by_route - handoffs)


def test_catalog_covers_workspace_administration_and_improvements():
    """Project and workspace operations are discoverable as separate, typed tasks."""
    tools = {name: operation.tool for name, operation in operations().items()}
    assert {
        "list_committees",
        "create_scorecard",
        "list_content_formats",
        "get_workspace_team",
        "start_checkout",
        "list_improvements",
        "start_improvement",
        "decide_improvement",
    } <= tools.keys()
    assert not [name for name in tools if "optimi" in name or "loop" in name]
    for name in ("start_ai_improvement", "create_researched_persona"):
        assert "quote_id" in tools[name].input_schema["properties"]
        assert "quote_id" not in tools[name].input_schema["required"]
    assert tools["quote_ai_improvement"].output_schema is not None


def test_paid_tools_allow_a_direct_start_or_an_optional_estimate():
    """Pricing is an independent tool and a start can still accept a quote to honor."""
    tools = {name: operation.tool for name, operation in operations().items()}
    assert "create_quote" not in tools
    assert "post_run" not in tools
    for task, field in [("website_score", "scorecard_revision_ids"), ("persona_research", "persona_id")]:
        quote = tools[f"quote_{task}"]
        start = tools[f"start_{task}"]
        assert field in quote.input_schema["required"]
        assert "quote_id" in start.input_schema["properties"]
        assert "quote_id" not in start.input_schema["required"]
        assert "body" not in start.input_schema["properties"]
        assert quote.input_schema["examples"]
        assert start.input_schema["examples"]
        assert quote.output_schema is not None
        assert "maximum_credits" in quote.output_schema["properties"]
        assert start.output_schema
        assert start.annotations is not None
        assert start.annotations.destructive_hint
