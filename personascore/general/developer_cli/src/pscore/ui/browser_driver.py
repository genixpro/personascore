"""Exercise the built application in offline Chromium against deterministic workspace and directory fixtures."""

import argparse
import base64
import json
import runpy
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from playwright.sync_api import Browser, BrowserContext, Locator, Page, Route, sync_playwright
from playwright.sync_api import Error as PlaywrightError

# This file runs as a script in the app's environment (browser.py), where the CLI package is not installed. Its own
# source tree goes on the path so it shares the visual system's rules with the CLI and their unit tests.
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from pscore.ui.design_rules import (
    ALLOWANCES,
    COUNT_SCRIPT,
    HeaderControl,
    ScreenCounts,
    broken_rules,
    design_findings,
    stale_allowances,
)
from pscore.ui.landmarks import LANDMARK_SCRIPT, Landmark, landmark_changes, read_marks, write_marks
from pscore.ui.scenes import Scene, load_scenes, parse_scenes

ROOT = Path(__file__).resolve().parents[6]
# How long the last version gets to show a scene before the scene counts as new: a screen it did not have, or one
# whose readiness text or steps have since changed.
BASE_TIMEOUT_MS = 10_000
# Each readiness marker belongs to the loaded screen rather than its navigation or loading skeleton.
SCENES = load_scenes()
JUDGE_MODELS = ("gpt-6-luna", "claude-haiku-5-5", "gemini-3.1-flash-lite")
JUDGE_LIBRARY = {
    "owner": True,
    "version": "2026-12-07",
    # In the order the price book holds them, which is not least to most.
    "models": {model: ["medium", "low", "high"] for model in JUDGE_MODELS},
    "judges": [
        {
            "id": "standard",
            "name": "Standard",
            "credits_per_scorecard": "1",
            "config": {
                "criteria_per_call": 1,
                "models": [{"model": model, "effort": "medium", "repeats": 3} for model in JUDGE_MODELS],
            },
        },
        {
            "id": "judge_quick",
            "name": "Quick",
            "revision": 1,
            "credits_per_scorecard": "0.5",
            "config": {
                "criteria_per_call": 1,
                # Different levels and counts, so a card shows how the meters and blocks compare.
                "models": [
                    {"model": JUDGE_MODELS[0], "effort": "high", "repeats": 4},
                    {"model": JUDGE_MODELS[1], "effort": "medium", "repeats": 2},
                    {"model": JUDGE_MODELS[2], "effort": "low", "repeats": 1},
                ],
            },
        },
    ],
}
PROJECT = {
    "id": "proj_demo",
    "workspace_id": "workspace_demo",
    "name": "Acme Analytics",
    "product": {"url": "https://acme.example", "description": "Dashboards for shops.", "category": "", "alternatives": []},
    "created_by": "review",
    "created_at": "2026-03-05T10:00:00Z",
}
# Freeze one runtime portrait for reproducible browser checks. The app always requests its own artwork.
CHARACTER = {
    "first_name": "Tariq",
    "portrait": "data:image/webp;base64,"
    + base64.b64encode((Path(__file__).parent / "fixtures/portrait.webp").read_bytes()).decode("ascii"),
}
# One frozen scorecard avatar, a door for the First impression card, drawn by the live pilot (docs/design/v1.md).
AVATAR = "data:image/webp;base64," + base64.b64encode(
    (Path(__file__).parent / "fixtures/scorecard-avatar.webp").read_bytes()
).decode("ascii")
PERSONA = {
    "character": CHARACTER,
    "character_job": None,
    "id": "per_demo",
    "project_id": "proj_demo",
    "name": "Head of product",
    "persona_color": "coral",
    "favorited": True,
    "segment": "B2B software teams",
    "description": "Owns the roadmap.",
    "buying_role": "evaluator",
    "default_committee_weight": 2,
    "research_modules": ["role", "pains", "triggers", "objections"],
    "created_at": "2026-03-06T10:00:00Z",
    "researched_at": None,
    "research_job": None,
    "research": None,
}
# A separate persona keeps the unresearched scenes intact and exercises chart semantics in both themes.
DEMOGRAPHIC_PERSONA = PERSONA | {
    "id": "per_demographics",
    "research_modules": ["role", "demographics"],
    "researched_at": "2026-03-06T10:00:00Z",
    "research": {
        "id": "res_demographics",
        "created_at": "2026-03-06T10:00:00Z",
        "model": "fixture",
        "role_summary": "Owns the roadmap.",
        "role_source_ids": [],
        "researched_modules": ["role", "demographics"],
        "claims": [],
        "demographics": [
            {
                "source_ids": ["src_1"],
                "data": {
                    "metric": "age",
                    "kind": "bands",
                    "population": "Product leads",
                    "geography": "United States",
                    "start_year": 2025,
                    "denominator": 800,
                    "coverage": "target",
                    "complete": True,
                    "groups": [
                        {
                            "label": "18\N{EN DASH}29",
                            "value": 20,
                            "lower_age_or_size": 18,
                            "upper_age_or_size": 29,
                            "interval": {"kind": "confidence", "lower": 17, "upper": 23, "level": 95},
                        },
                        {"label": "30\N{EN DASH}49", "value": 58, "lower_age_or_size": 30, "upper_age_or_size": 49},
                        {"label": "50+", "value": 22, "lower_age_or_size": 50},
                    ],
                },
            },
            {
                "source_ids": ["src_1"],
                "data": {
                    "metric": "sex",
                    "kind": "categories",
                    "population": "Product managers",
                    "geography": "United States",
                    "start_year": 2025,
                    "coverage": "broader",
                    "complete": True,
                    "groups": [{"label": "Female", "value": 46}, {"label": "Male", "value": 54}],
                },
            },
        ],
        "sources": [
            {
                "id": "src_1",
                "url": "https://statistics.example/survey",
                "domain": "statistics.example",
                "title": "Occupational survey",
                "kind": "other",
            }
        ],
        "searches": [],
    },
}
# Psychographic findings beside published ratings and survey shares, with a guess kept apart.
PSYCHOGRAPHIC_PERSONA = PERSONA | {
    "id": "per_psychographics",
    "research_modules": ["role", "psychographics"],
    "researched_at": "2026-03-06T10:00:00Z",
    "research": {
        "id": "res_psychographics",
        "created_at": "2026-03-06T10:00:00Z",
        "model": "fixture",
        "role_summary": "Owns the roadmap.",
        "role_source_ids": [],
        "researched_modules": ["role", "psychographics"],
        "claims": [
            {
                "id": "claim_1",
                "kind": "psychographic",
                "statement": "They trust a peer's recommendation over any vendor's claim.",
                "source_ids": ["src_2"],
                "backing": "first_hand",
            },
            {
                "id": "claim_2",
                "kind": "psychographic",
                "statement": "They are wary of tools that could make a missed number their fault.",
                "source_ids": [],
                "backing": "none",
            },
        ],
        "demographics": None,
        "psychographics": [
            {
                "source_ids": ["src_1"],
                "data": {
                    "dimension": "work_style",
                    "trait": "Analytical Thinking",
                    "kind": "rating",
                    "value": 88,
                    "scale": {"low": 0, "high": 100},
                    "population": "Product managers",
                    "geography": "United States",
                    "year": 2025,
                    "coverage": "target",
                },
            },
            {
                "source_ids": ["src_1"],
                "data": {
                    "dimension": "work_value",
                    "trait": "Independence",
                    "kind": "rating",
                    "value": 5.2,
                    "scale": {"low": 1, "high": 7},
                    "population": "Product managers",
                    "geography": "United States",
                    "year": 2025,
                    "coverage": "target",
                },
            },
            {
                "source_ids": ["src_1"],
                "data": {
                    "dimension": "attitude",
                    "trait": "trust the accuracy of AI tools",
                    "kind": "share",
                    "value": 41,
                    "population": "Software professionals",
                    "geography": "Worldwide",
                    "year": 2025,
                    "denominator": 49000,
                    "coverage": "broader",
                },
            },
        ],
        "sources": [
            {
                "id": "src_1",
                "url": "https://statistics.example/work-styles",
                "domain": "statistics.example",
                "title": "Occupational profile",
                "kind": "other",
            },
            {
                "id": "src_2",
                "url": "https://forum.example/thread",
                "domain": "forum.example",
                "title": "How do you pick tools?",
                "kind": "practitioner_account",
            },
        ],
        "searches": [],
    },
}
LISTING = {
    "character": CHARACTER,
    "id": "listing_demo",
    "name": "Procurement manager",
    "publisher": "Persona Score",
    "origin": "editorial",
    "buying_role": "evaluator",
    "description": "Evaluates vendor contracts.",
    "segment": "Procurement",
    "researched_at": None,
    "snapshot_version": "one",
    "research": None,
}
# Published evidence is frozen, including its module selection, even when there were no findings for a section.
RESEARCHED_LISTING = LISTING | {
    "id": "listing_researched",
    "researched_at": "2026-03-06T10:00:00Z",
    "research": {
        "id": "res_demo",
        "created_at": "2026-03-06T10:00:00Z",
        "model": "fixture",
        "role_summary": "Evaluates vendor contracts.",
        "role_confidence": {"level": 4, "reason": "The role description includes contract review."},
        "role_source_ids": ["src_demo"],
        "researched_modules": ["role", "pains", "triggers", "objections"],
        "claims": [],
        "sources": [
            {
                "id": "src_demo",
                "url": "https://example.org/role",
                "domain": "example.org",
                "title": "Role description",
                "kind": "other",
            }
        ],
        "searches": [],
    },
}
# One saved committee of the fixture persona, weighted above its own weight, for the Personas list and its editor.
COMMITTEE = {
    "id": "com_demo",
    "project_id": "proj_demo",
    "name": "Product buying committee",
    "description": "Who signs off a new analytics tool.",
    "members": [
        {
            "persona_id": "per_demo",
            "name": PERSONA["name"],
            "persona_color": "coral",
            "character": CHARACTER,
            "authoring_weight": 3,
        }
    ],
    "created_at": "2026-03-06T11:00:00Z",
}
API = {
    "/api/config": {
        "auth_dev_user": "review@example.test",
        "events_origin": None,
        "document_scoring": True,
    },
    "/api/me": {"workspaces": [{"id": "workspace_demo", "name": "Demo", "personal": True, "role": "owner"}]},
    "/api/workspaces/workspace_demo/projects": [],
    "/api/workspaces/workspace_demo/team": {
        "name": "Demo",
        "user_id": "demo",
        "owner": True,
        "members": [
            {"label": "Ada", "email": "ada@example.com", "user_id": "demo", "role": "owner"},
            {"label": "Sam Okafor", "email": "sam@example.com", "user_id": "sam", "role": "member"},
        ],
        "invitations": [
            {"email": "priya@example.com", "delivery": "sent", "token": "demo"},
            {"email": "leo@example.com", "delivery": "failed", "token": "demo_failed"},
        ],
    },
    "/api/invitations/demo": {"name": "Demo", "workspace_id": "workspace_demo"},
    "/api/workspaces/workspace_demo/judges": JUDGE_LIBRARY,
    "/api/projects/proj_demo/judges": JUDGE_LIBRARY,
    "/api/workspaces/workspace_demo/api-keys": [
        {
            "id": "key_ci",
            "workspace_id": "workspace_demo",
            "project_id": "proj_demo",
            "name": "CI pipeline",
            "grants": ["read", "write"],
            "created_by": "Ada",
            "created_at": "2026-03-01T10:00:00Z",
            "expires_at": "2099-01-01T00:00:00Z",
            "last_used_at": "2026-03-08T09:00:00Z",
        }
    ],
    "/api/workspaces/workspace_demo/agent-connections": {
        "endpoint": "https://pscore.test/api/mcp",
        "connections": [
            {
                "id": "key_agent",
                "workspace_id": "workspace_demo",
                "project_id": None,
                "name": "Example agent",
                "grants": ["read", "run"],
                "created_by": "Ada",
                "created_at": "2026-03-02T10:00:00Z",
                "expires_at": "2099-01-01T00:00:00Z",
                "last_used_at": None,
            }
        ],
    },
    "/api/cli/sessions": [],
    "/api/agent-consent/demo": {"name": "Example agent", "callback": "https://example.com/callback"},
    "/api/workspaces/workspace_demo/billing": {
        "balance_credits": "41",
        "free_research": True,
        "owner": True,
        "confirmed": False,
        "checkout_mode": "live",
        # One of each kind of row, so the audit and screenshots see the history, not only its empty state.
        "history": [
            {
                "sequence": 5,
                "kind": "grant",
                "created_at": "2026-03-08T09:00:00Z",
                "credit_change": "40",
                "settled": True,
                "starter": False,
            },
            {
                "sequence": 4,
                "kind": "job",
                "created_at": "2026-03-07T09:00:00Z",
                "credit_change": "-4",
                "settled": False,
                "returned_credits": "0",
                "free": False,
                "job_id": "job_running",
                "action": "score",
                "subject": "https://acme.example/pricing",
                "project_id": "proj_demo",
                "project_name": "Acme Analytics",
            },
            {
                "sequence": 3,
                "kind": "job",
                "created_at": "2026-03-06T09:00:00Z",
                "credit_change": "-3",
                "settled": True,
                "returned_credits": "1",
                "free": False,
                "job_id": "job_done",
                "action": "score",
                "subject": "https://acme.example",
                "project_id": "proj_demo",
                "project_name": "Acme Analytics",
            },
            {
                "sequence": 2,
                "kind": "job",
                "created_at": "2026-03-05T09:00:00Z",
                "credit_change": "0",
                "settled": True,
                "returned_credits": "0",
                "free": True,
                "job_id": "job_research",
                "action": "research",
                "subject": "Procurement manager",
                "project_id": "proj_demo",
                "project_name": "Acme Analytics",
            },
            {
                "sequence": 1,
                "kind": "grant",
                "created_at": "2026-03-01T09:00:00Z",
                "credit_change": "8",
                "settled": True,
                "starter": True,
            },
        ],
        "packs": [
            {"id": "small", "credits": "100", "cents": 500},
            {"id": "medium", "credits": "500", "cents": 2500},
            {"id": "bulk", "credits": "2000", "cents": 10000},
        ],
    },
    "/api/persona-directory": {"reviewer": True, "entries": [LISTING]},
    "/api/persona-directory/listing_demo": LISTING,
    "/api/persona-directory/listing_researched": RESEARCHED_LISTING,
    "/api/persona-directory/review": [],
    "/api/projects/proj_demo": PROJECT,
    "/api/projects/proj_demo/personas": [PERSONA],
    "/api/projects/proj_demo/personas/per_demo": PERSONA,
    "/api/projects/proj_demo/personas/per_demographics": DEMOGRAPHIC_PERSONA,
    "/api/projects/proj_demo/personas/per_psychographics": PSYCHOGRAPHIC_PERSONA,
    "/api/projects/proj_demo/committees": [COMMITTEE],
    "/api/projects/proj_demo/committees/com_demo": COMMITTEE,
    "/api/projects/proj_demo/personas/per_demo/sharing": {
        "preview": LISTING,
        "pending": None,
        "listing_id": None,
        "share_token": None,
        "reason": "",
    },
    "/api/projects/proj_demo/scorecards": [
        {
            "scorecard_revision_id": "card_demo",
            "scorecard_id": "scl_demo",
            "current_revision_id": "card_demo",
            "url_segment": "card_demo",
            "name": "First impression",
            "description": None,
            "authoring_source": {"kind": "personas", "persona_ids": ["per_demo"]},
            "source_personas": [
                {"persona_id": "per_demo", "name": PERSONA["name"], "color": "coral", "character": CHARACTER}
            ],
            "committee_name": None,
            "origin": "migrated",
            "template": "first_impression",
            "revision_number": 1,
            "criteria_count": 2,
            "archived": False,
            "created_at": "2026-03-07T09:00:00Z",
            "avatar": AVATAR,
            "avatar_job": None,
            # The finished run below (run_done), as the library reports a card's latest score.
            "last_score": {
                "agreement": {"samples": 3, "sd": 4.6, "level": 1},
                "source_label": "https://acme.example",
                "revision_number": 1,
                "run_id": "run_done",
                "score": 71,
                "low": 66,
                "high": 75,
                "scored_at": "2026-03-07T09:00:00Z",
            },
        }
    ],
    "/api/projects/proj_demo/scorecards/card_demo": {
        "scorecard_revision_id": "card_demo",
        "scorecard_id": "scl_demo",
        "current_revision_id": "card_demo",
        "url_segment": "card_demo",
        "name": "First impression",
        "description": None,
        "authoring_source": {"kind": "personas", "persona_ids": ["per_demo"]},
        "source_personas": [
            {"persona_id": "per_demo", "name": PERSONA["name"], "color": "coral", "character": CHARACTER},
        ],
        "committee_name": None,
        "origin": "migrated",
        "archived": False,
        "criteria_count": 2,
        "created_at": "2026-03-07T09:00:00Z",
        "avatar": AVATAR,
        "avatar_job": None,
        "character": CHARACTER,
        "revision_number": 1,
        "persona_name": PERSONA["name"],
        "template": "first_impression",
        "criteria": [
            {
                "id": "proof",
                "title": "Evidence for claims",
                "weight": 2,
                "anchors": [{"score": 0, "text": "No evidence."}, {"score": 100, "text": "Specific, checkable proof."}],
            },
            {
                "id": "next_step",
                "title": "Next step commitment",
                "weight": 1,
                "anchors": [{"score": 0, "text": "No next step."}, {"score": 100, "text": "A clear, low-commitment trial."}],
            },
        ],
    },
    "/api/projects/proj_demo/improvements": [],
    "/api/projects/proj_demo/score-runs": [],
    "/api/projects/proj_demo/score-runs/run_demo": {
        "id": "run_demo",
        "project_id": "proj_demo",
        "scoring_input": {"kind": "web", "url": "https://acme.example", "viewport": "desktop"},
        "judge_id": "standard",
        "scorecard_revision_ids": ["card_demo"],
        "created_at": "2026-03-07T09:00:00Z",
        "evaluation_summaries": [
            {
                "scorecard_revision_id": "card_demo",
                "scorecard_id": "scl_demo",
                "name": "First impression",
                "revision_number": 1,
                "evaluation_id": None,
                "score": None,
                "low": None,
                "high": None,
                "error": None,
            }
        ],
        "evaluations": [],
        "evidence": None,
        "job": {
            "id": "job_demo",
            "state": "failed",
            "error": "The page refused capture.",
            "stage": "",
            "done": 0,
            "total": 2,
            "cost_usd": 0,
            "started_at": "2026-03-07T09:00:00Z",
            "finished_at": "2026-03-07T09:00:10Z",
        },
    },
}


