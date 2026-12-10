"""The repository rules `pscore lint` enforces itself, where no off-the-shelf linter knows them.

Three rules, each a pure function from the repository's files to a list of findings:

- architecture layers: a file may import its own layer or any below it, never above, and peers in an
  `independent` layer may not import each other (pyproject.toml, `[[tool.pscore.boundaries.layer]]`);
- test layout: tests sit beside the code they test, named `<name>_test.<ext>`;
- test tags: every web test declares exactly one level tag from test-tags.toml in its header (pytest enforces
  the same for Python tests when it collects them, in personascore/conftest.py).
"""

from __future__ import annotations

import ast
import re
import tomllib
from dataclasses import dataclass
from pathlib import Path

SOURCE_SUFFIXES = {".py", ".ts", ".tsx"}
# Folders that hold no app source: dependencies, caches, and the CLI (its own project with its own rules).
SKIP_DIRS = {"node_modules", "__pycache__", ".venv", "developer_cli", "dist"}
# `from "@/x/y"`, `import("@/x/y")` and `import "@/x/y.css"`: every way the web app names another file by alias.
TS_IMPORT = re.compile(r"""(?:from\s+|import\s*\(\s*|import\s+)["']@/([^"']+)["']""")
TS_TAG = re.compile(r"^//\s*@module-tag\s+(\S+)\s*$", re.MULTILINE)


@dataclass(frozen=True)
class Layer:
    """One architecture layer: its place in the stack (0 is the bottom) and the paths that belong to it."""

    index: int
    name: str
    paths: tuple[str, ...]
    independent: bool


@dataclass(frozen=True)
class Finding:
    """One broken rule: the file, and what is wrong in words a developer can act on."""

    path: str
    message: str

    def __str__(self) -> str:
        return f"{self.path}: {self.message}"


def load_layers(pyproject: Path) -> list[Layer]:
    """The layers declared in pyproject.toml, bottom first."""
    config = tomllib.loads(pyproject.read_text(encoding="utf-8"))
    declared = config.get("tool", {}).get("pscore", {}).get("boundaries", {}).get("layer", [])
    return [
        Layer(index=i, name=layer["name"], paths=tuple(layer["paths"]), independent=bool(layer.get("independent")))
        for i, layer in enumerate(declared)
    ]


def _stem(path: str) -> str:
    """A path without its source suffix, so `a/b.py` and the module path `a/b` compare equal."""
    for suffix in (".tsx", ".ts", ".py", ".css"):
        if path.endswith(suffix):
            return path[: -len(suffix)]
    return path


def layer_of(path: str, layers: list[Layer]) -> tuple[Layer, str] | None:
    """The layer a file or module path belongs to and the declared path that placed it: the longest match wins."""
    target = _stem(path)
    best: tuple[int, Layer, str] | None = None
    for layer in layers:
        for declared in layer.paths:
            stem = _stem(declared)
            # A declared path places itself and everything under it; "a/b" must not place "a/bc".
            if (target == stem or target.startswith(stem + "/")) and (best is None or len(stem) > best[0]):
                best = (len(stem), layer, declared)
    return (best[1], best[2]) if best else None


def is_test(path: Path) -> bool:
    """Whether a file is a test or a test helper, which the layer rule exempts."""
    stem = path.name.split(".")[0]
    return stem.endswith(("_test", "_testing")) or stem == "conftest" or ".examples." in path.name


def source_files(package: Path) -> list[Path]:
    """Every Python and TypeScript file of the app, tests included, in a stable order."""
    return sorted(
        p
        for p in package.rglob("*")
        if p.suffix in SOURCE_SUFFIXES and p.is_file() and not SKIP_DIRS.intersection(p.relative_to(package).parts)
    )


