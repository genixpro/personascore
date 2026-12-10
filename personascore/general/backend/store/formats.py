# pyright: strict
"""The `ContentFormat` model and repository for the `content_formats` collection.

A format says what a piece of content is made of, so the optimizer (personascore/optimizer) can write candidates
that fit it and code can check that they do. It is a small subset of what a JSON schema can say, in the words a
founder uses (docs/design/content-optimization.md): a format is a short list of fields; a field is text, a number,
a choice, a yes or no, or a group of fields; any field may repeat.

Three rules keep a format small enough to build in a minute and to generate reliably:
- a group cannot hold another group, so a format is at most two levels of fields (`MAX_LEVEL`);
- a field repeats by a switch (`Repeat`), never by a list kind, so there is no list of lists;
- every size is bounded: fields in all, fields at one level, choices, repeats, characters.

A field's `key` names its value in a candidate's content. Code makes it from the field's name (`key_from`), so a
founder names a field once; a field that arrives without a key is given one when its format is validated.

A saved format is changed in place (`replace`). An optimization keeps its own copy of the format it ran with
(store/optimizations.py), so editing or deleting a saved format never changes what an earlier result meant.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Collection, Iterable
from datetime import datetime
from typing import Annotated, Self

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from personascore.general.backend.store.database_types import Db
from personascore.general.backend.store.scoped import ProjectDocument, ScopedRepository
from personascore.ontology.backend.enums import FieldKind, TextFormat
from personascore.ontology.backend.ids import id_pattern
from personascore.ontology.backend.scope import ProjectScope
from personascore.ontology.backend.stored import StoredId, now

COLLECTION = "content_formats"
MAX_LEVEL = 2
"""How deep fields go: a format's own fields, and the fields of a group among them."""
MAX_FIELDS = 30
"""The most fields a format has in all, groups' fields included. Past this a candidate stops fitting one answer."""
MAX_SIBLINGS = 12
"""The most fields at one level: a format's own, or one group's."""
MAX_CHOICES = 20
MAX_REPEAT = 15
"""The most answers a repeating field may ask for."""
MAX_TEXT = 5000
"""The most characters one text answer may be allowed."""
KEY_MAX = 40
LABEL_MAX = 60
INSTRUCTIONS_MAX = 500
CHOICE_MAX = 80

Label = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=LABEL_MAX)]

# The settings each kind of field may carry. Anything else must be left at its default.
_SETTINGS: dict[FieldKind, frozenset[str]] = {
    FieldKind.text: frozenset({"min_length", "max_length", "long", "text_format"}),
    FieldKind.number: frozenset({"minimum", "maximum", "whole"}),
    FieldKind.choice: frozenset({"choices"}),
    FieldKind.yes_no: frozenset(),
    FieldKind.group: frozenset({"fields"}),
}
_ALL_SETTINGS: frozenset[str] = frozenset[str]().union(*_SETTINGS.values())


def key_from(label: str, taken: Collection[str]) -> str:
    """A field's key from its name: lower-case words joined by underscores, unlike every key in `taken`.

    Accents are dropped ("Überschrift" gives "uberschrift"), a name that starts with a digit gets a letter in
    front, and a name with nothing usable in it becomes "field". A second "Headline" among the same fields becomes
    "headline_2".
    """
    plain = unicodedata.normalize("NFKD", label).encode("ascii", "ignore").decode()
    words = re.sub(r"[^a-z0-9]+", "_", plain.casefold()).strip("_")
    if words and not words[0].isalpha():
        words = f"f_{words}"
    # Room is left for a numeric suffix, so a long name made unique still fits KEY_MAX.
    base = words[: KEY_MAX - 4].rstrip("_") or "field"
    key, n = base, 2
    while key in taken:
        key, n = f"{base}_{n}", n + 1
    return key


def _fill_keys(fields: list[FormatField], where: str) -> None:
    """Give each field without a key one made from its name, then refuse a key used twice among these fields."""
    taken = {f.key for f in fields if f.key}
    for f in fields:
        if not f.key:
            f.key = key_from(f.label, taken)
            taken.add(f.key)
    keys = [f.key for f in fields]
    if len(set(keys)) != len(keys):
        raise ValueError(f"{where}: a field is there more than once")


class Repeat(BaseModel):
    """How many answers a repeating field takes: a list of benefits, or of pricing plans."""

    model_config = ConfigDict(extra="ignore")

    at_least: int = Field(default=1, ge=0, le=MAX_REPEAT, description="The fewest answers a candidate may give.")
    at_most: int = Field(default=5, ge=1, le=MAX_REPEAT, description="The most answers a candidate may give.")

    @model_validator(mode="after")
    def _range_is_ordered(self) -> Self:
        """The most is no fewer than the fewest, so some number of answers is always allowed."""
        if self.at_most < self.at_least:
            raise ValueError("how many: the most must be at least as large as the fewest")
        return self