# Finished cards all cite frames of the same capture.
def _criterion(cid: str, score: int, page: int, evidence: str, improvement: str) -> dict:
    question = {c["id"]: c["title"] for c in API["/api/projects/proj_demo/scorecards/card_demo"]["criteria"]}[cid]
    weight = 2 if cid == "proof" else 1
    return {
        "criterion_id": cid,
        "criterion_title": question,
        "weight": weight,
        "score": score,
        "agreement": {"samples": 3, "sd": 5.6, "level": 1},
        "low": score - 6,
        "high": score + 5,
        "page": page,
        "evidence": evidence,
        "improvement": improvement,
    }


def _evaluation(n: int, card_id: str, *, total: int, criteria: list[dict]) -> dict:
    """One scorecard's independent result."""
    return {
        "id": f"eval_{n}",
        "scorecard_revision_id": card_id,
        "model": "fixture-grader",
        "score": total,
        "sample_scores": [total - 5, total, total + 4],
        "low": total - 5,
        "high": total + 4,
        "repeats": 3,
        "agreement": {"samples": 3, "sd": 4.6, "level": 1},
        "criterion_results": criteria,
        "error": None,
    }


_FAILED = API["/api/projects/proj_demo/score-runs/run_demo"]
_ENTRY = _FAILED["evaluation_summaries"][0]
_FINISHED = _evaluation(
    1,
    "card_demo",
    total=71,
    criteria=[
        _criterion("proof", 71, 3, "Three customer logos and a quote, with no figures.", "Add one measured outcome."),
        _criterion("next_step", 88, 1, "A free trial that needs no card.", "Repeat it after the proof."),
    ],
)
_DONE = {
    **_FAILED,
    "id": "run_done",
    "has_cover": True,
    "evaluation_summaries": [
        {**_ENTRY, "score": 71, "low": 66, "high": 75, "evaluation_id": _FINISHED["id"], "agreement": _FINISHED["agreement"]}
    ],
    "evaluations": [_FINISHED],
    "evidence": {
        "id": "evd_demo",
        "document_id": None,
        "web_capture": {
            "url": _FAILED["scoring_input"]["url"],
            "final_url": _FAILED["scoring_input"]["url"],
            "viewport": "desktop",
            "frames_skipped": 0,
        },
        "outcome": "ok",
        "detail": None,
        "page_count": 3,
        "pdf_sha256": None,
        "created_at": _FAILED["created_at"],
    },
    "job": {
        **_FAILED["job"],
        "state": "done",
        "error": None,
        "done": 2,
        "cost_usd": 0.42,
        "finished_at": "2026-03-07T09:01:40Z",
    },
}
API["/api/projects/proj_demo/documents/doc_aaaaaaaaaaaaaaaa"] = {
    "document_id": "doc_aaaaaaaaaaaaaaaa",
    "filename": "Pricing guide.docx",
    "state": "ready",
    "detail": None,
    "page_count": 3,
    "evidence_id": "evd_demo",
}
API["/api/projects/proj_demo/score-runs/run_done"] = _DONE
API["/api/projects/proj_demo/scorecards"].append(
    {
        **API["/api/projects/proj_demo/scorecards"][0],
        "scorecard_revision_id": "card_readiness",
        "scorecard_id": "scl_readiness",
        "current_revision_id": "card_readiness",
        "url_segment": "card_readiness",
        "name": "Buying readiness",
        "authoring_source": {"kind": "none", "persona_ids": []},
        "source_personas": [],
        "last_score": None,
    }
)
_READY = _evaluation(
    2,
    "card_readiness",
    total=58,
    criteria=[
        _criterion("proof", 58, 3, "The logos are from larger companies.", "Quote a smaller customer."),
    ],
)
API["/api/projects/proj_demo/score-runs/run_panel"] = {
    **_DONE,
    "id": "run_panel",
    "scorecard_revision_ids": ["card_demo", "card_readiness"],
    "evaluation_summaries": [
        *_DONE["evaluation_summaries"],
        {
            **_ENTRY,
            "scorecard_revision_id": "card_readiness",
            "scorecard_id": "scl_readiness",
            "name": "Buying readiness",
            "score": 58,
            "low": 53,
            "high": 62,
            "evaluation_id": _READY["id"],
        },
    ],
    "evaluations": [_FINISHED, _READY],
    "job": {**_DONE["job"], "done": 3, "total": 3},
}


