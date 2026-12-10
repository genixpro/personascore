# pyright: strict
"""The store: the only layer that touches MongoDB and stored files (AGENTS.md, "Data access and models").

Callers import from this package rather than its modules; `__all__` lists what it re-exports.
"""

from personascore.general.backend.store.files import FileStore, LocalFileStore, get_files, project_folder
from personascore.general.backend.store.store import Store, close_clients, get_db

__all__ = [
    "FileStore",
    "LocalFileStore",
    "Store",
    "close_clients",
    "get_db",
    "get_files",
    "project_folder",
]
