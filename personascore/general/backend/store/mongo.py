# pyright: strict
"""Typed database and collection handles accepted by repository implementations."""

from __future__ import annotations

from pymongo.asynchronous.collection import AsyncCollection
from pymongo.asynchronous.database import AsyncDatabase

from personascore.general.backend.store.document_database import Collection, DocumentDatabase
from personascore.general.backend.store.document_types import Doc

__all__ = ["Coll", "Db", "Doc"]

type Db = AsyncDatabase[Doc] | DocumentDatabase
type Coll = AsyncCollection[Doc] | Collection