def _as_loop_project(body: object) -> object:
    """A copy of a demo fixture with every proj_demo id rewritten for the loop project."""
    return json.loads(json.dumps(body).replace("proj_demo", "proj_loop"))


def _revised(evaluation: dict, total: int, proof: int, next_step: int) -> dict:
    """A revised card evaluation with changes to its total and questions."""
    moves = {"proof": proof, "next_step": next_step}
    return {
        **evaluation,
        "id": evaluation["id"] + "_rev",
        "score": evaluation["score"] + total,
        "low": evaluation["low"] + total,
        "high": evaluation["high"] + total,
        "criterion_results": [
            {
                **c,
                "score": c["score"] + moves[c["criterion_id"]],
                "low": c["low"] + moves[c["criterion_id"]],
                "high": c["high"] + moves[c["criterion_id"]],
            }
            for c in evaluation["criterion_results"]
        ],
    }


for _path, _body in list(API.items()):
    if _path.startswith("/api/projects/proj_demo"):
        API[_path.replace("proj_demo", "proj_loop", 1)] = _as_loop_project(_body)

# The demo card's history: the finished run above, and an earlier one graded with the card's first wording, so the
# A separate live run keeps the history fixture's failed state intact.
_demo_run = API["/api/projects/proj_demo/score-runs/run_demo"]
API["/api/projects/proj_demo/score-runs/run_active"] = {
    **_demo_run,
    "id": "run_active",
    "job": {**_demo_run["job"], "state": "running", "stage": "Scoring the page", "error": None, "done": 1, "total": 3},
}

