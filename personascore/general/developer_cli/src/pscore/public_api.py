"""Check the generated public contract against the last published version on trunk."""

import json
import subprocess
from collections.abc import Callable
from hashlib import sha256
from pathlib import Path
from typing import Any

import typer

from pscore import env

CONTRACT = Path("docs/api/v1/openapi.json")
ROOT_CONTRACT = "6ac0b31637b129aca624830f73f72817288c94edcac35159844f0f45392485df"


# The in-place v1 cutover approves just these output formats. Future changes are still compared to the
# published semantic contract, including the patterns and required fields introduced by this release.
_SEMANTIC = "x-personascore-identifiers"
_SLUG = "[a-z0-9]+(?:-[a-z0-9]+)*"
_SID_TYPES = {
    "org": "",
    "proj": "",
    "per": "persona:",
    "cap": "capture:",
    "eval": "evaluation:",
    "job": "job:",
    "res": "research:",
    "pan": "analysis:",
    "sug": "suggestions:",
    "run": "run:",
    "card": "scorecard:",
}
_SID_CUTOVER = {f"^{prefix}_[A-Za-z0-9_-]+$": f"^{kind}{_SLUG}$" for prefix, kind in _SID_TYPES.items()}


# The owner approved switching the scoring contract in place before any external clients used it.
# Only this exact release pair is authorized; later changes compare against the new contract normally.
SCORING_CUTOVER = (
    "0f1b2132e0213de79b1001f0587ad777c7adda682ad454a298b5051188b4fa64",
    "f8f8c3a18ee03020633c2e8fbb534a545c5bbbe5ef9d48dde84e47c5daaa1eab",
)


# One deliberate pre-user cutover of the workspace, scoring, and credit vocabulary.
NAMING_CUTOVER = (
    "9406d7e9c6f701783185b5f4fef4b4bed45aa85e419e92d05a2d33448d198586",
    "d3229419758bbbddab9001e51aba3614a4531432dab4d0450ed3d5f10ac9338b",
)


def fingerprint(document: dict[str, Any]) -> str:
    """Identify a generated contract independent of property order or whitespace."""
    return sha256(json.dumps(document, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def root_problems(current: dict[str, Any], approved: str) -> list[str]:
    """Match the first public contract to the reviewed private contract when no parent exists."""
    return [] if fingerprint(current) == approved else ["First release differs from the approved v1 contract."]


def release_problems(previous: dict[str, Any], current: dict[str, Any]) -> list[str]:
    """Keep the default compatibility gate for every other contract pair."""
    if (fingerprint(previous), fingerprint(current)) in (SCORING_CUTOVER, NAMING_CUTOVER):
        return []
    return compatible(previous, current)


def compatible(previous: dict[str, Any], current: dict[str, Any]) -> list[str]:
    """Require existing operations and types to keep their shape, allowing new optional properties."""
    problems: list[str] = []
    cutover = _SEMANTIC not in previous and current.get(_SEMANTIC) == "semantic-v1"
    if _SEMANTIC in previous and previous[_SEMANTIC] != current.get(_SEMANTIC):
        problems.append(f"{_SEMANTIC} changed")

    def compare(old: object, new: object, path: str) -> None:
        if isinstance(old, list) and isinstance(new, list) and len(old) == len(new):
            for index, (before, after) in enumerate(zip(old, new, strict=True)):
                compare(before, after, f"{path}/{index}")
        elif isinstance(old, dict) and isinstance(new, dict):
            _compare_object(old, new, path, problems, compare)
        elif old != new and not (cutover and _approved_sid_change(path, old, new)):
            problems.append(f"{path} changed")

    compare(previous["paths"], current["paths"], "paths")
    compare(previous["components"], current["components"], "components")
    return problems


def _approved_sid_change(path: str, old: object, new: object) -> bool:
    """Allow the approved pattern substitutions in public response components only."""
    return (
        path.startswith("components/schemas/")
        and path.endswith("/pattern")
        and isinstance(old, str)
        and old in _SID_CUTOVER
        and _SID_CUTOVER[old] == new
    )


def _compare_object(
    old: dict[str, Any],
    new: dict[str, Any],
    path: str,
    problems: list[str],
    recurse: Callable[[object, object, str], None],
) -> None:
    """Compare existing keys and report constraints added to an existing schema."""
    for name, value in old.items():
        if not path.endswith("/properties") and name in {
            "description",
            "title",
            "summary",
            "examples",
            "example",
            "tags",
        }:
            continue
        if name not in new:
            problems.append(f"{path}/{name} removed")
        else:
            recurse(value, new[name], f"{path}/{name}")
    # New constraints on an existing field or operation may reject an established client.
    for name in new.keys() - old.keys():
        if name in {
            "required",
            "minLength",
            "maxLength",
            "minimum",
            "maximum",
            "pattern",
            "enum",
            "additionalProperties",
        }:
            problems.append(f"{path} gained {name}")


def check() -> int:
    """Compare the working reference with the actual routes, then check the trunk compatibility baseline."""
    module = "personascore.general.backend.api.public_schema"
    if env.run(["uv", "run", "python", "-m", module, "--check"]):
        return 1
    root = env.REPO_ROOT
    ref = subprocess.check_output(["git", "merge-base", "HEAD", "origin/main"], cwd=root, text=True).strip()
    head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root, text=True).strip()
    # On an already-pushed main commit CI compares with its parent. Local edits still compare with HEAD.
    clean = subprocess.run(["git", "diff", "--quiet", "HEAD", "--", str(CONTRACT)], cwd=root, check=False).returncode == 0
    if ref == head and clean:
        # Read the actual commit header so a shallow checkout cannot masquerade as a new root.
        header = subprocess.check_output(["git", "cat-file", "commit", head], cwd=root).split(b"\n\n", 1)[0]
        if not any(line.startswith(b"parent ") for line in header.splitlines()):
            problems = root_problems(
                json.loads((root / CONTRACT).read_text()), "6ac0b31637b129aca624830f73f72817288c94edcac35159844f0f45392485df"
            )
            for problem in problems:
                typer.echo(problem)
            return int(bool(problems))
        ref = head + "^"
    # The first release has no contract on trunk. A failed Git invocation must still fail the gate.
    tracked = subprocess.check_output(["git", "ls-tree", "--name-only", ref, "--", str(CONTRACT)], cwd=root, text=True)
    if not tracked.strip():
        return 0
    previous = json.loads(subprocess.check_output(["git", "show", f"{ref}:{CONTRACT}"], cwd=root, text=True))
    problems = release_problems(previous, json.loads((root / CONTRACT).read_text()))
    for problem in problems:
        typer.echo(problem)
    return int(bool(problems))
