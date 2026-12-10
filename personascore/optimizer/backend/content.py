# pyright: strict
"""Content and its format: checking that a candidate fits, asking a model for one that will, and showing it to a judge.

A candidate's content is plain JSON data keyed by its format's field keys (store/formats.py): text is a string, a
number a number, a choice one of the format's own spellings, a yes or no a boolean, a group an object, and a
repeating field a list of any of those.

The model proposes, code decides (AGENTS.md). `check_content` is the one judge of whether content fits its format:
it returns the content tidied, and every way it breaks the format in a sentence a founder can read and a model can
act on. Nothing that fails it is stored, judged or shown. `answer_schema` is only how the generator is asked: a
JSON schema with each limit also written out in words, because a model follows a limit it can read better than one
it must infer, and no schema keyword makes it count characters.
"""

from __future__ import annotations

import math
import re
from collections.abc import Sequence

from pydantic import JsonValue

from personascore.general.backend.store.formats import FormatField
from personascore.ontology.backend.enums import FieldKind, TextFormat

Content = dict[str, JsonValue]
"""One candidate's content: a value for every field of its format, by field key."""

NOT_FIELDS = "The content must be a set of named fields."

# Deliberately loose: the point is to catch prose where an address was asked for, not to validate addresses.
_URL = re.compile(r"^https?://[^\s/]+\.[^\s/]+(/\S*)?$")
_EMAIL = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")


def _figure(number: float) -> str:
    """A number as a founder writes it: 29, not 29.0."""
    return str(int(number)) if float(number).is_integer() else str(number)


def limits_of(field: FormatField) -> str:
    """One answer's limits as a sentence, or "" when it has none: "From 10 to 30 characters, on one line."."""
    match FieldKind(field.kind):
        case FieldKind.text:
            low, high = field.min_length, field.max_length
            form = {TextFormat.url: "A web address", TextFormat.email: "An email address"}.get(TextFormat(field.text_format))
            # The length first, in the words a person would use for whichever ends are set.
            if low and high:
                size = f"From {low} to {high} characters"
            elif high:
                size = f"At most {high} characters"
            elif low:
                size = f"At least {low} characters"
            else:
                size = ""
            parts = [p for p in (form, size) if p]
            # A short text is one line; said because a model otherwise breaks a headline in two.
            if not field.long:
                parts.append("on one line" if parts else "On one line")
            return ", ".join(parts)[:1].upper() + ", ".join(parts)[1:] + "." if parts else ""
        case FieldKind.number:
            low, high = field.minimum, field.maximum
            # Zero is a real limit for a number, so the ends are tested for being set, not for being truthy.
            if low is not None and high is not None:
                size = f"From {_figure(low)} to {_figure(high)}."
            elif low is not None:
                size = f"{_figure(low)} or more."
            elif high is not None:
                size = f"{_figure(high)} or less."
            else:
                size = ""
            return " ".join(p for p in (size, "A whole number." if field.whole else "") if p)
        case FieldKind.choice:
            return f"One of: {', '.join(field.choices)}."
        case _:
            return ""


def how_many(field: FormatField) -> str:
    """A repeating field's counts as a sentence, or "" for a field that takes one answer."""
    if field.repeat is None:
        return ""
    low, high = field.repeat.at_least, field.repeat.at_most
    return f"Exactly {high} of these." if low == high else f"Between {low} and {high} of these."


# ---------------------------------------------------------------------------- checking


def check_content(fields: Sequence[FormatField], value: object) -> tuple[Content, list[str]]:
    """`value` as content of these fields, tidied, and every way it breaks the format (none if it fits).

    Tidying never changes meaning: text loses its outer spaces (and its line breaks, on a one-line field), a
    number written as text becomes the number, a choice takes the format's own spelling, and fields the format
    does not have are dropped. The content returned is only complete when the problems are empty.
    """
    if not isinstance(value, dict):
        return {}, [NOT_FIELDS]
    problems: list[str] = []
    given: dict[object, object] = value  # pyright: ignore[reportUnknownVariableType]  # any JSON object
    return _group(fields, given, "", problems), problems


def _group(fields: Sequence[FormatField], given: dict[object, object], where: str, problems: list[str]) -> Content:
    """The fields' values out of one object, each checked; `where` names the object in a problem's sentence."""
    content: Content = {}
    for field in fields:
        name = f"{where}{field.label}"
        if field.key not in given or given[field.key] is None:
            problems.append(f"{name} is missing.")
        elif field.repeat is None:
            content[field.key] = _one(field, given[field.key], name, problems)
        else:
            content[field.key] = _several(field, given[field.key], name, problems)
    return content


def _several(field: FormatField, value: object, name: str, problems: list[str]) -> JsonValue:
    """A repeating field's answers, each checked, and their number against the field's counts."""
    if field.repeat is None or not isinstance(value, list):
        problems.append(f"{name} must be a list.")
        return []
    items: list[object] = value  # pyright: ignore[reportUnknownVariableType]  # any JSON list
    if len(items) < field.repeat.at_least:
        problems.append(f"{name} has {len(items)}; the fewest is {field.repeat.at_least}.")
    elif len(items) > field.repeat.at_most:
        problems.append(f"{name} has {len(items)}; the most is {field.repeat.at_most}.")
    # A group's answers are told apart by their position: "Plans 2, Name". A plain field's all share its name.
    numbered = FieldKind(field.kind) == FieldKind.group
    return [_one(field, item, f"{name} {n}" if numbered else name, problems) for n, item in enumerate(items, start=1)]


