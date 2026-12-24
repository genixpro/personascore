# pyright: strict
"""Example request bodies published in the contract, keyed by operation ID."""

EXAMPLES: dict[str, dict[str, object]] = {
    "create_project": {"name": "Release review", "product": {"url": "https://example.com"}},
    "replace_product": {
        "product": {
            "url": "https://example.com",
            "description": "Tools for product teams.",
            "category": "Analytics",
            "alternatives": [],
        },
    },
    "start_product_analysis": {"url": "https://example.com"},
    "create_persona": {"name": "Head of Product", "segment": "B2B software teams"},
    "create_quote": {
        "pricing_target": {"kind": "score_run", "scoring_input": {"kind": "web", "url": "https://example.com"}},
        "judge_id": "standard",
    },
    "start_score_run": {"scoring_input": {"kind": "web", "url": "https://example.com"}, "judge_id": "standard"},
}