# History tab shows a score, a failed run and the mark for an earlier version.
API["/api/projects/proj_demo/score-runs?scorecard_id=scl_demo"] = [
    {k: v for k, v in API["/api/projects/proj_demo/score-runs/run_done"].items() if k not in ("evaluations", "evidence")},
    {
        **{
            k: v
            for k, v in API["/api/projects/proj_demo/score-runs/run_demo"].items()
            if k not in ("evaluations", "evidence")
        },
        "scoring_input": {"kind": "web", "url": "https://acme.example/pricing", "viewport": "desktop"},
        "scorecard_revision_ids": ["card_demo_v0"],
        "evaluation_summaries": [{**_ENTRY, "scorecard_revision_id": "card_demo_v0"}],
        "created_at": "2026-03-05T09:00:00Z",
    },
]

_BASELINE = {**_as_loop_project(API["/api/projects/proj_demo/score-runs/run_done"]), "id": "run_base"}
(_before,) = _BASELINE["evaluations"]
_REVISION = {
    **_BASELINE,
    "id": "run_rev",
    "created_at": "2026-03-10T09:00:00Z",
    "evaluation_summaries": [{**_BASELINE["evaluation_summaries"][0], "score": 84, "low": 79, "high": 88}],
    "evaluations": [_revised(_before, 13, 13, 5)],
}
API["/api/projects/proj_loop/score-runs/run_base"] = _BASELINE
API["/api/projects/proj_loop/score-runs/run_rev"] = _REVISION
API["/api/projects/proj_loop/score-runs"] = [
    {k: v for k, v in run.items() if k not in ("evidence", "evaluations")} for run in (_REVISION, _BASELINE)
]
# You revise: an improvement of the pricing page started from run_base, with run_rev as its one new version.
_REVISE = {
    "id": "imp_loop",
    "project_id": "proj_loop",
    "mode": "human",
    "name": "Make the proof land for store owners",
    "goal": "",
    "scorecards": [
        {
            "scorecard_revision_id": _BASELINE["evaluation_summaries"][0]["scorecard_revision_id"],
            "name": _BASELINE["evaluation_summaries"][0]["name"],
        }
    ],
    "starting_version_id": "run_base",
    "starting_score": _BASELINE["evaluation_summaries"][0]["score"],
    "best_version_id": "run_rev",
    "best_score": 84,
    "version_count": 1,
    "decision": None,
    "created_at": "2026-03-09T09:00:00Z",
    "ai": None,
}


def _scored(run: dict, origin: str) -> dict:
    """A score run as a You revise version."""
    card = run["evaluation_summaries"][0]
    return {
        "id": run["id"],
        "origin": origin,
        "label": run["scoring_input"]["url"],
        "score": card["score"],
        "low": card["low"],
        "high": card["high"],
        "agreement": card.get("agreement"),
        "checks": 1,
        "created_at": run["created_at"],
        "round": 0,
        "parent_ids": [],
        "content": None,
        "gradings": [],
    }


API["/api/projects/proj_loop/improvements"] = [_REVISE]
API["/api/projects/proj_loop/improvements/imp_loop"] = {
    **_REVISE,
    "fields": [],
    "versions": [_scored(_REVISION, "revised"), _scored(_BASELINE, "starting")],
    "outcome": None,
}


# AI writes: the ready-made formats are the app's own, so the wizard's What step is reviewed as it ships; then one
# finished AI improvement of a hero, whose best version beat the founder's.
from personascore.improvements.backend.templates import TEMPLATES  # noqa: E402  # after the fixtures it joins

API["/api/projects/proj_demo/content-formats/templates"] = [t.model_dump(mode="json") for t in TEMPLATES]
API["/api/projects/proj_demo/content-formats"] = []
_HERO = next(t for t in API["/api/projects/proj_demo/content-formats/templates"] if t["id"] == "hero")


def _grading(check: int, total: int, proof: int, relevance: int) -> dict:
    """One grading of a hero in one check, on the fixture card's two questions."""
    card = API["/api/projects/proj_demo/scorecards/card_demo"]
    said = [
        (proof, "It promises a quick setup but shows nothing that backs it.", "Add one figure a shop owner would trust."),
        (relevance, "The button asks for a look, not a commitment.", "Say what the shop owner sees first."),
    ]
    return {
        "scorecard_revision_id": "card_demo",
        "check": check,
        "score": total,
        "criterion_results": [
            {
                "criterion_id": c["id"],
                "criterion_title": c["title"],
                "score": score,
                "evidence": noticed,
                "improvement": better,
            }
            for c, (score, noticed, better) in zip(card["criteria"], said, strict=True)
        ],
    }


def _version(n: int, origin: str, round_: int, idea: str, words: tuple[str, str], *, scores: list[int]) -> dict:
    """A written hero, its headline and subheadline in `words`, judged once for each score given."""
    headline, sub = words
    return {
        "id": f"ver_{n}",
        "round": round_,
        "origin": origin,
        "parent_ids": [],
        "label": idea,
        "created_at": "2026-03-11T09:02:00Z",
        "content": {"headline": headline, "subheadline": sub, "button_label": "See a sample report"},
        "score": sum(scores) / len(scores),
        "low": min(scores),
        "high": max(scores),
        # Each repeated candidate in this scene has two checks four points apart.
        "agreement": {"samples": 2, "sd": 2.83, "level": 3} if len(scores) == 2 else None,
        "checks": len(scores),
        "gradings": [_grading(i, total, total - 6, total + 6) for i, total in enumerate(scores, start=1)],
    }


_AI_WRITES = {
    "id": "imp_demo",
    "project_id": "proj_demo",
    "mode": "ai",
    "name": "Home page hero",
    "goal": "Make a shop owner who has never heard of us read on.",
    "scorecards": [{"scorecard_revision_id": "card_demo", "name": "First impression"}],
    "best_version_id": "ver_1",
    "best_score": 76,
    "starting_version_id": "ver_4",
    "starting_score": 46,
    "version_count": 3,
    "decision": None,
    "created_at": "2026-03-11T09:00:00Z",
}
_AI_WRITES["ai"] = {
    "format_name": "Hero",
    "size": "quick",
    "rounds": 2,
    "rounds_done": 2,
    "final_check_completed": True,
    "job": {
        "id": "job_opt",
        "state": "done",
        "error": None,
        "stage": "",
        "done": 13,
        "total": 13,
        "cost_usd": 0.02,
        "started_at": "2026-03-11T09:00:05Z",
        "finished_at": "2026-03-11T09:03:40Z",
    },
}
# The list shows both kinds together: this AI improvement, and a You revise one decided earlier.
API["/api/projects/proj_demo/improvements"] = [
    _AI_WRITES,
    {
        **_REVISE,
        "id": "imp_pricing",
        "project_id": "proj_demo",
        "name": "Clarify pricing for procurement",
        "decision": {"version_id": "run_rev", "note": "Keep the new pricing table."},
    },
]
API["/api/projects/proj_demo/improvements/imp_demo"] = {
    **_AI_WRITES,
    "fields": _HERO["fields"],
    "outcome": "better",
    "versions": [
        _version(
            1,
            "refined",
            2,
            "Leads with the morning habit",
            (
                "Know your shop's numbers by nine",
                "Yesterday's sales, stock and margins in one page, ready when you open up.",
            ),
            scores=[78, 74],
        ),
        _version(
            2,
            "fresh",
            1,
            "Leads with the cost of guessing",
            ("Stop guessing what sold", "See what moved, what sat and what it earned you, without a spreadsheet."),
            scores=[70, 66],
        ),
        _version(
            3,
            "fresh",
            1,
            "Leads with the setup time",
            ("Set up in an afternoon", "Connect your till once and the dashboards fill themselves in."),
            scores=[58],
        ),
        _version(
            4, "starting", 0, "Your version", ("Analytics for shops", "Dashboards for your business."), scores=[44, 48]
        ),
    ],
}


