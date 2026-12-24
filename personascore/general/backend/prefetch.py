# pyright: strict
"""Read the compiled modules the API imports, many at a time, before it imports them.

Cloud Run fetches an image's files when they are first read. An import reads them one after another, which made up
over half of the API's import time on a cold instance. Reading them together first leaves the import to find them in
memory. The image runs this just before the API (Dockerfile).
"""

from __future__ import annotations

import sys
import sysconfig
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

READERS = 32


def _size(path: Path) -> int | None:
    """Read one file. A file that cannot be read is left for the import to report."""
    try:
        return len(path.read_bytes())
    except OSError:
        return None


def prefetch(roots: Iterable[Path]) -> tuple[int, int]:
    """Read every compiled module under `roots`; the number of files and bytes read."""
    files = [path for root in roots for suffix in ("*.pyc", "*.so") for path in root.rglob(suffix)]
    with ThreadPoolExecutor(READERS) as pool:
        sizes = [size for size in pool.map(_size, files) if size is not None]
    return len(sizes), sum(sizes)


if __name__ == "__main__":
    count, size = prefetch([Path(sys.prefix), Path(sysconfig.get_path("stdlib"))])
    sys.stdout.write(f"Prefetched {count} modules, {size // 1_000_000} MB\n")
