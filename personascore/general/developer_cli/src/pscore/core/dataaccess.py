"""The data-access rule: only repository modules access database drivers (AGENTS.md).

App code reaches the database through the store and its repositories, using domain operations instead of driver calls
or a raw `db` handle. This check reads every backend Python file under `personascore/` and counts the places that
break the rule:

- importing a storage driver (`pymongo`, `motor`, `psycopg`, or `sqlite3`);
- reading a `.db` attribute (`store.db["runs"]`, `self.db`);
- subscripting a bare name `db` (`db["runs"]`);
- calling `get_db()`.

Repository modules (`REPOSITORY_MODULES`), tests, test helpers and `conftest.py` may do all of these.

Code written before the rule is listed in the root pyproject.toml under `[tool.pscore.data-access.legacy]`,
as `"<path>" = <count>`. The list is a ratchet: a listed file may not gain a violation, and when it loses
one its count must be lowered (to zero means: remove the line), so the list only ever shrinks.
"""

from __future__ import annotations

import ast
import tomllib
from dataclasses import dataclass
from pathlib import Path

# Paths relative to the repository root. A path ending in "/" covers the whole folder.
REPOSITORY_MODULES = (
    # The store, plus infrastructure that owns its own collection and needs Mongo-specific operations (the leases'
    # atomic find_one_and_update, the event log and its change-stream hub), count as repositories
    # (AGENTS.md: infrastructure of that kind "is a repository too").
    "personascore/general/backend/store/",
    "personascore/general/backend/work/leases.py",
    "personascore/general/backend/events/log.py",
    "personascore/general/backend/events/hub.py",
)
# motor, the older async driver, is listed too so it cannot slip in as a way around the pymongo ban.
DRIVER_PACKAGES = ("pymongo", "motor", "psycopg", "sqlite3")
# The rule is about backend Python: frontend folders hold no Python, and the developer CLI is its own project.
SKIP_DIRS = frozenset({"node_modules", ".venv", "__pycache__", "dist", "frontend", "developer_cli"})


@dataclass(frozen=True)
class Violation:
    """One place where app code reaches a database directly."""

    path: str
    line: int
    what: str

    def __str__(self) -> str:
        return f"{self.path}:{self.line}: {self.what}"


@dataclass(frozen=True)
class Problem:
    """One way the tree disagrees with the rule or with the legacy list."""

    message: str

    def __str__(self) -> str:
        return self.message


def _exempt(rel: str) -> bool:
    """Whether a file may access the database directly.

    Repository modules may, and so may tests and their helpers, which set up and inspect databases.
    """
    name = rel.rsplit("/", 1)[-1]
    if name == "conftest.py" or name.endswith(("_test.py", "_testing.py")):
        return True
    # A trailing "/" marks a folder entry (prefix match); anything else must match the file exactly.
    return any(rel.startswith(m) if m.endswith("/") else rel == m for m in REPOSITORY_MODULES)


def _driver(module: str | None) -> bool:
    """Whether a dotted module name is (inside) one of the database driver packages."""
    return module is not None and module.split(".")[0] in DRIVER_PACKAGES


def violations_in(source: str, rel: str) -> list[Violation]:
    """The direct-database accesses in one file's source. A file that does not parse has none to report."""
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return []
    found: list[Violation] = []
    # A syntactic check: it cannot know what a `.db` really is, so any `.db` attribute counts. That is deliberately
    # strict; the legacy list absorbs the existing cases.
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found += [Violation(rel, node.lineno, f"imports {a.name}") for a in node.names if _driver(a.name)]
        elif isinstance(node, ast.ImportFrom) and _driver(node.module):
            found.append(Violation(rel, node.lineno, f"imports from {node.module}"))
        elif isinstance(node, ast.Attribute) and node.attr == "db":
            found.append(Violation(rel, node.lineno, "uses a raw .db handle"))
        elif isinstance(node, ast.Subscript) and isinstance(node.value, ast.Name) and node.value.id == "db":
            found.append(Violation(rel, node.lineno, "indexes a raw db handle"))
        elif isinstance(node, ast.Call):
            func = node.func
            # `get_db()` and `something.get_db()` both count.
            name = func.id if isinstance(func, ast.Name) else func.attr if isinstance(func, ast.Attribute) else ""
            if name == "get_db":
                found.append(Violation(rel, node.lineno, "calls get_db()"))
    # ast.walk is breadth-first, so sort to report in source order.
    return sorted(found, key=lambda v: v.line)


def _python_files(app: Path) -> list[Path]:
    """Every Python file under `app`, skipping SKIP_DIRS, in a stable sorted order."""
    found: list[Path] = []
    stack = [app]
    while stack:
        folder = stack.pop()
        for entry in sorted(folder.iterdir()):
            if entry.is_dir():
                if entry.name not in SKIP_DIRS:
                    stack.append(entry)
            elif entry.suffix == ".py":
                found.append(entry)
    return found


def scan(root: Path) -> dict[str, list[Violation]]:
    """Violations per file (repository-relative path) in the app under `root`/personascore. Clean files are left out."""
    result: dict[str, list[Violation]] = {}
    for path in _python_files(root / "personascore"):
        rel = path.relative_to(root).as_posix()
        if _exempt(rel):
            continue
        found = violations_in(path.read_text(encoding="utf-8"), rel)
        if found:
            result[rel] = found
    return result


def legacy(root: Path) -> dict[str, int]:
    """The `[tool.pscore.data-access.legacy]` table of the root pyproject.toml: path -> allowed count."""
    config = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))
    table = config.get("tool", {}).get("pscore", {}).get("data-access", {}).get("legacy", {})
    return {str(path): int(count) for path, count in table.items()}


def problems(root: Path) -> list[Problem]:
    """Every disagreement between the tree under `root` and the rule plus its legacy list."""
    found = scan(root)
    allowed = legacy(root)
    out: list[Problem] = []
    for rel, items in sorted(found.items()):
        # Files not on the legacy list are held to zero, so the rule applies in full to new code.
        limit = allowed.get(rel, 0)
        if len(items) > limit:
            where = "; ".join(f"line {v.line}: {v.what}" for v in items)
            out.append(
                Problem(
                    f"{rel}: {len(items)} direct database access(es), {limit} allowed ({where}). Go through the "
                    "store or a repository instead (AGENTS.md)"
                )
            )
    # Counts that went down must be lowered in pyproject.toml too, so the list only ever shrinks.
    for rel, limit in sorted(allowed.items()):
        have = len(found.get(rel, []))
        if have < limit:
            fix = f'set "{rel}" = {have}' if have else f'remove the "{rel}" line'
            out.append(
                Problem(
                    f"{rel}: down to {have} direct database access(es) from {limit}; {fix} in "
                    "[tool.pscore.data-access.legacy] of pyproject.toml so the count cannot grow back"
                )
            )
    return out
