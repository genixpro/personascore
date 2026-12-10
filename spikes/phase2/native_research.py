"""Spike: persona research with only the provider's own web tools, no reader of ours.

The question (phase 2): if the model searches and opens pages with the provider's hosted tools, what comes back
that code can check? Specifically: which pages the provider says it used, whether each sentence of the answer is
tied to its sources by the provider (not by the model's say-so), whether the addresses are real or redirect
links, and what a run costs. Two shapes are tried: a plain-text answer of numbered findings, and a structured one.

Every model request goes through LlmRun, so it is in the `llm_calls` ledger under workspace `workspace_spike`, project
`proj_phase2`. Usage: uv run python spikes/phase2/native_research.py [text|structured ...]
"""

from __future__ import annotations

import asyncio
import dataclasses
import json
import sys
import time
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field
from pydantic_ai import Agent, NativeOutput
from pydantic_ai.capabilities import WebFetch, WebSearch
from pydantic_ai.messages import ModelResponse, TextPart
from pydantic_ai.usage import UsageLimits

from personascore.general.backend.llm.runtime import CallSettings, LlmRun
from personascore.general.backend.store import Store, close_clients
from personascore.ontology.backend.ids import new_id

OUT = Path(__file__).parent / "results"
MODEL = "gemini-3.8-flash"
PROMPT = (
    "Persona: Head of Product at a 20-80 person B2B SaaS company\n"
    "Category: product analytics and dashboards for small product teams"
)

INSTRUCTIONS = """You research a kind of professional so that a product team can understand them.

Search the web for what people in this role say about their work, their frustrations and how they buy tools in
the given category, and open the most useful pages to read them. Prefer first-hand accounts (forums, reviews,
interviews, surveys) over vendor marketing. Research the role, not any particular product.

Say only what a page you found supports."""

TEXT_FORMAT = """

Answer with numbered findings, one per line and nothing else, each a single sentence that starts with its kind:
1. PAIN: ...
2. TRIGGER: ...
3. OBJECTION: ...
Give three to five pains, up to three triggers (events that make them look for a new tool) and up to three
objections (reasons they hesitate to buy)."""


class Finding(BaseModel):
    """One claim about the persona."""

    statement: str = Field(description="The claim, in one sentence.")


class QuickResearch(BaseModel):
    """What quick-mode research returns for one persona."""

    pains: list[Finding] = Field(description="Their three to five most evidenced pain points in this category.")
    triggers: list[Finding] = Field(description="Up to three events that make them look for a new tool.")
    objections: list[Finding] = Field(description="Up to three reasons they hesitate to buy.")


text_agent: Agent[None, str] = Agent(
    name="native_research_text", instructions=INSTRUCTIONS + TEXT_FORMAT, capabilities=[WebSearch(), WebFetch()]
)
structured_agent: Agent[None, QuickResearch] = Agent(
    name="native_research_structured",
    output_type=NativeOutput(QuickResearch),
    instructions=INSTRUCTIONS,
    capabilities=[WebSearch(), WebFetch()],
)


def _plain(value: Any) -> Any:
    """A message part as JSON-ready data, long strings cut."""
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return {f.name: _plain(getattr(value, f.name)) for f in dataclasses.fields(value) if getattr(value, f.name) is not None}
    if isinstance(value, dict):
        return {str(k): _plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(v) for v in value]
    if isinstance(value, str) and len(value) > 1500:
        return value[:1500] + f"...[{len(value)} chars]"
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return repr(value)[:300]


async def run(shape: str, store: Store) -> dict[str, object]:
    """One run in the given shape; returns every response part and what it cost."""
    job_id = new_id("job")
    llm = LlmRun(store, workspace_id="workspace_spike", project_id="proj_phase2", job_id=job_id)
    agent = text_agent if shape == "text" else structured_agent
    started = time.monotonic()
    row: dict[str, object] = {"shape": shape, "model": MODEL, "job_id": job_id}
    try:
        answer = await llm.run(
            agent,  # type: ignore[arg-type]
            PROMPT,
            purpose=f"spike:native_research_{shape}",
            model=MODEL,
            call=CallSettings(max_tokens=8000, effort="medium"),
            limits=UsageLimits(request_limit=10),
        )
    except Exception as e:  # noqa: BLE001 -- a spike: any failure is itself the finding
        row |= {"ok": False, "error": f"{type(e).__name__}: {str(e)[:1500]}"}
    else:
        parts: list[object] = []
        cited: list[object] = []
        for message in answer.all_messages():
            if not isinstance(message, ModelResponse):
                continue
            for part in message.parts:
                parts.append({"part": type(part).__name__, **_plain(part)})
                if isinstance(part, TextPart) and part.citations:
                    for c in part.citations:
                        span = part.content[c.anchor.start : c.anchor.end] if c.anchor else None
                        cited.append({"text": span, "sources": [_plain(s) for s in c.sources]})
        output = answer.output
        row |= {
            "ok": True,
            "requests": answer.usage().requests,
            "output": output if isinstance(output, str) else output.model_dump(),
            "citations": cited,
            "parts": parts,
        }
    row |= {
        "seconds": round(time.monotonic() - started, 1),
        "input_tokens": llm.input_tokens,
        "output_tokens": llm.output_tokens,
        "cost_usd": round(llm.cost_usd, 4),
    }
    await llm.aclose()
    return row


async def main(shapes: list[str]) -> None:
    """Run each shape once and save everything."""
    store = Store()
    await store.ensure_indexes()
    try:
        for shape in shapes:
            row = await run(shape, store)
            (OUT / f"native_{shape}.json").write_text(json.dumps(row, indent=2, default=str) + "\n", encoding="utf-8")
            brief = {k: v for k, v in row.items() if k not in ("parts", "citations", "output")}
            print(json.dumps(brief, indent=2, default=str))
    finally:
        await close_clients()


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1:] or ["text", "structured"]))
