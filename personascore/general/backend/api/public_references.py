# pyright: strict
"""Present v1 resource identifiers using the typed fields of its response contract."""

from typing import Any

from pydantic import JsonValue

from personascore.general.backend.store import Store
from personascore.general.backend.store.references import reference
from personascore.general.backend.store.sids import STORAGE_ID_KINDS, storage_id_kind
from personascore.general.backend.tenancy.references import PATH_KINDS
from personascore.ontology.backend.scope import ProjectScope, WorkspaceScope
from personascore.ontology.backend.sids import SidKind

_PATTERN_KINDS = {f"^{prefix}_[A-Za-z0-9_-]+$": kind for prefix, kind in STORAGE_ID_KINDS.items()}


def schema_kind(schema: dict[str, Any]) -> SidKind | None:
    """Identify fields explicitly declared as resource IDs."""
    return _PATTERN_KINDS.get(schema.get("pattern", ""))


def schema_options(schema: dict[str, Any], definitions: dict[str, Any]) -> list[dict[str, Any]]:
    """Resolve nullable fields and Pydantic's local model definitions."""
    if ref := schema.get("$ref"):
        return schema_options(definitions[ref.rsplit("/", 1)[-1]], definitions)
    if options := schema.get("anyOf") or schema.get("oneOf"):
        return [item for option in options for item in schema_options(option, definitions)]
    return [schema]


async def present(
    store: Store,
    scope: WorkspaceScope | ProjectScope,
    schema: dict[str, Any],
    data: JsonValue,
) -> JsonValue:
    """Project declared resource IDs without interpreting free text or opaque tokens."""
    definitions = schema.get("$defs", {})
    names: dict[tuple[SidKind, str], str] = {}

    async def visit(spec: dict[str, Any], value: JsonValue) -> JsonValue:
        for option in schema_options(spec, definitions):
            if isinstance(value, str) and (kind := schema_kind(option)):
                if (kind, value) not in names:
                    names[kind, value] = await reference(store, scope, kind, value)
                return names[kind, value]
            # Keep the field schema as we walk through collections and nested objects.
            if isinstance(value, list) and "items" in option:
                return [await visit(option["items"], item) for item in value]
            if isinstance(value, dict) and "properties" in option:
                props = option["properties"]
                return {key: await visit(props.get(key, {}), item) for key, item in value.items()}
        return value

    named = await visit(schema, data)
    if isinstance(named, dict) and isinstance(cursor := named.get("next_cursor"), str) and (kind := storage_id_kind(cursor)):
        named["next_cursor"] = names.get((kind, cursor)) or await reference(store, scope, kind, cursor)
    return named


def describe(spec: dict[str, Any]) -> None:
    """Advertise the new response references and the expected path argument kinds."""
    spec["x-personascore-identifiers"] = "semantic-v1"
    for operations in spec["paths"].values():
        for operation in operations.values():
            for param in operation.get("parameters", []):
                if param["in"] == "path" and (kind := PATH_KINDS.get(param["name"])):
                    param["schema"]["description"] = (
                        f"{kind.capitalize()} slug."
                        if kind in {SidKind.workspace, SidKind.project}
                        else f"Project-scoped {kind} SID."
                    )
                    param["schema"]["examples"] = [
                        f"example-{kind}" if kind in {SidKind.workspace, SidKind.project} else f"{kind}:example"
                    ]
    for definition in spec["components"]["schemas"].values():
        describe_fields(definition)


def describe_fields(value: JsonValue, *, allow_legacy: bool = False) -> None:
    """Describe resource references, optionally retaining the original ID format for input."""
    if isinstance(value, dict):
        pattern = value.get("pattern")
        if isinstance(pattern, str) and (kind := _PATTERN_KINDS.get(pattern)):
            # Only a stored revision ID requires the version suffix.
            slug = "[a-z0-9]+(?:-[a-z0-9]+)*"
            if kind in {SidKind.workspace, SidKind.project}:
                semantic = slug
            else:
                version = r"@[1-9][0-9]*" if pattern.startswith("^card_") else ""
                semantic = f"{kind}:{slug}{version}"
            value["pattern"] = f"^(?:{pattern[1:-1]}|{semantic})$" if allow_legacy else f"^{semantic}$"
        # Inline model definitions and list items can also contain storage IDs.
        for item in value.values():
            describe_fields(item, allow_legacy=allow_legacy)
    elif isinstance(value, list):
        for item in value:
            describe_fields(item, allow_legacy=allow_legacy)