def _one(field: FormatField, value: object, name: str, problems: list[str]) -> JsonValue:
    """One answer to one field, tidied; what is wrong with it, if anything, is added to `problems`."""
    match FieldKind(field.kind):
        case FieldKind.text:
            return _text(field, value, name, problems)
        case FieldKind.number:
            return _number(field, value, name, problems)
        case FieldKind.choice:
            # The choice is stored as the founder spelled it, however the answer cased it.
            spelled = {c.casefold(): c for c in field.choices}
            if isinstance(value, str) and value.strip().casefold() in spelled:
                return spelled[value.strip().casefold()]
            problems.append(f"{name} must be one of: {', '.join(field.choices)}.")
            return None
        case FieldKind.yes_no:
            if isinstance(value, bool):
                return value
            problems.append(f"{name} must be yes or no.")
            return None
        case FieldKind.group:
            if isinstance(value, dict):
                inner: dict[object, object] = value  # pyright: ignore[reportUnknownVariableType]  # any JSON object
                return _group(field.fields, inner, f"{name}, ", problems)
            problems.append(f"{name} must be a set of named fields.")
            return None


def _text(field: FormatField, value: object, name: str, problems: list[str]) -> JsonValue:
    if not isinstance(value, str):
        problems.append(f"{name} must be text.")
        return None
    text = value.strip() if field.long else " ".join(value.split())
    # Characters as a person counts them: code points, so an accented letter or an emoji is one.
    size = len(text)
    # One problem a field at most, the most basic first: a reader fixes "empty" before "not an email address".
    if size == 0 and field.min_length != 0:
        problems.append(f"{name} is empty.")
    elif field.min_length is not None and size < field.min_length:
        problems.append(f"{name} is {size} characters; the fewest is {field.min_length}.")
    elif field.max_length is not None and size > field.max_length:
        problems.append(f"{name} is {size} characters; the most is {field.max_length}.")
    # An empty answer to a field that may be empty is not a bad address.
    elif size and TextFormat(field.text_format) == TextFormat.url and not _URL.match(text):
        problems.append(f"{name} must be a web address starting with http:// or https://.")
    elif size and TextFormat(field.text_format) == TextFormat.email and not _EMAIL.match(text):
        problems.append(f"{name} must be an email address.")
    return text


def _number(field: FormatField, value: object, name: str, problems: list[str]) -> JsonValue:
    number: float | None = None
    # bool is a kind of int in Python, and "yes" is not a price.
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        number = float(value)
    elif isinstance(value, str):
        try:
            number = float(value.strip().replace(",", ""))
        except ValueError:
            number = None
    if number is None or not math.isfinite(number):
        problems.append(f"{name} must be a number.")
        return None
    # 12.0 is a whole number however it was written, and is stored as 12.
    if field.whole and not number.is_integer():
        problems.append(f"{name} must be a whole number.")
    elif field.minimum is not None and number < field.minimum:
        problems.append(f"{name} is {_figure(number)}; the smallest is {_figure(field.minimum)}.")
    elif field.maximum is not None and number > field.maximum:
        problems.append(f"{name} is {_figure(number)}; the largest is {_figure(field.maximum)}.")
    return int(number) if number.is_integer() else number


# ---------------------------------------------------------------------------- asking and showing


def _described(field: FormatField, *limits: str) -> str:
    """What a model is told about a field: its name, the founder's instructions for it, and its limits in words."""
    return " ".join(p for p in (f"{field.label}.", field.instructions, *limits) if p)


def _answer(field: FormatField) -> dict[str, JsonValue]:
    """The JSON schema of one answer to a field."""
    described = _described(field, limits_of(field))
    match FieldKind(field.kind):
        case FieldKind.text:
            return {"type": "string", "description": described}
        case FieldKind.number:
            # A decimal is asked for as text and read by `check_content` (module docstring of llm_testing.decimal_fields).
            if field.whole:
                return {"type": "integer", "description": described}
            return {"type": "string", "description": f"{described} Written in digits, such as 9.99."}
        case FieldKind.choice:
            return {"type": "string", "enum": list(field.choices), "description": described}
        case FieldKind.yes_no:
            return {"type": "boolean", "description": described}
        case FieldKind.group:
            return {**answer_schema(field.fields), "description": described}


def answer_schema(fields: Sequence[FormatField]) -> dict[str, JsonValue]:
    """The JSON schema a model is asked to answer in for content of these fields: every field, each described."""
    properties: dict[str, JsonValue] = {}
    for field in fields:
        if field.repeat is None:
            properties[field.key] = _answer(field)
        else:
            properties[field.key] = {
                "type": "array",
                "items": _answer(field),
                "minItems": field.repeat.at_least,
                "maxItems": field.repeat.at_most,
                "description": _described(field, how_many(field)),
            }
    return {"type": "object", "properties": properties, "required": [f.key for f in fields]}


def labelled(fields: Sequence[FormatField], content: Content) -> Content:
    """Checked content under the names the founder gave its fields, in the format's order, for a model to read."""
    shown: Content = {}
    for field in fields:
        value = content.get(field.key)
        if FieldKind(field.kind) != FieldKind.group:
            shown[field.label] = value
        elif isinstance(value, list):
            shown[field.label] = [labelled(field.fields, item) for item in value if isinstance(item, dict)]
        elif isinstance(value, dict):
            shown[field.label] = labelled(field.fields, value)
    return shown