POSTS: dict[str, object] = {
    "/api/workspaces/workspace_demo/judges/estimate": {
        "credits_per_scorecard": "1",
        "models": ["0.408", "0.48", "0.112"],
    },
    "/api/workspaces/workspace_demo/api-keys": {
        "key": {
            "id": "key_deploy",
            "workspace_id": "workspace_demo",
            "project_id": None,
            "name": "Deploy bot",
            "grants": ["read"],
            "created_by": "Ada",
            "created_at": "2026-03-09T10:00:00Z",
            "expires_at": "2026-06-07T10:00:00Z",
            "last_used_at": None,
        },
        "secret": "psk_demo_0123456789abcdefghijklmnopqrstuv",
    },
}
"""Answers to the forms a scene's steps submit, by API path."""


def _at(path: str) -> Callable[[str], bool]:
    """Matches a fixture API request for `path` whatever its query, such as billing's `?purchase=`."""
    return lambda url: urlsplit(url).hostname == "pscore.test" and urlsplit(url).path == path


def _failing(status: int) -> Callable[[Route], None]:
    """A route handler that answers every request with `status` and a server's plain error detail."""
    return lambda route: route.fulfill(status=status, json={"detail": "The service is unavailable."})


def stage(page: Page, scene: Scene) -> None:
    """Put the page in the scene's state: fail its listed reads, then, once open, take its steps in order."""
    if scene.name == "personas" or scene.name.startswith("personas--"):
        view = "list" if scene.name.endswith("-list") else "grid"
        page.add_init_script(f"localStorage.setItem('personascore-personas-view','{view}')")
    if scene.name in ("project-overview--personas", "project-overview--pages"):
        # The overview remembers its lens as Grid and List are remembered, so a stored choice opens that lens.
        lens = scene.name.rsplit("--", 1)[1]
        page.add_init_script(f"localStorage.setItem('personascore-overview-lens','{lens}')")
    for path, status in scene.fail.items():
        # A page's own route wins over the context's fixtures, so only this scene sees the failure.
        page.route(_at(path), _failing(status))
    page.goto("https://pscore.test" + scene.path)
    for step in scene.steps:
        # Each locator waits for its target, so a step runs as soon as the screen can take it.
        if step.verb == "fill":
            page.get_by_label(step.name, exact=True).fill(step.text or "")
        elif step.verb == "press":
            page.get_by_role("button", name=step.name, exact=True).first.click()
        else:
            # A select's button is named by its label and its value, so it is found by the label alone.
            page.get_by_label(step.name).first.click()
            page.get_by_role("option", name=step.text, exact=True).click()


def serve(route: Route, build: Path) -> None:
    """Serve fixture reads, the scoring price shown on entry, and isolated build assets."""
    url = urlsplit(route.request.url)
    if (
        url.hostname == "pscore.test"
        and url.path == "/api/projects/proj_demo/billing/quote"
        and route.request.method == "POST"
    ):
        terms = route.request.post_data_json
        cards = len(terms.get("scorecard_revision_ids", []))
        standard = 2 * cards
        premium = 6 * cards
        route.fulfill(
            json={
                "id": "quote_demo",
                "workspace_id": "workspace_demo",
                "standard_credits": str(standard),
                "premium_credits": str(premium),
                "maximum_credits": str(premium if terms.get("judge_id") == "premium" else standard),
                "shortfall_credits": "0",
            }
        )
    elif url.hostname == "pscore.test" and route.request.method == "POST" and url.path in POSTS:
        # The answer to a form the audit fills in, such as the key issued in the api-keys--issued scene.
        route.fulfill(json=POSTS[url.path])
    elif url.hostname != "pscore.test" or route.request.method != "GET":
        route.abort()
    elif url.query and f"{url.path}?{url.query}" in API:
        # A fixture for one query of a list, such as one scorecard's runs, before the list's own.
        route.fulfill(json=API[f"{url.path}?{url.query}"])
    elif url.path == "/api/me" and urlsplit(route.request.frame.url).path == "/cli-login":
        route.fulfill(json={**API["/api/me"], "email": "alex@example.test", "user_id": "user_demo"})
    elif url.path == "/api/me" and urlsplit(route.request.frame.url).path == "/agent-consent":
        # This fixture authorizes a real workspace owner, independently of the inventory scenes.
        owner = {**API["/api/me"]["workspaces"][0], "manage_api_keys": True}
        route.fulfill(json={"workspaces": [owner]})
    elif url.path in {
        "/api/projects/proj_demo/documents/doc_aaaaaaaaaaaaaaaa/cover",
        "/api/projects/proj_demo/score-runs/run_done/cover",
        "/api/projects/proj_demo/score-runs/run_panel/cover",
        "/api/projects/proj_demo/score-runs/run_active/cover",
        # The overview's Pages lens shows the cover of each page's latest score.
        "/api/projects/proj_loop/score-runs/run_rev/cover",
    }:
        route.fulfill(path=Path(__file__).with_name("evidence-cover.webp"), content_type="image/webp")
    elif url.path in API:
        route.fulfill(json=API[url.path])
    elif route.request.is_navigation_request():
        route.fulfill(path=build / "index.html", content_type="text/html")
    else:
        asset = (build / url.path.lstrip("/")).resolve()
        if asset.is_relative_to(build) and asset.is_file():
            route.fulfill(path=asset)
        else:
            route.fulfill(status=404)


def inspect(page: Page, scene: str, broken: set[tuple[str, str]]) -> tuple[dict[str, int | str], list[str]]:
    """Measure the page gutter and background, check for overflow, run axe, and check the visual system's rules.

    Records in `broken` each allowable design rule the scene broke, so the audit can report allowances that are no
    longer needed once every scene has rendered.
    """
    page.evaluate("document.fonts.ready")
    # A screen without its frame is reported by the design rules below; measure the body so the audit goes on.
    frame = ".page" if page.locator(".page").count() else "body"
    metrics = page.locator(frame).first.evaluate("""el => ({
      left: Math.round(el.getBoundingClientRect().left), width: Math.round(el.getBoundingClientRect().width),
      background: getComputedStyle(document.body).backgroundColor,
      overflow: document.documentElement.scrollWidth - innerWidth
    })""")
    page.add_script_tag(path=ROOT / "node_modules/axe-core/axe.min.js")
    findings = page.evaluate("""async () => (await axe.run(document, {
      runOnly: {type: 'tag', values: ['wcag2a','wcag2aa','wcag21a','wcag21aa']}
    })).violations.flatMap(v => v.nodes.map(n => v.id + ' ' + n.target.join(' ')))""")
    measured = page.evaluate(COUNT_SCRIPT)
    counts = ScreenCounts(
        primary_actions=measured["primary_actions"],
        featured_surfaces=measured["featured_surfaces"],
        bare_content=tuple(measured["bare_content"]),
        wide_controls=tuple(measured["wide_controls"]),
        header_controls=tuple(HeaderControl(**control) for control in measured["header_controls"]),
        framed=measured["framed"],
        titled=measured["titled"],
    )
    broken.update((scene, rule) for rule in broken_rules(counts))
    findings.extend(design_findings(counts, ALLOWANCES.get(scene, frozenset())))
    return metrics, findings


