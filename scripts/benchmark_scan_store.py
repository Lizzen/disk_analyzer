"""Benchmark reproducible del índice temporal con 100.000 archivos sintéticos."""

from __future__ import annotations

import tempfile
import time
import uuid
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from core.scan_store import ScanStore


FILE_COUNT = 100_000
BATCH_SIZE = 1_000


def _batch(start: int, stop: int):
    for index in range(start, stop):
        yield {
            "path": rf"C:\benchmark\folder-{index % 1000}\file-{index}.bin",
            "name": f"file-{index}.bin",
            "size": index + 1,
            "category": "Otros",
            "extension": ".bin",
            "is_cache": index % 5 == 0,
            "parent_dir": rf"C:\benchmark\folder-{index % 1000}",
            "mtime": index,
            "atime": index,
        }


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="disk-analyzer-benchmark-") as temp:
        store = ScanStore(uuid.uuid4().hex, r"C:\benchmark", Path(temp))
        started = time.perf_counter()
        try:
            for start in range(0, FILE_COUNT, BATCH_SIZE):
                store.add_files(_batch(start, min(start + BATCH_SIZE, FILE_COUNT)))
            insert_seconds = time.perf_counter() - started

            query_started = time.perf_counter()
            page = store.query(
                offset=50_000,
                limit=1_000,
                min_size=10_000,
                sort="size",
                order="desc",
            )
            query_seconds = time.perf_counter() - query_started

            assert store.count() == FILE_COUNT
            assert len(page["files"]) == 1_000
            print(
                f"files={FILE_COUNT} insert={insert_seconds:.2f}s "
                f"query={query_seconds:.3f}s db={store.path.stat().st_size}B"
            )
        finally:
            store.close(delete=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
