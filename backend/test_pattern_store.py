from __future__ import annotations

import threading
import time
import uuid
from dataclasses import dataclass, field
from typing import Callable


PLAN_TTL_SECONDS = 15 * 60
MAX_PLANS = 4
MAX_PLAN_ITEMS = 200
PLAN_EXPIRED_MESSAGE = "This export plan is no longer available (the app restarted or it is over 15 minutes old). Start the export again."


@dataclass
class PlannedPatternItem:
    index: int
    screen_id: str
    label: str
    width: int
    height: int
    filename: str
    target_path: str
    exists: bool
    action: str  # "write" | "replace" | "skip" | "version" | "error"
    error: str | None = None
    written: bool = False


@dataclass
class StoredPatternPlan:
    plan_id: str
    show_path: str
    folder: str
    items: list[PlannedPatternItem]
    created_at: float


@dataclass
class TestPatternPlanStore:
    ttl_seconds: float = PLAN_TTL_SECONDS
    max_plans: int = MAX_PLANS
    clock: Callable[[], float] = field(default=time.time)
    _plans: dict[str, StoredPatternPlan] = field(default_factory=dict)
    _lock: threading.Lock = field(default_factory=threading.Lock)

    def _drop_expired(self, now: float) -> None:
        expired_ids = [
            plan_id
            for plan_id, plan in self._plans.items()
            if now - plan.created_at > self.ttl_seconds
        ]
        for plan_id in expired_ids:
            del self._plans[plan_id]

    def put(self, show_path: str, folder: str, items: list[PlannedPatternItem]) -> StoredPatternPlan:
        if len(items) > MAX_PLAN_ITEMS:
            raise ValueError(f"Too many items: {len(items)} > {MAX_PLAN_ITEMS}")

        now = self.clock()
        with self._lock:
            self._drop_expired(now)
            
            # Evict oldest plan if at capacity
            if len(self._plans) >= self.max_plans:
                oldest_id = min(
                    self._plans.keys(),
                    key=lambda k: self._plans[k].created_at
                )
                del self._plans[oldest_id]

            plan_id = uuid.uuid4().hex
            stored_plan = StoredPatternPlan(
                plan_id=plan_id,
                show_path=show_path,
                folder=folder,
                items=list(items),
                created_at=now
            )
            self._plans[plan_id] = stored_plan
            return stored_plan

    def get(self, plan_id: str) -> StoredPatternPlan | None:
        with self._lock:
            if plan_id in self._plans:
                now = self.clock()
                if now - self._plans[plan_id].created_at <= self.ttl_seconds:
                    return self._plans[plan_id]
                else:
                    del self._plans[plan_id]
            return None

    def claim_item(self, plan_id: str, index: int) -> tuple[StoredPatternPlan, PlannedPatternItem]:
        with self._lock:
            if plan_id not in self._plans:
                raise KeyError(PLAN_EXPIRED_MESSAGE)
            
            now = self.clock()
            if now - self._plans[plan_id].created_at > self.ttl_seconds:
                del self._plans[plan_id]
                raise KeyError(PLAN_EXPIRED_MESSAGE)

            plan = self._plans[plan_id]
            item = next((item for item in plan.items if item.index == index), None)
            
            if item is None:
                raise IndexError(f"Item with index {index} not found")
            
            if item.action in ("skip", "error"):
                raise ValueError("This screen cannot be saved. Nothing was saved.")
            
            if item.written:
                raise ValueError("That screen was already saved in this export. Nothing was saved.")

            return plan, item

    def mark_written(self, plan_id: str, index: int) -> None:
        with self._lock:
            if plan_id not in self._plans:
                raise KeyError(PLAN_EXPIRED_MESSAGE)
            
            now = self.clock()
            if now - self._plans[plan_id].created_at > self.ttl_seconds:
                del self._plans[plan_id]
                raise KeyError(PLAN_EXPIRED_MESSAGE)

            plan = self._plans[plan_id]
            item = next((item for item in plan.items if item.index == index), None)
            
            if item is not None:
                item.written = True


plan_store = TestPatternPlanStore()