def imports_of(path: Path, package_name: str) -> list[str]:
    """The app-internal files a source file imports, as repository-relative module paths (`personascore/x/y`)."""
    text = path.read_text(encoding="utf-8")
    if path.suffix == ".py":
        found: list[str] = []
        for node in ast.walk(ast.parse(text)):
            names = (
                [node.module]
                if isinstance(node, ast.ImportFrom) and node.module
                else [alias.name for alias in node.names]
                if isinstance(node, ast.Import)
                else []
            )
            found += [n.replace(".", "/") for n in names if n == package_name or n.startswith(package_name + ".")]
        return found
    # The web app's alias `@` is the package folder (tsconfig.json), so `@/x/y` is `personascore/x/y`.
    return [f"{package_name}/{m.group(1)}" for m in TS_IMPORT.finditer(text)]


def _module(path: str) -> str:
    """The top-level module a path sits in (`personascore/personas/...` -> `personascore/personas`)."""
    return "/".join(path.split("/")[:2])


def check_boundaries(repo: Path, package: Path, layers: list[Layer]) -> list[Finding]:
    """Every import that reaches up the stack, or across to a peer in an independent layer."""
    findings: list[Finding] = []
    for path in source_files(package):
        rel = path.relative_to(repo).as_posix()
        placed = layer_of(rel, layers)
        if is_test(path) or placed is None:
            continue
        layer, _ = placed
        for target in imports_of(path, package.name):
            hit = layer_of(target, layers)
            if hit is None:
                continue
            target_layer, _ = hit
            if target_layer.index > layer.index:
                findings.append(
                    Finding(rel, f"layer '{layer.name}' may not import {target} (layer '{target_layer.name}', above it)")
                )
            elif target_layer.index == layer.index and layer.independent and _module(target) != _module(rel):
                findings.append(
                    Finding(rel, f"{_module(rel)} and {_module(target)} are independent peers in layer '{layer.name}'")
                )
    return findings


def check_test_layout(repo: Path, package: Path) -> list[Finding]:
    """Tests that are not `<name>_test.<ext>` beside their code: `tests/` folders, `test_*.py`, `*.test.ts`."""
    findings: list[Finding] = []
    for path in source_files(package):
        rel = path.relative_to(repo).as_posix()
        if "tests" in path.relative_to(package).parts[:-1]:
            findings.append(Finding(rel, "tests live beside the code they test, not in a tests/ folder"))
        elif path.suffix == ".py" and path.name.startswith("test_"):
            findings.append(Finding(rel, f"name it {path.name.removeprefix('test_').removesuffix('.py')}_test.py"))
        elif re.search(r"\.(test|spec)\.tsx?$", path.name):
            findings.append(Finding(rel, f"name it {path.name.split('.')[0]}_test{path.suffix}"))
    return findings


def level_tags(registry: Path) -> set[str]:
    """The tags of the `level` dimension in test-tags.toml: every test carries exactly one."""
    tags = tomllib.loads(registry.read_text(encoding="utf-8"))["tags"]
    return {name for name, spec in tags.items() if spec["dimension"] == "level"}


def check_web_test_tags(repo: Path, package: Path, registry: Path) -> list[Finding]:
    """Web tests whose header does not declare exactly one level tag, or declares a tag the registry lacks."""
    known = set(tomllib.loads(registry.read_text(encoding="utf-8"))["tags"])
    levels = level_tags(registry)
    findings: list[Finding] = []
    for path in source_files(package):
        if path.suffix not in {".ts", ".tsx"} or not path.name.split(".")[0].endswith("_test"):
            continue
        rel = path.relative_to(repo).as_posix()
        tags = TS_TAG.findall(path.read_text(encoding="utf-8"))
        unknown = sorted(set(tags) - known)
        if unknown:
            findings.append(Finding(rel, f"unknown test tag(s) {', '.join(unknown)} (test-tags.toml)"))
        declared = sorted(set(tags) & levels)
        if len(declared) != 1:
            got = ", ".join(declared) or "none"
            findings.append(Finding(rel, f"needs exactly one `// @module-tag <level>` header line, has {got}"))
    return findings
