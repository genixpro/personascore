# pyright: strict
"""Open the operator-selected transactional storage engine."""

from psycopg import ProgrammingError
from psycopg.conninfo import conninfo_to_dict

from personascore.general.backend.config import REPO_ROOT, Settings
from personascore.general.backend.store.document_database import DocumentDatabase
from personascore.general.backend.store.sql_engine import PostgreSQLEngine, SQLiteEngine


def document_database(settings: Settings) -> DocumentDatabase:
    """Resolve on-disk paths from the installation, independently of the process working directory."""
    match settings.selected_record_store_backend:
        case "filesystem":
            # Local record locking uses POSIX flock. Server-backed installations can load independently.
            from personascore.general.backend.store.filesystem_engine import FilesystemEngine  # noqa: PLC0415

            root = (REPO_ROOT / settings.record_store_root).resolve()
            return DocumentDatabase(FilesystemEngine(root), str(root))
        case "sqlite":
            path = (REPO_ROOT / settings.sqlite_path).resolve()
            return DocumentDatabase(SQLiteEngine(path), str(path))
        case "postgresql":
            if not settings.postgresql_url.startswith(("postgresql://", "postgres://")):
                raise ValueError("Set POSTGRESQL_URL to a PostgreSQL URI including an explicit database name.")
            # libpq resolves query-string overrides before choosing the database, including for reset.
            try:
                database = conninfo_to_dict(settings.postgresql_url).get("dbname")
            except ProgrammingError:
                raise ValueError("Invalid POSTGRESQL_URL. Check the connection URI.") from None
            if not isinstance(database, str) or not database:
                raise ValueError("Set POSTGRESQL_URL to a PostgreSQL URI including an explicit database name.")
            return DocumentDatabase(PostgreSQLEngine(settings.postgresql_url), database)
        case _:
            raise ValueError("MongoDB uses its native driver.")
