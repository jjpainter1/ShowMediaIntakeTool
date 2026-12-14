"""In-memory intake scans. Execute uses these plans, not a client-sent copy."""

from __future__ import annotations

import threading
import time
import uuid
from dataclasses import dataclass, field
from typing import Callable

from modules.intake import FilePlan
from modules.setup import StaleFolder

SCAN_TTL_SECONDS = 4 * 60 * 60
MAX_SCANS = 8

SCAN_EXPIRED_MESSAGE = (
    "This scan is no longer available (the app restarted or it is over 4 hours old). "
    "Run the scan again."
)


class ScanNotFoundError(Exception):
    """The scan id is unknown or older than the store's TTL."""

    def __init__(self, message: str = SCAN_EXPIRED_MESSAGE) -> None:
        super().__init__(message)


@dataclass
class StoredScan:
    scan_id: str
    show_path: str
    source_path: str
    plans: list[FilePlan]
    stale: list[StaleFolder]
    created_at: float


@dataclass
class ScanStore:
    """Thread-safe store with a TTL and a cap on how many scans are kept."""

    ttl_seconds: float = SCAN_TTL_SECONDS
    max_scans: int = MAX_SCANS
    clock: Callable[[], float] = field(default=time.time)
    _scans: dict[str, StoredScan] = field(default_factory=dict)
    _lock: threading.Lock = field(default_factory=threading.Lock)

    def _drop_expired(self, now: float) -> None:
        expired = [
            scan_id
            for scan_id, scan in self._scans.items()
            if now - scan.created_at > self.ttl_seconds
        ]
        for scan_id in expired:
            del self._scans[scan_id]

    def put(
        self,
        show_path: str,
        source_path: str,
        plans: list[FilePlan],
        stale: list[StaleFolder],
    ) -> str:
        now = self.clock()
        scan_id = uuid.uuid4().hex
        with self._lock:
            self._drop_expired(now)
            while len(self._scans) >= self.max_scans:
                oldest = min(self._scans.values(), key=lambda scan: scan.created_at)
                del self._scans[oldest.scan_id]
            self._scans[scan_id] = StoredScan(
                scan_id=scan_id,
                show_path=show_path,
                source_path=source_path,
                plans=plans,
                stale=list(stale),
                created_at=now,
            )
        return scan_id

    def get(self, scan_id: str) -> StoredScan | None:
        now = self.clock()
        with self._lock:
            self._drop_expired(now)
            return self._scans.get(scan_id)


scan_store = ScanStore()