# Two kinds of change, because rendering noise and a real restyle differ in shape, not only in size.
# A pixel changed strongly when a colour channel moves by more than CHANNEL_TOLERANCE: new or moved content. A
# few may be noise, so a capture fails only when more than MAX_CHANGED of its pixels did.
CHANNEL_TOLERANCE = 32
MAX_CHANGED = 0.001
# A pixel changed faintly when a channel moves by more than FAINT_TOLERANCE but not CHANNEL_TOLERANCE: a shift
# between neighbouring shades. Anti-aliasing of light text on a dark ground does this to scattered glyph pixels
# from one run to the next, well under 1% of a screen; a swapped background does it to most of the screen. So a
# capture fails when more than MAX_FAINT of its pixels changed faintly. FAINT_TOLERANCE must stay below the
# smallest channel gap between two background tokens (8, `selected` against `tint`; snapshots_test.py checks
# it): with one tolerance of 32, Findings once moved from white to a grey background without failing.
FAINT_TOLERANCE = 6
MAX_FAINT = 0.02


_COMPARE = """async ([a, b, strong, faint]) => {
  const load = (src) => new Promise((ok, fail) => {
    const i = new Image(); i.onload = () => ok(i); i.onerror = fail; i.src = src;
  });
  const [x, y] = await Promise.all([load(a), load(b)]);
  if (x.width !== y.width || x.height !== y.height)
    return {same_size: false, changed: x.width * x.height, faint: 0, total: x.width * x.height, diff: null};
  const c = document.createElement("canvas"); c.width = x.width; c.height = x.height;
  const g = c.getContext("2d");
  g.drawImage(x, 0, 0); const p = g.getImageData(0, 0, c.width, c.height);
  g.drawImage(y, 0, 0); const q = g.getImageData(0, 0, c.width, c.height);
  const out = g.createImageData(c.width, c.height);
  const w = c.width, h = c.height;
  const close = (a, ai, b, bi, tol) => Math.max(
    Math.abs(a[ai] - b[bi]), Math.abs(a[ai+1] - b[bi+1]), Math.abs(a[ai+2] - b[bi+2])) <= tol;
  // A glyph edge that moved by under a pixel is rendering noise: the pixel only counts as changed when nothing
  // within one pixel of it in the other image matches it, either way round.
  const near = (a, b, x, y, tol) => {
    for (let dy = -1; dy <= 1; dy++) for (let dx = -1; dx <= 1; dx++) {
      const nx = x + dx, ny = y + dy;
      if (nx >= 0 && ny >= 0 && nx < w && ny < h && close(a, (y * w + x) * 4, b, (ny * w + nx) * 4, tol)) return true;
    }
    return false;
  };
  const moved = (i, x, y, tol) =>
    !close(p.data, i, q.data, i, tol) && (!near(p.data, q.data, x, y, tol) || !near(q.data, p.data, x, y, tol));
  let changed = 0, faintly = 0;
  for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) {
    const i = (y * w + x) * 4;
    // Faint is tested only when strong is not: a strong change is also faint, and counts once.
    const isStrong = moved(i, x, y, strong);
    const isFaint = !isStrong && moved(i, x, y, faint);
    const v = 255 - (255 - q.data[i]) * 0.15;
    if (isStrong) changed++;
    if (isFaint) faintly++;
    const [r, gr, bl] = isStrong ? [220, 0, 0] : isFaint ? [240, 150, 0] : [v, v, v];
    out.data[i] = r; out.data[i+1] = gr; out.data[i+2] = bl; out.data[i+3] = 255;
  }
  g.putImageData(out, 0, 0);
  return {same_size: true, changed, faint: faintly, total: c.width * c.height, diff: c.toDataURL("image/png")};
}"""


def pixel_change(page: Page, before: bytes, after: bytes) -> tuple[str, bytes | None] | None:
    """How two captures differ beyond rendering noise, in words with a diff image, or None when they match."""
    if before == after:
        return None
    urls = ["data:image/png;base64," + base64.b64encode(png).decode() for png in (before, after)]
    result = page.evaluate(_COMPARE, [*urls, CHANNEL_TOLERANCE, FAINT_TOLERANCE])
    diff = base64.b64decode(result["diff"].split(",", 1)[1]) if result["diff"] else None
    if not result["same_size"]:
        return "the screenshot changed size", diff
    if result["changed"] <= result["total"] * MAX_CHANGED and result["faint"] <= result["total"] * MAX_FAINT:
        return None
    share = (result["changed"] + result["faint"]) / result["total"]
    return f"{share:.1%} of pixels changed", diff


def _run_base_driver(base_driver: Path) -> dict[str, Any]:
    """Load the last version's driver, letting it import app modules that this version has since moved or removed.

    Its fixtures import app modules such as content templates. Those resolve from this checkout first, so a module
    the last version had and this one renamed is found in the last version's own source instead.
    """
    package = sys.modules["personascore"]  # imported by this version's own fixtures
    base_package = str(base_driver.parents[5])
    package.__path__.append(base_package)
    try:
        return runpy.run_path(str(base_driver))
    finally:
        package.__path__.remove(base_package)


class Comparison:
    """The last version's captures, taken now or reused from `cache`, and what changed in this version against them.

    Writes each changed screen's before, after and diff images, and a report.md listing every change, to `report`.
    """

    def __init__(
        self,
        browser: Browser,
        base_build: Path | None,
        cache: Path,
        report: Path,
        base_name: str,
        *,
        base_driver: Path | None,
    ) -> None:
        self.browser = browser
        self.base_build = base_build
        self.cache = cache
        self.report = report
        self.base_name = base_name
        # Captured afresh unless an earlier run left a complete set for this version.
        self.reuse = (cache / "complete").is_file()
        cache.mkdir(parents=True, exist_ok=True)
        report.mkdir(parents=True, exist_ok=True)
        self.changes: list[str] = []
        self.context: BrowserContext | None = None
        # A previous release needs its own routes, fixtures and labels after an intentional contract change.
        scenes = SCENES
        self.open_context = new_context
        self.hold_loading = hold_loading_scene
        self.stage_scene = stage
        if base_driver is not None and not self.reuse:
            driver = _run_base_driver(base_driver)
            scenes = parse_scenes(base_driver.with_name("scenes.json").read_text())
            self.open_context = driver["new_context"]
            self.hold_loading = driver["hold_loading_scene"]
            self.stage_scene = driver["stage"]
        self.scenes = {scene.name: scene for scene in scenes}

    def open(self, width: int, theme: str) -> None:
        """Start the last version's browser context for one width and theme, unless its captures are reused."""
        if not self.reuse and self.base_build:
            self.context = self.open_context(self.browser, width, theme, self.base_build)

    def close(self) -> None:
        """End the last version's context for the width and theme just checked."""
        if self.context:
            self.context.close()
            self.context = None

    def before(self, scene: Scene, label: str) -> tuple[bytes, list[Landmark]] | None:
        """The last version's capture of `scene`, or None when it could not show the scene."""
        image, marks, missing = self.cache / f"{label}.png", self.cache / f"{label}.json", self.cache / f"{label}.new"
        previous_scene = self.scenes.get(scene.name)
        if not self.reuse and self.context and previous_scene is not None:
            page = self.context.new_page()
            page.set_default_timeout(BASE_TIMEOUT_MS)
            self.hold_loading(page, previous_scene.name)
            try:
                self.stage_scene(page, previous_scene)
                page.get_by_text(previous_scene.ready, exact=True).first.wait_for()
                page.evaluate("document.fonts.ready")
                image.write_bytes(page.screenshot(animations="disabled"))
                write_marks(marks, [Landmark(**mark) for mark in page.evaluate(LANDMARK_SCRIPT)])
            except PlaywrightError:
                missing.write_text("")
            finally:
                page.close()
        if not image.is_file():
            return None
        return image.read_bytes(), read_marks(marks)

    def compare(self, page: Page, scene: Scene, label: str, review_dir: Path | None) -> None:
        """Capture this version of the open scene and record how it differs from the last version's."""
        after = page.screenshot(animations="disabled")
        marks = [Landmark(**mark) for mark in page.evaluate(LANDMARK_SCRIPT)]
        before = self.before(scene, label)
        if before is None:
            self.changes.append(f"{label}: new, not shown by {self.base_name}")
            (self.report / f"{label}.after.png").write_bytes(after)
            if review_dir:
                (review_dir / f"{label}.png").write_bytes(after)
            return
        pixels = pixel_change(page, before[0], after)
        moved = landmark_changes(before[1], marks)
        if pixels is None and not moved:
            return
        words = ([pixels[0]] if pixels else []) + (
            # A long list means one cause, such as a taller header, shifted everything; the first few name it.
            ["; ".join(moved[:5]) + (f"; and {len(moved) - 5} more" if len(moved) > 5 else "")] if moved else []
        )
        self.changes.append(f"{label}: {'; '.join(words)}")
        (self.report / f"{label}.before.png").write_bytes(before[0])
        (self.report / f"{label}.after.png").write_bytes(after)
        if pixels and pixels[1]:
            (self.report / f"{label}.diff.png").write_bytes(pixels[1])
        if review_dir:
            (review_dir / f"{label}.png").write_bytes(after)

    def finish(self) -> None:
        """Mark a fresh set of captures complete for reuse, then write and print the report."""
        if not self.reuse:
            (self.cache / "complete").write_text("")
        lines = [f"# Screens changed since {self.base_name}", ""]
        lines += [f"- {change}" for change in self.changes] or ["No screen changed."]
        (self.report / "report.md").write_text("\n".join(lines) + "\n")
        print(f"Screens changed since {self.base_name}: {len(self.changes) or 'none'}")
        for change in self.changes:
            print(f"  {change}")
        if self.changes:
            print(f"Before, after and diff images: {self.report}")


