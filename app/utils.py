"""Shared timing, hashing, and cleanup utilities."""

from __future__ import annotations

import hashlib
import logging
from pathlib import Path
import shutil
import time
from typing import Optional


class Timer:
    """Context manager that measures elapsed milliseconds and logs stage timing."""

    def __init__(
        self,
        stage: str,
        request_id: Optional[str] = None,
        logger: Optional[logging.Logger] = None,
    ) -> None:
        self.stage = stage
        self.request_id = request_id or "-"
        self.logger = logger or logging.getLogger("intellidocs")
        self.elapsed_ms: int = 0
        self._start: float = 0.0

    def __enter__(self) -> "Timer":
        self._start = time.perf_counter()
        return self

    def __exit__(self, exc_type: object, exc_val: object, exc_tb: object) -> None:
        self.elapsed_ms = int(round((time.perf_counter() - self._start) * 1000))
        self.logger.info(
            "request_id=%s stage=%s duration_ms=%d",
            self.request_id,
            self.stage,
            self.elapsed_ms,
        )


def sha256_bytes(data: bytes) -> str:
    """Return the hex SHA-256 digest of a byte buffer."""
    return hashlib.sha256(data).hexdigest()


def cleanup_old_debug_dirs(
    base_dir: Path = Path("debug_out"), max_age_hours: int = 24
) -> int:
    """Delete subdirectories in debug_out older than max_age_hours; return count removed."""
    if not base_dir.exists() or not base_dir.is_dir():
        return 0
    cutoff = time.time() - max_age_hours * 3600
    removed = 0
    for child in base_dir.iterdir():
        if child.is_dir():
            try:
                if child.stat().st_mtime < cutoff:
                    shutil.rmtree(child, ignore_errors=True)
                    removed += 1
            except OSError:
                continue
    return removed