class FormatField(BaseModel):
    """One field of a format: what it is called, what kind of answer it takes, and that kind's limits."""

    model_config = ConfigDict(extra="ignore", use_enum_values=True)

    key: str = Field(
        default="",
        pattern=rf"^([a-z][a-z0-9_]{{0,{KEY_MAX - 1}}})?$",
        description="The field's name in a candidate's content. Left empty, code makes it from the label.",
    )
    label: Label = Field(description='What the founder calls the field: "Headline".')
    kind: FieldKind = Field(description="What kind of answer it takes.")
    instructions: Annotated[str, StringConstraints(strip_whitespace=True, max_length=INSTRUCTIONS_MAX)] = Field(
        default="", description="What should go here, in the founder's words. Given to the generator as data."
    )
    repeat: Repeat | None = Field(
        default=None, description="Set when the field takes more than one answer; None for exactly one."
    )
    # Text.
    long: bool = Field(default=False, description="Text only: whether the answer may run to paragraphs, not one line.")
    min_length: int | None = Field(default=None, ge=0, le=MAX_TEXT, description="Text only: the fewest characters.")
    max_length: int | None = Field(default=None, ge=1, le=MAX_TEXT, description="Text only: the most characters.")
    text_format: TextFormat = Field(
        default=TextFormat.plain, description="Text only: a form the words must take, such as a web address."
    )
    # Number.
    minimum: float | None = Field(default=None, allow_inf_nan=False, description="Number only: the smallest allowed.")
    maximum: float | None = Field(default=None, allow_inf_nan=False, description="Number only: the largest allowed.")
    whole: bool = Field(default=True, description="Number only: whether the answer must be a whole number.")
    # Choice.
    choices: list[Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=CHOICE_MAX)]] = Field(
        default_factory=list[str], max_length=MAX_CHOICES, description="Choice only: the answers allowed, in order."
    )
    # Group.
    fields: list[FormatField] = Field(
        # A lambda because the class does not exist until its body ends, so its name cannot be read here.
        default_factory=lambda: list[FormatField](),  # noqa: PLW0108
        max_length=MAX_SIBLINGS,
        description="Group only: the fields that belong together. None of them is itself a group.",
    )

    @model_validator(mode="after")
    def _settings_fit_the_kind(self) -> Self:
        """The field carries its own kind's settings and no other's, and those settings make sense together."""
        kind = FieldKind(self.kind)
        stray = sorted(
            name for name in _ALL_SETTINGS - _SETTINGS[kind] if name in self.model_fields_set and self._is_set(name)
        )
        if stray:
            raise ValueError(f"{self.label}: {', '.join(stray)} cannot be set on a {kind.value} field")
        # A limit the wrong way round could never be met, so no content would fit the format.
        if self.min_length is not None and self.max_length is not None and self.max_length < self.min_length:
            raise ValueError(f"{self.label}: the most characters must be at least as large as the fewest")
        if self.minimum is not None and self.maximum is not None and self.maximum < self.minimum:
            raise ValueError(f"{self.label}: the largest must be at least as large as the smallest")
        if kind == FieldKind.choice:
            if len(self.choices) < 2:
                raise ValueError(f"{self.label}: a choice needs at least two choices")
            if len({c.casefold() for c in self.choices}) != len(self.choices):
                raise ValueError(f"{self.label}: a choice is listed more than once")
        # A group is one level deep: content two groups down is more than a founder can picture or a judge can read.
        if kind == FieldKind.group:
            if not self.fields:
                raise ValueError(f"{self.label}: a group needs at least one field")
            if any(FieldKind(f.kind) == FieldKind.group for f in self.fields):
                raise ValueError(f"{self.label}: a group cannot hold another group")
            _fill_keys(self.fields, self.label)
        return self

    def _is_set(self, name: str) -> bool:
        """Whether a setting holds anything but its default: a default sent explicitly is not a stray setting."""
        return getattr(self, name) != type(self).model_fields[name].get_default(call_default_factory=True)


def count_fields(fields: Iterable[FormatField]) -> int:
    """How many fields these are in all, each group counted with its own fields."""
    return sum(1 + count_fields(f.fields) for f in fields)


class ContentFormatDefinition(BaseModel):
    """Everything a founder sets on a format: what a save may change, all of it at once."""

    model_config = ConfigDict(extra="ignore", use_enum_values=True)

    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)] = Field(
        description='What the format is called: "Hero section".'
    )
    description: Annotated[str, StringConstraints(strip_whitespace=True, max_length=1000)] = Field(
        default="", description="What the content is and where it appears. Given to the generator and judges as data."
    )
    fields: list[FormatField] = Field(
        min_length=1, max_length=MAX_SIBLINGS, description="The fields a candidate fills in, in the order shown."
    )

    @model_validator(mode="after")
    def _fields_are_distinct_and_few(self) -> Self:
        """Every field has a key of its own, and the format stays within its budget of fields."""
        _fill_keys(self.fields, self.name)
        if count_fields(self.fields) > MAX_FIELDS:
            raise ValueError(f"a format holds at most {MAX_FIELDS} fields in all")
        return self


class ContentFormat(ProjectDocument, ContentFormatDefinition):
    """A format saved in a project to use again. `created_at` is when it was first saved."""

    id: Annotated[StoredId, id_pattern("fmt")] = Field(description="The format's id, stored as MongoDB's `_id`.")
    template: str | None = Field(default=None, description="The ready-made format it started from, if any.")
    created_by: str = Field(description="The ID of the user who saved it.")
    updated_at: datetime = Field(default_factory=now, description="When it was last changed (UTC).")


class ContentFormatPatch(ContentFormatDefinition):
    """A replacement format definition with its edit time."""

    updated_at: datetime = Field(description="When the replacement was saved.")


class ContentFormatRepository(ScopedRepository[ContentFormat]):
    """Reads and writes a project's saved formats."""

    def __init__(self, db: Db) -> None:
        super().__init__(db, COLLECTION, ContentFormat)

    async def replace(self, scope: ProjectScope, format_id: str, content: ContentFormatDefinition) -> ContentFormat | None:
        """Set a saved format's name, description and fields; None if the project has no such format."""
        return await self.update(
            scope, format_id, ContentFormatPatch.model_validate({**content.model_dump(), "updated_at": now()})
        )
