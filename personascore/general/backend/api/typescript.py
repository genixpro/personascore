# pyright: strict
"""Writes the web app's TypeScript types from the API's OpenAPI spec.

    pscore generate api-types      (runs python -m personascore.general.backend.api.typescript)

The output, personascore/general/frontend/backend_api/schema.gen.ts, is committed. typescript_test.py fails when it
no longer matches the spec, so a change to schemas.py cannot ship without the frontend seeing it.

A small generator of our own: the off-the-shelf ones (openapi-typescript, hey-api) are built on
the TypeScript 5 compiler API, which TypeScript 7 (used by the frontend) no longer provides. The
spec uses a small subset of JSON Schema, and anything outside it fails loudly here.
"""

from __future__ import annotations

import json
import re
import sys
from typing import Any, cast

from personascore.general.backend.config import REPO_ROOT

OUTPUT = REPO_ROOT / "personascore" / "general" / "frontend" / "backend_api" / "schema.gen.ts"
HEADER = """\
/**
 * Generated from the API's OpenAPI spec by personascore/general/backend/api/typescript.py. Do not edit.
 * Regenerate with `pscore generate api-types` after changing personascore/general/backend/api/schemas.py.
 */
"""
# FastAPI's own shapes and multipart bodies: not part of what the app reads.
SKIP = re.compile(r"^(Body_|HTTPValidationError$|ValidationError$)")
# A name we can write bare in TypeScript. Anything else (a generic like `Page[Project]`, a dotted property) is refused
# rather than quoted, so an odd name shows up as an error here instead of as an awkward type in the frontend.
IDENT = re.compile(r"^[A-Za-z_$][A-Za-z0-9_$]*$")


def _ref_name(ref: str) -> str:
    """The type name a `$ref` points at (`#/components/schemas/DealOut` -> `DealOut`)."""
    name = ref.rsplit("/", 1)[-1]
    # FastAPI tells two models of one name apart by prefixing each with its module's path, which would rename a type
    # the web app already uses. The fix is to give the newer model a name of its own.
    if "__" in name:
        raise ValueError(f"two API models share a name ({name.rsplit('__', 1)[-1]!r}); rename one of them")
    if not IDENT.match(name):
        raise ValueError(f"schema name {name!r} is not a TypeScript identifier")
    return name


def _literal(v: object) -> str:
    """A JSON value as a TypeScript literal type."""
    # bool first: in Python a bool is also an int, and repr(True) would give "True", which is not TypeScript.
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return repr(v)
    if isinstance(v, str):
        # Escape backslashes before quotes, or the backslash added for a quote would itself be doubled.
        return '"' + v.replace("\\", "\\\\").replace('"', '\\"') + '"'
    if v is None:
        return "null"
    raise ValueError(f"cannot write {v!r} as a TypeScript literal")


def _union(parts: list[str]) -> str:
    """Join types with " | ", dropping repeats but keeping first-seen order so the output is stable."""
    seen: list[str] = []
    for p in parts:
        if p not in seen:
            seen.append(p)
    return " | ".join(seen)


def ts_type(schema: dict[str, Any]) -> str:
    """The TypeScript type for one JSON Schema node."""
    combined = _combined_type(schema)
    if combined is not None:
        return combined
    kind = schema.get("type")
    # JSON Schema allows "type": ["string", "null"]; treat it as the union of each type.
    if isinstance(kind, list):
        return _union([ts_type({**schema, "type": k}) for k in cast("list[str]", kind)])
    simple = {"string": "string", "integer": "number", "number": "number", "boolean": "boolean", "null": "null"}
    if kind in simple:
        return simple[kind]
    if kind == "array":
        item = ts_type(schema.get("items", {}))
        # Parenthesise a union item: `A | B[]` would mean "A, or an array of B".
        return f"({item})[]" if " | " in item else f"{item}[]"
    if kind == "object" or "properties" in schema or "additionalProperties" in schema:
        return _object_type(schema)
    # Only annotations and no type at all is how Pydantic writes `Any`.
    if not schema or set(schema) <= {"title", "description", "default"}:
        return "unknown"  # Any
    raise ValueError(f"unsupported schema: {schema!r}")


def _combined_type(schema: dict[str, Any]) -> str | None:
    """The type of a node made from other types (a ref, a constant, an enum, a union), or None if it is not one."""
    if "$ref" in schema:
        return _ref_name(schema["$ref"])
    if "const" in schema:
        return _literal(schema["const"])
    if "enum" in schema:
        return _union([_literal(v) for v in schema["enum"]])
    for key in ("anyOf", "oneOf"):
        if key in schema:
            return _union([ts_type(s) for s in schema[key]])
    # A one-item allOf (a form some schema writers use to wrap a $ref) means the same as its item.
    if "allOf" in schema and len(schema["allOf"]) == 1:
        return ts_type(schema["allOf"][0])
    return None