def hold_loading_scene(page: Page, name: str) -> None:
    """Delay only the selected data read until after its browser checks and capture."""
    # Hold the data response until the loading scene has been inspected and photographed.
    root = "https://pscore.test/api"
    if "--loading" in name:
        endpoints = (
            [f"{root}/projects/proj_demo/personas/per_demo"]
            if name == "persona--loading"
            else [
                f"{root}/projects/proj_demo/personas",
                f"{root}/projects/proj_demo/committees",
                f"{root}/persona-directory",
            ]
        )
        page.add_init_script(f"""(() => {{
          const fetch = window.fetch.bind(window);
          const release = new Promise(resolve => {{ window.releaseFixture = resolve; }});
          window.fetch = async (input, init) => {{
            if ({json.dumps(endpoints)}.includes(new URL(input.url ?? input, location.href).href)) await release;
            return fetch(input, init);
          }};
        }})()""")


def new_context(browser: Browser, width: int, theme: str, build: Path) -> BrowserContext:
    """A browser context at one width and theme that serves `build` and the fixture API."""
    context = browser.new_context(
        viewport={"width": width, "height": 920},
        reduced_motion="reduce",
        locale="en-US",
        timezone_id="UTC",
        service_workers="block",
    )
    context.add_init_script(f"localStorage.setItem('personascore-theme','{theme}')")
    context.route("**/*", lambda route: serve(route, build))
    return context


def check_long_ai_improvement(page: Page) -> bool:
    """Long written copy and grading text should stay inside expanded result panels."""
    path = "/api/projects/proj_demo/improvements/imp_demo"
    result = API[path]
    best, *others = result["versions"]
    gradings = [
        {
            **grading,
            "criterion_results": [
                {**question, "criterion_title": "criterion" * 20, "evidence": "evidence" * 40}
                for question in grading["criterion_results"]
            ],
        }
        for grading in best["gradings"]
    ]
    long_best = {
        **best,
        "content": {**best["content"], "headline": "headline" * 7},
        "label": "approach" * 14,
        "gradings": gradings,
    }
    page.route(_at(path), lambda route: route.fulfill(json={**result, "versions": [long_best, *others]}))
    page.reload()
    page.get_by_role("button", name="Version 1 in full", exact=False).click()
    return page.locator("main .l-panel").evaluate_all(
        "panels => panels.every(panel => panel.scrollWidth <= panel.clientWidth)"
    )


def check_long_scorecard(page: Page, scene: Scene) -> bool:
    """Long descriptions, questions, and anchors must wrap inside the rubric and its header."""
    path = "/api/projects/proj_demo/scorecards/card_demo"
    card = API[path]
    question = {
        **card["criteria"][0],
        "title": "criterion" * 20,
        "anchors": [{"score": 0, "text": "evidence" * 30}],
    }
    detail = {**card, "description": "description" * 20, "criteria": [question]}
    page.route(_at(path), lambda route: route.fulfill(json=detail))
    page.reload()
    page.get_by_text(scene.ready, exact=True).first.wait_for()
    page.get_by_role("button", name="Expand all", exact=True).click()
    return page.locator(".scorecard-hero, .rubric").evaluate_all(
        "elements => elements.every(element => element.scrollWidth <= element.clientWidth)"
    )


def check_long_result(page: Page, scene: Scene) -> bool:
    """A long captured address and unbroken evidence must stay within the paper on a phone."""
    question = {
        **_FINISHED["criterion_results"][0],
        "criterion_title": "criterion" * 20,
        "evidence": "evidence" * 40,
    }
    result = {
        **_DONE,
        "scoring_input": {**_DONE["scoring_input"], "url": "https://acme.example/" + "pricing" * 30},
        "evaluations": [{**_FINISHED, "criterion_results": [question]}],
    }
    page.route(
        _at("/api/projects/proj_demo/score-runs/run_done"),
        lambda route: route.fulfill(json=result),
    )
    page.reload()
    page.get_by_text(scene.ready, exact=True).wait_for()
    return page.locator("main .page, .p-sheet, .run-finding-notes").evaluate_all(
        "elements => elements.every(element => element.scrollWidth <= element.clientWidth)"
    )


def check_workspace_navigation(page: Page, scene: Scene, width: int) -> list[str]:
    """Keep long workspace labels inside the sidebar and project drafts inside their workspace."""
    name = "Example" * 16
    workspace = {**API["/api/me"]["workspaces"][0], "name": name}
    other = {"id": "workspace_other", "name": "Second workspace", "role": "owner"}
    other_project = {
        **PROJECT,
        "id": "proj_other",
        "name": "Project in the second workspace",
        "workspace_id": "workspace_other",
    }
    page.route(_at("/api/me"), lambda route: route.fulfill(json={"workspaces": [workspace, other]}))
    page.route(_at("/api/workspaces/workspace_other/projects"), lambda route: route.fulfill(json=[other_project]))
    page.reload()
    page.get_by_text(scene.ready, exact=True).wait_for()

    def navigation() -> Locator:
        if width <= 900:
            page.get_by_role("button", name="Menu", exact=True).click()
            return page.locator(".drawer-dialog .side-nav-body")
        return page.locator(".app-side")

    issues = []
    sidebar = navigation()
    sidebar.get_by_role("button", name="Workspace", exact=True).click()
    sidebar.get_by_role("link", name=name, exact=True).wait_for()
    if not sidebar.evaluate("element => element.scrollWidth <= element.clientWidth"):
        issues.append("a long workspace name overflowed the sidebar")
    if width <= 900:
        page.get_by_role("button", name="Close menu").click()
    page.get_by_role("button", name="New project").click()
    page.get_by_label("Project name").fill("A draft for the first workspace")
    sidebar = navigation()
    if width <= 900:
        # Reopening the drawer on the projects list starts with its workspace group closed.
        sidebar.get_by_role("button", name="Workspace", exact=True).click()
    sidebar.get_by_role("link", name="Second workspace", exact=True).press("Enter")
    page.wait_for_url("**/w/workspace_other")
    page.get_by_text(other_project["name"], exact=True).wait_for()
    try:
        page.wait_for_function("document.activeElement === document.getElementById('main')", timeout=1000)
    except PlaywrightError:
        issues.append("keyboard navigation did not move focus to the destination's main content")
    if page.get_by_label("Project name").is_visible():
        issues.append("a new project draft followed the user to another workspace")

    page.route(_at("/api/projects/proj_demo"), lambda route: route.fulfill(json={**PROJECT, "name": name}))
    page.goto("https://pscore.test/p/proj_demo")
    sidebar = navigation()
    sidebar.get_by_role("button", name=f"{name}, switch project").wait_for()
    if not sidebar.evaluate("element => element.scrollWidth <= element.clientWidth"):
        issues.append("a long project name overflowed the switcher")
    workspace = sidebar.get_by_role("button", name="Workspace", exact=True)
    if workspace.get_attribute("aria-expanded") != "false":
        issues.append("workspace links were expanded on entering a project")
    workspace.press("Enter")
    sidebar.get_by_role("link", name="Second workspace team", exact=True).wait_for()
    if not sidebar.evaluate("element => element.scrollWidth <= element.clientWidth"):
        issues.append("expanded workspace links overflowed the project sidebar")
    return issues


