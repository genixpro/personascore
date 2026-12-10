"""The web app's generated TypeScript types match the API (see personascore.general.backend.api.typescript)."""

from __future__ import annotations

import pytest

from personascore.general.backend.api.typescript import OUTPUT, current, render, ts_declaration, ts_type

# Tests here are at different levels, so each carries its own level (test-tags.toml).
# The first builds the real app's OpenAPI schema and compares it with the committed file, so it is a
# component sync test; the rest feed the converter hand-written shapes.


@pytest.mark.component
@pytest.mark.sync
def test_the_committed_typescript_types_match_the_api():
    assert OUTPUT.read_text() == current(), (
        "personascore/general/frontend/backend_api/schema.gen.ts is out of date. Run `pscore generate api-types` and commit it."
    )


@pytest.mark.unit
def test_schema_shapes_map_to_typescript():
    assert ts_type({"$ref": "#/components/schemas/RunOut"}) == "RunOut"
    assert ts_type({"anyOf": [{"type": "string"}, {"type": "null"}]}) == "string | null"
    assert ts_type({"type": "string", "enum": ["a", 'b"c']}) == '"a" | "b\\"c"'
    assert ts_type({"const": 3}) == "3"
    assert ts_type({"type": "array", "items": {"anyOf": [{"type": "integer"}, {"type": "null"}]}}) == "(number | null)[]"
    assert ts_type({"type": "object", "additionalProperties": {"type": "integer"}}) == "Record<string, number>"
    assert ts_type({"type": "object"}) == "Record<string, unknown>"
    assert ts_type({}) == "unknown"


@pytest.mark.unit
def test_declarations_mark_required_and_document_fields():
    out = ts_declaration(
        "Thing",
        {
            "type": "object",
            "description": "A thing.",
            "required": ["id"],
            "properties": {"id": {"type": "string"}, "note": {"type": "string", "description": "Why."}},
        },
    )
    assert out == "/** A thing. */\nexport interface Thing {\n  id: string;\n  /** Why. */\n  note?: string;\n}"


@pytest.mark.unit
def test_shapes_it_cannot_write_fail_loudly():
    with pytest.raises(ValueError, match="inline objects"):
        ts_type({"type": "object", "properties": {"x": {"type": "string"}}})
    with pytest.raises(ValueError, match="unsupported schema"):
        ts_type({"not": {"type": "string"}})


@pytest.mark.unit
def test_a_description_cannot_end_its_jsdoc_comment_early():
    """A `*/` inside a model description (a glob, a path) stays inside the generated comment.

    Unescaped, it would close the JSDoc block early and turn the rest of the description into broken TypeScript.
    """
    for description in ("Matches files like reports/*/q1.pdf.", "First line.\nMatches reports/*/q1.pdf."):
        out = ts_declaration("Glob", {"type": "string", "description": description})
        comment = out[: out.index("*/", out.index("/**")) + 2]
        assert "q1.pdf" in comment, f"expected the whole description inside one comment, got:\n{out}"


def _spec(**schemas: dict[str, object]) -> dict[str, object]:
    return {"components": {"schemas": schemas}}


@pytest.mark.unit
def test_a_model_that_holds_itself_is_written_once_when_it_reads_and_writes_the_same():
    """Pydantic names a self-referencing model twice, once read and once written, even when the two are one shape."""

    def node(mode: str) -> dict[str, object]:
        children = {"type": "array", "items": {"$ref": f"#/components/schemas/Node-{mode}"}}
        return {"type": "object", "properties": {"name": {"type": "string"}, "children": children}, "required": ["name"]}

    holder = {"type": "object", "properties": {"root": {"$ref": "#/components/schemas/Node-Output"}}, "required": ["root"]}
    out = render(_spec(**{"Node-Input": node("Input"), "Node-Output": node("Output"), "Holder": holder}))
    assert out.count("export interface Node {") == 1 and "children?: Node[];" in out
    assert "root: Node;" in out and "Node-" not in out and "NodeInput" not in out


@pytest.mark.unit
def test_a_model_whose_read_and_written_shapes_differ_still_fails_loudly():
    read = {"type": "object", "properties": {"id": {"type": "string"}}, "required": ["id"]}
    written = {"type": "object", "properties": {"id": {"type": "string"}}}
    with pytest.raises(ValueError, match="Thing-Input"):
        render(_spec(**{"Thing-Input": written, "Thing-Output": read}))


@pytest.mark.unit
def test_two_models_of_one_name_are_refused_rather_than_renamed_by_their_module():
    """FastAPI would write both under their module paths, silently renaming the type the web app already uses."""
    thing = {"type": "object", "properties": {}}
    with pytest.raises(ValueError, match=r"share a name \('PanelOut'\)"):
        render(_spec(app__one__PanelOut=thing, app__two__PanelOut=thing))
