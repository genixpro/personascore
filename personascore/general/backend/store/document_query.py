# pyright: strict
"""Evaluate the filters, projections and transformations used by the typed repositories."""

# The document codec admits heterogeneous BSON scalar, array and document values.
# ruff: noqa: ANN401
import operator
import re
from copy import deepcopy
from typing import Any, TypeGuard

from personascore.general.backend.store.document_types import Doc

MISSING = object()
COMPARISONS = {"$gt": operator.gt, "$gte": operator.ge, "$lt": operator.lt, "$lte": operator.le}


def _document(value: object) -> TypeGuard[Doc]:
    return isinstance(value, dict)


def _array(value: object) -> TypeGuard[list[Any]]:
    return isinstance(value, list)


def field(doc: Doc, path: str, default: Any = None) -> Any:
    """Look up a dotted path, including explicit array positions."""
    value: Any = doc
    for key in path.split("."):
        if _document(value) and key in value:
            value = value[key]
        elif _array(value) and key.isdecimal() and int(key) < len(value):
            value = value[int(key)]
        else:
            return default
    return value


def _equal(value: Any, wanted: Any) -> bool:
    if value is MISSING:
        return wanted is None
    return value == wanted or (isinstance(value, list) and wanted in value)


def _condition(value: Any, op: str, wanted: Any) -> bool:
    if op in COMPARISONS:
        return value is not MISSING and value is not None and COMPARISONS[op](value, wanted)
    match op:
        case "$exists":
            return (value is not MISSING) == wanted
        case "$ne":
            return not _equal(value, wanted)
        case "$in":
            return any(_equal(value, item) for item in wanted)
        # Python treats bool as a subclass of int; the scoring query requires a numeric BSON value.
        case "$type":
            if wanted == "string":
                return isinstance(value, str)
            if wanted == "number":
                return type(value) in (int, float)
        case "$elemMatch":
            return _array(value) and any(matches(item, wanted) for item in value)
        case "$regex":
            return isinstance(value, str) and re.search(wanted, value) is not None
        case _:
            pass
    raise ValueError(f"Unknown repository predicate {op}.")


def expression(doc: Doc, term: Any) -> Any:
    """Resolve the field, literal and computed expressions in repository operations."""
    if term == "$$ROOT":
        return doc
    if isinstance(term, str) and term.startswith("$"):
        return field(doc, term[1:])
    if not _document(term):
        return term
    # A literal is opaque, including user-controlled strings beginning with a dollar sign.
    if "$literal" in term:
        return term["$literal"]
    if "$eq" in term:
        left, right = term["$eq"]
        return expression(doc, left) == expression(doc, right)
    # Evaluate the fallback only for absent values, preserving an existing publication link.
    if "$ifNull" in term:
        left, right = term["$ifNull"]
        value = expression(doc, left)
        return expression(doc, right) if value is None else value
    if "$size" in term:
        return len(expression(doc, term["$size"]))
    raise ValueError(f"Unknown repository expression {list(term)}.")


def matches(doc: Doc, query: Doc) -> bool:
    """Match all predicates, failing closed for unsupported operations."""
    for key, wanted in query.items():
        if key == "$or":
            accepted = any(matches(doc, part) for part in wanted)
        elif key == "$expr":
            accepted = expression(doc, wanted)
        elif key.startswith("$"):
            raise ValueError(f"Unknown repository predicate {key}.")
        # Conditions on the same field are conjunctive, including expiry and lease predicates.
        elif _document(wanted) and any(k.startswith("$") for k in wanted):
            accepted = all(_condition(field(doc, key, MISSING), op, val) for op, val in wanted.items())
        else:
            accepted = _equal(field(doc, key, MISSING), wanted)
        if not accepted:
            return False
    return True


def ordered(rows: list[Doc], order: list[tuple[str, int]]) -> list[Doc]:
    """Sort stably by the requested fields, placing null first in ascending order."""
    for key, direction in reversed(order):
        rows.sort(key=lambda row, name=key: (field(row, name) is not None, field(row, name)), reverse=direction < 0)
    return rows


def project(doc: Doc, projection: Doc | None) -> Doc:
    """Apply an inclusion or exclusion projection to a result."""
    if not projection:
        return deepcopy(doc)
    if any(projection.values()):
        keys = {key for key, enabled in projection.items() if enabled}
        if projection.get("_id", True):
            keys.add("_id")
        return {key: deepcopy(doc[key]) for key in keys if key in doc}
    return {key: deepcopy(value) for key, value in doc.items() if key not in projection}


def _set(doc: Doc, key: str, value: Any) -> None:
    *parents, leaf = key.split(".")
    for parent in parents:
        doc = doc.setdefault(parent, {})
    doc[leaf] = deepcopy(value)


def changed(before: Doc, change: Doc | list[Doc], *, inserting: bool) -> Doc:
    """Produce the complete candidate record before publishing the update."""
    after = deepcopy(before)
    if isinstance(change, list):
        return _pipeline(after, change)
    for op, values in change.items():
        for key, value in values.items():
            _apply(after, op, key, value, inserting=inserting)
    return after


def _pipeline(after: Doc, stages: list[Doc]) -> Doc:
    for stage in stages:
        values = {key: expression(after, term) for key, term in stage["$set"].items()}
        for key, value in values.items():
            _set(after, key, value)
    return after


def _apply(after: Doc, op: str, key: str, value: Any, *, inserting: bool) -> None:
    match op:
        case "$set" | "$setOnInsert":
            if op == "$set" or inserting:
                _set(after, key, value)
        case "$inc":
            _set(after, key, field(after, key, 0) + value)
        case "$max":
            if field(after, key) is None or value > field(after, key):
                _set(after, key, value)
        case "$unset":
            after.pop(key, None)
        case "$pull":
            _set(after, key, [item for item in field(after, key, []) if not matches(item, value)])
        case _:
            raise ValueError(f"Unknown repository update {op}.")


def _group(rows: list[Doc], fields: Doc) -> list[Doc]:
    groups: dict[Any, Doc] = {}
    for row in rows:
        key = expression(row, fields["_id"])
        group = groups.setdefault(key, {"_id": key})
        for name, accumulator in fields.items():
            if name == "_id":
                continue
            op, term = next(iter(accumulator.items()))
            value = expression(row, term)
            # The input is already in repository sort order for latest-record queries.
            if op == "$first":
                group.setdefault(name, value)
            elif op == "$min":
                group[name] = min(group.get(name, value), value)
            elif op == "$sum":
                group[name] = group.get(name, 0) + value
            else:
                raise ValueError(f"Unknown group operation {op}.")
    return list(groups.values())


def aggregate(rows: list[Doc], stages: list[Doc]) -> list[Doc]:
    """Apply the grouped latest-record and count queries used by repositories."""
    for stage in stages:
        match stage:
            case {"$match": query}:
                rows = [row for row in rows if matches(row, query)]
            case {"$sort": order}:
                rows = ordered(rows, list(order.items()))
            case {"$group": fields}:
                rows = _group(rows, fields)
            case {"$unwind": path}:
                key = path.removeprefix("$")
                rows = [row | {key: item} for row in rows for item in row.get(key, [])]
            case _:
                raise ValueError(f"Unknown repository aggregation stage {list(stage)}.")
    return rows