def check_long_judge_name(page: Page) -> bool:
    """Keep the edit action and its tooltip usable with the maximum supported Judge name."""
    name = "W" * 100
    standard, quick = JUDGE_LIBRARY["judges"]
    library = {**JUDGE_LIBRARY, "judges": [standard, {**quick, "name": name}]}
    page.route(_at("/api/workspaces/workspace_demo/judges"), lambda route: route.fulfill(json=library))
    page.reload()
    edit = page.get_by_role("link", name=f"Edit {name}", exact=True)
    edit.wait_for()
    if not page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth"):
        return False
    # Move the pointer before entering the button so React Aria sees mouse modality.
    edit.scroll_into_view_if_needed()
    page.mouse.move(100, 100)
    edit.hover()
    tooltip = page.get_by_role("tooltip")
    tooltip.wait_for(timeout=2_000)
    return tooltip.evaluate("element => element.scrollWidth <= element.clientWidth")


def check_connection_endpoint(page: Page) -> bool:
    """Keep a valid long server URL inside the connection setup card."""
    path = "/api/workspaces/workspace_demo/agent-connections"
    endpoint = f"https://{'a' * 63}.{'b' * 63}.example.test/api/mcp"
    page.route(_at(path), lambda route: route.fulfill(json={**API[path], "endpoint": endpoint}))
    page.reload()
    page.get_by_text(endpoint, exact=True).wait_for()
    return page.locator("main").evaluate("element => element.scrollWidth <= element.clientWidth")


def check_mobile_focus_below_header(page: Page) -> bool:
    """Keep a focused purchase control visible when tabbing back toward the phone header."""
    earlier = page.get_by_role("button", name="Buy pack of 100 credits", exact=True)
    page.get_by_role("button", name="Buy pack of 500 credits", exact=True).focus()
    # Put the previous control behind the sticky header, as when the buyer has scrolled down the page.
    earlier.evaluate("button => window.scrollBy(0, button.getBoundingClientRect().top)")
    page.keyboard.press("Shift+Tab")
    return earlier.evaluate("""button => button === document.activeElement &&
        button.getBoundingClientRect().top >= document.querySelector('.app-topbar').getBoundingClientRect().bottom""")


def check_long_persona_fields(page: Page, scene: Scene) -> bool:
    """Titles, segments, descriptions, and review feedback cannot widen a persona screen."""
    base = "/api/projects/proj_demo/personas"
    values = {
        "name": "Principal" * 13,
        "segment": "International" * 10,
        "description": "Responsibilities" * 30,
    }
    sharing_path = f"{base}/per_demo/sharing"
    endpoints = {
        "persona": (f"{base}/per_demo", PERSONA | values),
        "directory-entry": ("/api/persona-directory/listing_demo", LISTING | values),
        "committee": (base, [PERSONA | values]),
        "persona-sharing": (
            sharing_path,
            API[sharing_path] | {"preview": LISTING | values, "reason": "Feedback" * 100},
        ),
    }
    path, body = endpoints[scene.name]
    page.route(_at(path), lambda route: route.fulfill(json=body))
    page.reload()
    page.get_by_text(scene.ready, exact=True).wait_for()
    page.get_by_text(values["name"], exact=False).first.wait_for()
    return page.locator("main .page").evaluate("element => element.scrollWidth <= element.clientWidth")


def check_scene_interactions(page: Page, scene: Scene, width: int) -> list[str]:
    """Exercise additional states after measuring the reference scene."""
    name = scene.name
    if name == "billing" and width == 390 and not check_mobile_focus_below_header(page):
        return ["the sticky phone header covered a focused purchase control"]
    if name == "score-run" and width == 390 and not check_long_result(page, scene):
        return ["a long result overflowed the scorecard"]
    if name == "scorecard" and width == 390 and not check_long_scorecard(page, scene):
        return ["long scorecard text overflowed its container"]
    if name == "improvement" and not check_long_ai_improvement(page):
        return ["long written content or grading notes overflowed the result"]
    if name == "projects":
        return check_workspace_navigation(page, scene, width)
    if name == "judges" and not check_long_judge_name(page):
        return ["a long Judge name overflowed the page or the edit tooltip"]
    if name == "agent-connections" and not check_connection_endpoint(page):
        return ["a long server URL overflowed the page"]
    if name in {"persona", "directory-entry", "committee", "persona-sharing"} and not check_long_persona_fields(page, scene):
        return ["long persona text overflowed the page"]
    return []


def review(
    browser: Browser, build: Path, *, comparison: Comparison | None = None, review_dir: Path | None = None
) -> list[str]:
    """Check every screen within each viewport and theme, waiting for loaded content before measurement.

    With a `comparison`, each screen is also captured and compared with the last version's. What changed is a
    report, not a failure: an intended change needs nothing recorded, and only the checks here fail the gate.
    """
    failures: list[str] = []
    broken: set[tuple[str, str]] = set()
    for width in (390, 1440):
        for theme in ("light", "dark"):
            context = new_context(browser, width, theme, build)
            if comparison:
                comparison.open(width, theme)
            reference = None
            for scene in SCENES:
                name = scene.name
                page = context.new_page()
                label = f"{name}-{theme}-{width}"
                hold_loading_scene(page, name)
                stage(page, scene)
                page.get_by_text(scene.ready, exact=True).first.wait_for()
                metrics, violations = inspect(page, name, broken)
                failures.extend(f"{label}: {issue}" for issue in violations)
                if metrics["overflow"] or (reference and reference != metrics):
                    failures.append(f"{label}: layout {metrics}, expected same geometry as {reference} and no overflow")
                reference = metrics
                if comparison:
                    comparison.compare(page, scene, label, review_dir)
                if "--loading" in name:
                    heading = page.get_by_role("heading", level=1).first
                    before = heading.bounding_box()
                    page.evaluate("window.releaseFixture()")
                    page.locator("[data-skeleton-layout]").first.wait_for(state="hidden")
                    if name.startswith("personas--") and heading.bounding_box() != before:
                        failures.append(f"{label}: roster heading moved as its data arrived")
                failures.extend(f"{label}: {issue}" for issue in check_scene_interactions(page, scene, width))
                page.close()
            if comparison:
                comparison.close()
            context.close()
    if comparison:
        comparison.finish()
    failures.extend(stale_allowances(broken))
    return failures


def main() -> int:
    """Print every screen failure before returning a failing status."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("build", type=Path)
    parser.add_argument("--compare-cache", type=Path, help="The last version's captures, reused when complete.")
    parser.add_argument("--base-build", type=Path, help="The last version's build, when its captures are not cached.")
    parser.add_argument("--base-driver", type=Path, help="The fixture driver from the last version.")
    parser.add_argument("--base-name", default="the last version")
    parser.add_argument("--report", type=Path, default=ROOT / ".local/ui-diffs")
    parser.add_argument("--review-dir", type=Path)
    args = parser.parse_args()
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        comparison = (
            # Resolved as the build is, since serve() only answers for assets inside the build's real path.
            Comparison(
                browser,
                args.base_build.resolve() if args.base_build else None,
                args.compare_cache,
                args.report,
                args.base_name,
                base_driver=args.base_driver,
            )
            if args.compare_cache
            else None
        )
        failures = review(browser, args.build.resolve(), comparison=comparison, review_dir=args.review_dir)
        browser.close()
    for failure in failures:
        print(failure)
    return int(bool(failures))


if __name__ == "__main__":
    sys.exit(main())
