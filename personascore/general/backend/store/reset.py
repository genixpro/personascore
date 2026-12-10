"""Empty the local database: `pscore db reset` runs this module.

It drops the database `MONGODB_DB` names and rebuilds its indexes. It refuses any name that does not start with
`personascore_`, and any environment but local, so a wrong `.env` cannot cost real data.
"""

from __future__ import annotations

import asyncio
import sys

from personascore.general.backend.config import Settings, get_settings
from personascore.general.backend.store.mongo import Db
from personascore.general.backend.store.store import Store, close_clients, get_db

LOCAL_DB_PREFIX = "personascore_"


class ResetRefusedError(Exception):
    """The database is not one this command may drop. The message says why."""


def check_resettable(settings: Settings) -> None:
    """Raise ResetRefusedError unless the configured database is a local personascore one."""
    if settings.env != "local":
        raise ResetRefusedError(f"ENV is '{settings.env}': only a local database can be reset.")
    if not settings.mongodb_db.startswith(LOCAL_DB_PREFIX):
        raise ResetRefusedError(f"MONGODB_DB is '{settings.mongodb_db}': only databases named {LOCAL_DB_PREFIX}* are reset.")


async def reset(settings: Settings, db: Db) -> str:
    """Drop `db`, the database the settings name, and rebuild its indexes. Returns the database's name."""
    check_resettable(settings)
    if db.name != settings.mongodb_db:
        raise ResetRefusedError(f"Asked to drop '{db.name}', but MONGODB_DB is '{settings.mongodb_db}'.")
    await db.client.drop_database(db.name)
    await Store(db).ensure_indexes()
    return db.name


async def _main() -> int:
    try:
        name = await reset(get_settings(), get_db())
    except ResetRefusedError as refused:
        print(f"Not reset. {refused}", file=sys.stderr)  # noqa: T201  # the command's own output
        return 1
    finally:
        await close_clients()
    print(f"Reset {name}: dropped and indexes rebuilt.")  # noqa: T201  # the command's own output
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(_main()))
