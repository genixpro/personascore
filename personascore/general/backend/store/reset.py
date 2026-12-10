"""Clear records in the selected local development installation and reinstall its indexes."""

from __future__ import annotations

import argparse
import asyncio
import sys

from personascore.general.backend.config import Settings, get_settings
from personascore.general.backend.store.connection import document_database
from personascore.general.backend.store.database_types import Db
from personascore.general.backend.store.document_database import DocumentDatabase
from personascore.general.backend.store.sql_engine import PostgreSQLEngine
from personascore.general.backend.store.store import Store, close_clients, get_db

LOCAL_DB_PREFIX = "personascore_"


class ResetRefusedError(Exception):
    """The database is not one this command may drop. The message says why."""


def check_resettable(settings: Settings) -> None:
    """Raise ResetRefusedError unless the configured database is a local personascore one."""
    if settings.runtime_environment != "local":
        raise ResetRefusedError(
            f"RUNTIME_ENVIRONMENT is '{settings.runtime_environment}': only a local database can be reset."
        )
    if settings.selected_record_store_backend != "mongodb":
        target = document_database(settings)
        if settings.selected_record_store_backend == "postgresql" and not target.name.startswith(LOCAL_DB_PREFIX):
            raise ResetRefusedError(f"Only PostgreSQL databases named {LOCAL_DB_PREFIX}* can be reset.")
        return
    if not settings.mongodb_db.startswith(LOCAL_DB_PREFIX):
        raise ResetRefusedError(f"MONGODB_DB is '{settings.mongodb_db}': only databases named {LOCAL_DB_PREFIX}* are reset.")


async def reset(settings: Settings, db: Db) -> str:
    """Drop `db`, the database the settings name, and rebuild its indexes. Returns the database's name."""
    check_resettable(settings)
    if isinstance(db, DocumentDatabase):
        target = document_database(settings)
        if db.name != target.name or type(db.engine) is not type(target.engine):
            raise ResetRefusedError("Reset target differs from the configured data store.")
        # Identically named PostgreSQL databases can live on separate hosts or use separate schemas.
        if isinstance(db.engine, PostgreSQLEngine) and db.engine.url != settings.postgresql_url:
            raise ResetRefusedError("PostgreSQL reset target differs from the configured connection.")
        await db.clear()
        await Store(db).ensure_indexes()
        return db.name
    if settings.selected_record_store_backend != "mongodb" or db.name != settings.mongodb_db:
        raise ResetRefusedError(f"Asked to drop '{db.name}', but MONGODB_DB is '{settings.mongodb_db}'.")
    await db.client.drop_database(db.name)
    await Store(db).ensure_indexes()
    return db.name


async def _reset(settings: Settings) -> int:
    try:
        name = await reset(settings, get_db())
    finally:
        await close_clients()
    print(f"Reset {name}: dropped and indexes rebuilt.")  # noqa: T201  # the command's own output
    return 0


def main(argv: list[str] | None = None) -> int:
    """Preview or reset the same resolved local installation."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--yes", action="store_true", help="Confirm deletion of all records in the local store.")
    args = parser.parse_args(argv)
    try:
        settings = get_settings()
        check_resettable(settings)
        if not args.yes:
            backend = settings.selected_record_store_backend
            target = settings.mongodb_db if backend == "mongodb" else document_database(settings).name
            print(f"This deletes every project in the {backend} store {target}. Run again with --yes to do it.")  # noqa: T201
            return 1
        return asyncio.run(_reset(settings))
    except (ResetRefusedError, ValueError) as refused:
        print(f"Not reset. {refused}", file=sys.stderr)  # noqa: T201
        return 1


if __name__ == "__main__":
    sys.exit(main())
