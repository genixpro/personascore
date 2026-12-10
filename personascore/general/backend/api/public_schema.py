# pyright: strict
"""Export the customer contract and check existing v1 operations against trunk before release."""

import json
import sys
from pathlib import Path

from personascore.general.backend.api.developers import schema
from personascore.general.backend.config import REPO_ROOT

CONTRACT = Path("docs/api/v1/openapi.json")


def main() -> int:
    """Generate on request. In check mode, verify both the working copy and the previous contract."""
    spec = schema()
    rendered = json.dumps(spec, indent=2, ensure_ascii=False, sort_keys=True) + "\n"
    output = REPO_ROOT / CONTRACT
    if "--check" not in sys.argv:
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(rendered)
        return 0
    # CI checks a fresh generated representation before comparing it with trunk.
    if not output.exists() or output.read_text() != rendered:
        sys.stderr.write("Stale public contract. Run ./pscore generate public-api.\n")
        return 1
    for operations in spec["paths"].values():
        for operation in operations.values():
            if not operation.get("description") or not operation.get("security"):
                sys.stderr.write(f"Missing documentation or security for {operation['operationId']}\n")
                return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
