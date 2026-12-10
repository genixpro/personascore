# pyright: strict
"""The base of every model stored in MongoDB.

A stored model keeps its identifier in `id` and MongoDB keeps it in `_id`; `to_record()` and `model_validate()`
translate between the two. Fields a document has but the model does not are ignored when it is read, so documents
written by an older version of the code still load (AGENTS.md, "Data access and models").

Every stored model (workspaces, projects, users, and later personas and scores) subclasses this base. Tenant
scoping is not part of it: a tenant's model declares `workspace_id` (and `project_id`) itself, and its repository
filters by a scope (scope.py).
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated, Any

from pydantic import AliasChoices, BaseModel, BeforeValidator, ConfigDict, Field, TypeAdapter, ValidationError


def now() -> datetime:
    """The current time in UTC, to the millisecond.

    MongoDB stores times to the millisecond, so a finer time would not survive a round trip: a model made with it
    would not equal the same model read back.
    """
    t = datetime.now(UTC)
    # Truncate, not round: BSON's encoder drops sub-millisecond digits the same way (microsecond // 1000), so the
    # value equals what reads back.
    return t.replace(microsecond=t.microsecond // 1000 * 1000)


# The id of a stored document: read from `_id` (MongoDB) or `id` (code), written as `_id`. Not `alias="_id"`: that
# would make type checkers expect `_id=` in constructors, where the code passes `id=`. Documents inserted without an
# id got an ObjectId from MongoDB; those read as its hex string.
StoredId = Annotated[
    str,
    BeforeValidator(lambda v: v if isinstance(v, str) else str(v)),
    Field(validation_alias=AliasChoices("_id", "id"), serialization_alias="_id"),
]


class StoredDocument(BaseModel):
    """A document in one MongoDB collection. `id` is stored as `_id`; unknown fields are ignored on read.

    Bookkeeping documents that record their own times (events, leases) use this directly; everything else uses
    StoredModel, which adds `created_at`.
    """

    # use_enum_values stores enum fields as plain strings MongoDB can query; extra="ignore" is what lets documents
    # with fields this version no longer has still load (module docstring).
    model_config = ConfigDict(populate_by_name=True, use_enum_values=True, extra="ignore")

    id: StoredId = Field(description="The document's identifier, stored as MongoDB's `_id`.")

    def to_record(self) -> dict[str, Any]:
        """The document as pymongo writes it: `_id` instead of `id`, Python values (datetimes stay datetimes)."""
        # by_alias writes `_id` (the serialization alias); mode="python" keeps datetimes native so MongoDB stores
        # them as dates, not strings.
        return self.model_dump(by_alias=True, mode="python")


class StoredModel(StoredDocument):
    """A stored document that records when it was first written."""

    created_at: datetime = Field(default_factory=now, description="When the document was first written (UTC).")


def validated_fields(model: type[BaseModel], fields: dict[str, object]) -> dict[str, Any]:
    """Check a partial update of `model` field by field, and dump it as pymongo stores it.

    A partial update cannot go through `model.model_validate`, so each field is validated on its own, with its
    constraints (validators attached to the field, such as IsoDate's) kept. Nested models become dicts; datetimes
    stay datetimes. Raises ValueError naming the field when it is unknown, is the id (which never changes), or has a
    value the model would reject.
    """
    out: dict[str, Any] = {}
    for name, value in fields.items():
        info = model.model_fields.get(name)
        if info is None or info.annotation is None or name == "id":
            raise ValueError(f"{model.__name__} has no updatable field {name!r}")
        adapter: TypeAdapter[Any] = TypeAdapter(info.rebuild_annotation())  # the type with its validators
        try:
            out[name] = adapter.dump_python(adapter.validate_python(value), mode="python")
        except ValidationError as e:
            raise ValueError(f"invalid value for {model.__name__}.{name}: {e}") from e
    return out
