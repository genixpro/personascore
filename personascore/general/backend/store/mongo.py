# pyright: strict
"""Typed names for pymongo's generic database and collection classes, for the store's repositories.

pymongo's AsyncDatabase and AsyncCollection are generic in the document type. Left bare, a type checker treats every
document they return as partly unknown; documents come back as plain dicts, so the store names them once here.
"""

from __future__ import annotations

from typing import Any

from pymongo.asynchronous.collection import AsyncCollection
from pymongo.asynchronous.database import AsyncDatabase

Doc = dict[str, Any]
"""A raw MongoDB document, as pymongo returns it."""

Db = AsyncDatabase[Doc]
"""The app database."""

Coll = AsyncCollection[Doc]
"""One collection of it."""