def _object_type(schema: dict[str, Any]) -> str:
    """An anonymous object: a string-keyed record. Only named models become interfaces."""
    # An anonymous object with fields would have no name to import.
    if "properties" in schema:
        raise ValueError("inline objects with properties are not supported: give the model a name")
    extra = schema.get("additionalProperties")
    value = ts_type(cast("dict[str, Any]", extra)) if isinstance(extra, dict) else "unknown"
    return f"Record<string, {value}>"


def _doc(text: str | None, indent: str) -> list[str]:
    """A schema description as a JSDoc comment, so model docstrings show up in the editor on the frontend."""
    if not text:
        return []
    # A "*/" in the text (a glob such as reports/*/q1.pdf) would close the comment early and break the file; "*\/"
    # reads the same in an editor's tooltip and cannot end a comment.
    lines = text.strip().replace("*/", "*\\/").splitlines()
    if len(lines) == 1:
        return [f"{indent}/** {lines[0].strip()} */"]
    return [f"{indent}/**", *[f"{indent} * {ln.strip()}".rstrip() for ln in lines], f"{indent} */"]


def ts_declaration(name: str, schema: dict[str, Any]) -> str:
    """One exported declaration: an interface for an object model, a type alias for anything else (enums, unions)."""
    out = _doc(schema.get("description"), "")
    props = schema.get("properties")
    if schema.get("type") == "object" and props is not None:
        required = set(schema.get("required", []))
        out.append(f"export interface {name} {{")
        for prop, sub in props.items():
            if not IDENT.match(prop):
                raise ValueError(f"{name}.{prop} is not a TypeScript identifier")
            out += _doc(sub.get("description"), "  ")
            # Response models list every field as required (schemas.Out), so `?` only appears on request bodies.
            optional = "" if prop in required else "?"
            out.append(f"  {prop}{optional}: {ts_type(sub)};")
        out.append("}")
    else:
        out.append(f"export type {name} = {ts_type(schema)};")
    return "\n".join(out)


def _folded(schemas: dict[str, Any]) -> dict[str, Any]:
    """The schemas with each `X-Input` and `X-Output` pair that are one shape written once, as `X`.

    Pydantic gives a model that holds itself (a group of fields holding fields) two names, one as it is read and
    one as it is written, even when nothing but the name differs. A pair that really differs is left alone, and
    its name is then refused as not a TypeScript identifier, which is the loud failure we want for it.
    """
    text = json.dumps(schemas)
    for name in sorted(n.removesuffix("-Input") for n in schemas if n.endswith("-Input")):
        pair = (f"{name}-Input", f"{name}-Output")
        if pair[1] not in schemas or name in schemas:
            continue
        # Compared with their references to themselves renamed, since those are all that tell the two apart.
        ref = "#/components/schemas/"
        read, written = (
            json.dumps(schemas[n]).replace(f"{ref}{pair[0]}", ref + name).replace(f"{ref}{pair[1]}", ref + name)
            for n in pair
        )
        if read != written:
            continue
        renamed = json.loads(text.replace(f'{ref}{pair[0]}"', f'{ref}{name}"').replace(f'{ref}{pair[1]}"', f'{ref}{name}"'))
        renamed[name] = renamed.pop(pair[0])
        del renamed[pair[1]]
        text = json.dumps(renamed)
    return cast("dict[str, Any]", json.loads(text))


def render(spec: dict[str, Any]) -> str:
    """The whole generated file for an OpenAPI spec: every component schema, in name order for stable diffs."""
    schemas = _folded(spec.get("components", {}).get("schemas", {}))
    names = [n for n in sorted(schemas) if not SKIP.match(n)]
    # A declaration is written under the schema's own name, so one that is not an identifier is refused here too,
    # whether or not anything refers to it.
    blocks = [ts_declaration(_ref_name(n), schemas[n]) for n in names]
    return HEADER + "\n" + "\n\n".join(blocks) + "\n"


def current() -> str:
    """The file as the current code would generate it (typescript_test.py compares it with the committed one)."""
    # Imported here, so importing this module alone doesn't load the whole app.
    from personascore.general.backend.api.app import create_app  # noqa: PLC0415  # see above

    return render(create_app().openapi())


def main() -> None:
    """Write the generated file, leaving it untouched (same mtime) when it is already up to date."""
    text = current()
    if OUTPUT.exists() and OUTPUT.read_text() == text:
        print(f"{OUTPUT.relative_to(REPO_ROOT)} is up to date")  # noqa: T201  # this is a command's output
        return
    OUTPUT.write_text(text)
    print(f"wrote {OUTPUT.relative_to(REPO_ROOT)}", file=sys.stderr)  # noqa: T201  # this is a command's output


if __name__ == "__main__":
    main()
