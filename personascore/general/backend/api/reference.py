# pyright: strict
"""Render the published schema as accessible HTML without scripts, external assets or a credential input."""

import json
from html import escape
from typing import Any


def document(title: str, content: str) -> str:
    """Wrap generated reference sections in the same layout as the quickstart."""
    return (
        '<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" '
        'content="width=device-width,initial-scale=1"><link rel="stylesheet" href="/developers/style.css">'
        f'<title>{escape(title)} · PersonaScore</title></head><body><header><a href="/developers">Developer guide</a> · '
        '<a href="/api/v1/openapi.json">OpenAPI JSON</a></header><main>'
        f"<h1>{escape(title)}</h1>{content}</main></body></html>"
    )


type Schema = dict[str, Any]

EXAMPLES: dict[str, dict[str, object]] = {
    "create_project": {"name": "Release review", "product": {"url": "https://example.com"}},
    "replace_product": {
        "product": {
            "url": "https://example.com",
            "description": "Tools for product teams.",
            "category": "Analytics",
            "alternatives": [],
        },
    },
    "start_product_analysis": {"url": "https://example.com"},
    "create_persona": {"name": "Head of Product", "segment": "B2B software teams"},
    "create_quote": {
        "pricing_target": {"kind": "score_run", "scoring_input": {"kind": "web", "url": "https://example.com"}},
        "judge_id": "standard",
    },
    "start_score_run": {"scoring_input": {"kind": "web", "url": "https://example.com"}, "judge_id": "standard"},
}


def type_link(shape: Schema) -> str:
    """Describe a wire type and link named models to their field definitions."""
    if ref := shape.get("$ref"):
        name = escape(str(ref).rsplit("/", 1)[-1])
        return f'<a href="#model-{name}">{name}</a>'
    if choices := shape.get("anyOf"):
        return " or ".join(type_link(option) for option in choices)
    if values := shape.get("enum"):
        return ", ".join(escape(str(value)) for value in values)
    if shape.get("type") == "array":
        return "array of " + type_link(shape.get("items", {}))
    return escape(str(shape.get("format") or shape.get("type", "object")))


def operation(method: str, path: str, spec: Schema) -> str:
    """Present the permission, inputs, example body and actual documented response codes together."""
    name = escape(str(spec["operationId"]))
    parts = [
        f'<article id="{name}"><h3><code>{method.upper()} {escape(path)}</code></h3>',
        f"<p>{escape(str(spec['description']))}</p>",
    ]
    for parameter in spec.get("parameters", []):
        field = escape(str(parameter["name"]))
        kind = escape(str(parameter["in"]))
        detail = escape(str(parameter.get("description", "")))
        required = "required" if parameter.get("required") else "optional"
        parts.append(f"<p><code>{field}</code> · {kind} · {required} · {type_link(parameter['schema'])} {detail}</p>")
    # Show an example for operations that accept a JSON document.
    if body := spec.get("requestBody"):
        shape = body["content"]["application/json"]["schema"]
        parts.append(f"<p>JSON body · {type_link(shape)}</p>")
        if example := body["content"]["application/json"].get("example"):
            parts.append(f"<pre><code>{escape(json.dumps(example, indent=2))}</code></pre>")
    # Fold the error details so all response codes are available beside each endpoint.
    parts.append("<details><summary>Response codes and types</summary><dl>")
    for status, response in spec["responses"].items():
        media: dict[str, Schema] = response.get("content", {})
        reply_shape: Schema = media[next(iter(media))].get("schema", {}) if media else {}
        content = type_link(reply_shape) if reply_shape else escape(", ".join(media))
        parts.append(f"<dt>{escape(status)} {content}</dt><dd>{escape(str(response['description']))}</dd>")
    return "".join(parts) + "</dl></details></article>"


def render(spec: Schema) -> str:
    """Generate a browsable reference with internal links and native browser find."""
    groups: dict[str, list[str]] = {}
    for path, methods in spec["paths"].items():
        for method, details in methods.items():
            groups.setdefault(details["tags"][0], []).append(operation(method, path, details))
    sections: list[str] = []
    for name, operations in groups.items():
        sections.append(f'<section id="{escape(name)}"><h2>{escape(name.capitalize())}</h2>{"".join(operations)}</section>')
    # Model links let customers follow nested payloads without losing the endpoint description.
    models: list[str] = []
    for name, shape in sorted(spec["components"]["schemas"].items()):
        fields: list[str] = []
        for field, data in shape.get("properties", {}).items():
            required = "required" if field in shape.get("required", []) else "optional"
            fields.append(
                f"<dt><code>{escape(field)}</code> · {type_link(data)} · {required}</dt>"
                f"<dd>{escape(str(data.get('description', '')))}</dd>"
            )
        # Enums have no properties; keep their allowed values visible at the same model anchor.
        detail = escape(str(shape.get("description", "")))
        body = "<dl>" + "".join(fields) + "</dl>" if fields else type_link(shape)
        models.append(f'<article id="model-{escape(name)}"><h3>{escape(name)}</h3><p>{detail}</p>{body}</article>')
    nav = " ".join(f'<a href="#{escape(name)}">{escape(name.capitalize())}</a>' for name in groups)
    return document(
        "Endpoint reference",
        f'<nav>{nav} <a href="#models">Models</a></nav>'
        "<p>Send your key in the Authorization header as a Bearer credential. "
        "A POST requires an Idempotency-Key UUID. Job submissions return a Location header for polling.</p>"
        + "".join(sections)
        + '<section id="models"><h2>Models</h2>'
        + "".join(models)
        + "</section>",
    )
