"""How often does each answer shape come back with one provider citation per statement?

Runs the two agents of native_research.py (findings as numbered lines of text, and as a JSON object) several times
each and counts, per run, the statements the provider tied a citation to. Live and paid: about $0.12 a run.

    uv run python spikes/phase2/shape_reliability.py 4
"""

from __future__ import annotations

import asyncio
import json
import re
import sys
from pathlib import Path

from pydantic_ai.messages import ModelResponse, TextPart
from pydantic_ai.usage import UsageLimits

sys.path.insert(0, str(Path(__file__).parent))
import native_research as nr  # noqa: E402

from personascore.general.backend.llm.runtime import CallSettings, LlmRun  # noqa: E402
from personascore.general.backend.store import Store, close_clients  # noqa: E402
from personascore.ontology.backend.ids import new_id  # noqa: E402


async def one(shape: str, store: Store, n: int) -> dict[str, object]:
    """One run in `shape`: how many statements it made and how many got a citation of their own."""
    llm = LlmRun(store, workspace_id="workspace_spike", project_id="proj_phase2", job_id=new_id("job"))
    agent = nr.text_agent if shape == "text" else nr.structured_agent
    try:
        answer = await llm.run(
            agent,
            nr.PROMPT,
            purpose=f"shape:{shape}",
            model=nr.MODEL,
            call=CallSettings(max_tokens=8000, effort="medium"),
            limits=UsageLimits(request_limit=4),
        )
    except Exception as e:  # noqa: BLE001 - a spike records whatever happened
        return {"shape": shape, "run": n, "error": repr(e)[:200]}
    finally:
        await llm.aclose()
    part = [p for m in answer.all_messages() if isinstance(m, ModelResponse) for p in m.parts if isinstance(p, TextPart)][-1]
    text = part.content
    if shape == "text":
        spans = [(m.start(), m.end()) for m in re.finditer(r"[^\n]+", text) if m.group().strip()]
    else:
        out = answer.output
        spans = []
        for finding in out.pains + out.triggers + out.objections:
            at = text.find(finding.statement)
            at = at if at >= 0 else text.find(json.dumps(finding.statement)[1:-1])
            spans.append((at, at + len(finding.statement)) if at >= 0 else (-1, -1))
    citations = part.citations or []
    anchors = [(c.anchor.start, c.anchor.end) for c in citations if c.anchor]
    # A citation of a statement's own: it starts no earlier than the statement's label or key and ends with it.
    own = sum(1 for s in spans if any(a[0] >= s[0] - 30 and a[1] <= s[1] + 5 for a in anchors))
    several = sum(1 for a in anchors if sum(1 for s in spans if min(a[1], s[1]) - max(a[0], s[0]) > 20) > 1)
    return {
        "shape": shape,
        "run": n,
        "statements": len(spans),
        "citations": len(citations),
        "statements_with_a_citation_of_their_own": own,
        "citations_across_several_statements": several,
    }


async def main() -> None:
    """Run each shape as many times as the first argument says, all at once, and save the counts."""
    runs = int(sys.argv[1]) if len(sys.argv) > 1 else 4
    store = Store()
    results = await asyncio.gather(*[one(shape, store, n) for shape in ("text", "structured") for n in range(runs)])
    output = Path(sys.argv[2]) if len(sys.argv) > 2 else nr.OUT / "shape_reliability.json"
    output.write_text(json.dumps(results, indent=1) + "\n")
    for result in results:
        print(json.dumps(result))
    await close_clients()


if __name__ == "__main__":
    asyncio.run(main())
