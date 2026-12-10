"""The model documentation rule: every Pydantic model documents itself (AGENTS.md).

AGENTS.md asks for a docstring on every model class and a `Field(description=...)` on every field, because
the models are the contract between the store, the API, the web app's generated types and the LLM's
structured outputs, and their descriptions flow into all of them. ruff's `D` rules cover docstrings on
modules and functions; nothing else checks models, so this does.

A model is a class that derives, directly or through other app classes, from `BaseModel`,
`RootModel` or `BaseSettings`. Classes are matched by name across the app, which is enough here
because model names are unique. A field is an annotated assignment in the class body; it counts as
described when it is assigned `Field(..., description=...)` or annotated `Annotated[..., Field(description=...)]`.
`ClassVar`s, private names and `model_config` are not fields.

Findings go through the ratchet (`ratchet.py`) as check `model-docs`.
"""

from __future__ import annotations

import ast
from pathlib import Path

from pscore.core.ratchet import Finding

CHECK = "model-docs"
MODEL_ROOTS = frozenset({"BaseModel", "RootModel", "BaseSettings"})
# Models live in backend Python; frontend folders hold none, and the developer CLI is its own project.
SKIP_DIRS = frozenset({"node_modules", ".venv", "__pycache__", "dist", "frontend", "developer_cli"})


def _base_names(node: ast.ClassDef) -> list[str]:
    """A class's base names, last part only: `pydantic.BaseModel` and `RootModel[int]` give their last name."""
    names: list[str] = []
    for base in node.bases:
        target = base.value if isinstance(base, ast.Subscript) else base
        if isinstance(target, ast.Name):
            names.append(target.id)
        elif isinstance(target, ast.Attribute):
            names.append(target.attr)
    return names


def _is_field_call(node: ast.expr | None) -> bool:
    """Whether an expression is a call to `Field(...)` or `pydantic.Field(...)`."""
    if not isinstance(node, ast.Call):
        return False
    func = node.func
    name = func.id if isinstance(func, ast.Name) else func.attr if isinstance(func, ast.Attribute) else ""
    return name == "Field"


def _has_description(node: ast.expr | None) -> bool:
    """Whether a call passes `description=` as a keyword; a positional or missing description does not count."""
    return isinstance(node, ast.Call) and any(k.arg == "description" for k in node.keywords)


def _annotated_field(annotation: ast.expr) -> ast.expr | None:
    """The `Field(...)` inside `Annotated[T, Field(...)]`, if there is one."""
    if not isinstance(annotation, ast.Subscript):
        return None
    head = annotation.value
    name = head.id if isinstance(head, ast.Name) else head.attr if isinstance(head, ast.Attribute) else ""
    if name != "Annotated" or not isinstance(annotation.slice, ast.Tuple):
        return None
    # The first element is the type; Field(...) is one of the metadata elements after it.
    return next((e for e in annotation.slice.elts[1:] if _is_field_call(e)), None)


def _is_classvar(annotation: ast.expr) -> bool:
    """Whether an annotation is `ClassVar` or `ClassVar[...]` (Pydantic does not treat these as fields)."""
    head = annotation.value if isinstance(annotation, ast.Subscript) else annotation
    return (isinstance(head, ast.Name) and head.id == "ClassVar") or (
        isinstance(head, ast.Attribute) and head.attr == "ClassVar"
    )


def _app_files(root: Path) -> list[Path]:
    """Every non-test Python file of the app, sorted. Tests define throwaway models that need no docs."""
    found: list[Path] = []
    stack = [root / "personascore"]
    while stack:
        folder = stack.pop()
        for entry in sorted(folder.iterdir()):
            if entry.is_dir():
                if entry.name not in SKIP_DIRS:
                    stack.append(entry)
            elif (
                entry.suffix == ".py"
                and not entry.name.endswith(("_test.py", "_testing.py"))
                and entry.name != "conftest.py"
            ):
                found.append(entry)
    return found


def model_names(trees: list[ast.Module]) -> set[str]:
    """Every class name that derives from a Pydantic root, directly or through other classes in `trees`."""
    bases: dict[str, list[str]] = {}
    for tree in trees:
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef):
                # Keyed by bare class name across all files (module docstring: model names are unique), so a model can
                # derive from a model defined in another module without resolving imports.
                bases.setdefault(node.name, []).extend(_base_names(node))
    models: set[str] = set()
    changed = True
    # Repeat until nothing changes: a class becomes a model once any parent is a root or a known model, however
    # deep the chain and in whatever order the classes were seen.
    while changed:
        changed = False
        for name, parents in bases.items():
            if name not in models and any(p in MODEL_ROOTS or p in models for p in parents):
                models.add(name)
                changed = True
    return models


def findings_in(tree: ast.Module, rel: str, models: set[str]) -> list[Finding]:
    """Undocumented models and undescribed fields in one parsed file."""
    out: list[Finding] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.ClassDef) or node.name not in models:
            continue
        if ast.get_docstring(node) is None:
            out.append(Finding(CHECK, rel, node.lineno, "model-docstring", f"model {node.name} has no docstring"))
        for item in node.body:
            # Only annotated names in the class body are fields; methods, nested classes and plain assignments are not.
            if not isinstance(item, ast.AnnAssign) or not isinstance(item.target, ast.Name):
                continue
            name = item.target.id
            if name.startswith("_") or name == "model_config" or _is_classvar(item.annotation):
                continue
            # Either form documents the field: `x: int = Field(description=...)` or `x: Annotated[int,
            # Field(description=...)]`.
            field = item.value if _is_field_call(item.value) else _annotated_field(item.annotation)
            if not _has_description(field):
                out.append(
                    Finding(
                        CHECK,
                        rel,
                        item.lineno,
                        "field-description",
                        f"{node.name}.{name} has no Field(description=...)",
                    )
                )
    return out


def scan(root: Path) -> list[Finding]:
    """Every model-documentation finding in the app under `root`/personascore."""
    parsed: list[tuple[str, ast.Module]] = []
    for path in _app_files(root):
        try:
            parsed.append((path.relative_to(root).as_posix(), ast.parse(path.read_text(encoding="utf-8"))))
        # Skipped, not reported: ruff reports syntax errors, and one broken file must not hide every other finding.
        except SyntaxError:
            continue
    # Models are found across every file first, so a subclass in one file of a model in another is still recognised.
    models = model_names([tree for _, tree in parsed])
    found: list[Finding] = []
    for rel, tree in parsed:
        found.extend(findings_in(tree, rel, models))
    return found
