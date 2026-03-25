"""
core/event.py
─────────────
InfraEvent  – the normalised event schema every agent produces
EventBus    – thread-safe in-process pub/sub (swap body for Redis in prod)
"""

from __future__ import annotations
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Callable, List
import uuid, threading, logging

log = logging.getLogger(__name__)

SEVERITIES = ("info", "warn", "critical")


@dataclass
class InfraEvent:
    # ── required ──────────────────────────────────────────────────────────────
    source_agent : str            # "k8s_agent" | "linux_agent" | "sonic_agent"
    tier         : str            # "container" | "os" | "network" | "app"
    severity     : str            # "info" | "warn" | "critical"
    entity       : str            # "pod/default/nginx" | "node/worker-01"
    metric       : str            # "restart_count" | "cpu_millicores" | ...
    value        : float

    # ── optional ──────────────────────────────────────────────────────────────
    tags      : List[str] = field(default_factory=list)
    raw       : dict      = field(default_factory=dict)
    id        : str       = field(default_factory=lambda: str(uuid.uuid4())[:8])
    timestamp : str       = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )

    def to_dict(self) -> dict:
        return self.__dict__.copy()

    def short(self) -> str:
        icon = {"info": "·", "warn": "!", "critical": "✖"}.get(self.severity, "?")
        return (f"[{icon}] {self.severity:8s} | {self.entity:42s} | "
                f"{self.metric}={self.value}")


class EventBus:
    """
    Thread-safe publish/subscribe bus.
    All subscribers run synchronously in the publisher's thread.
    Replace publish() with redis.publish() for multi-process deployments.
    """

    def __init__(self) -> None:
        self._subs    : List[Callable[[InfraEvent], None]] = []
        self._history : List[InfraEvent] = []
        self._lock    = threading.Lock()

    # ── public API ────────────────────────────────────────────────────────────
    def subscribe(self, fn: Callable[[InfraEvent], None]) -> None:
        with self._lock:
            self._subs.append(fn)

    def publish(self, evt: InfraEvent) -> None:
        with self._lock:
            self._history.append(evt)
            subs = list(self._subs)
        for fn in subs:
            try:
                fn(evt)
            except Exception as exc:
                log.error("EventBus subscriber error: %s", exc)

    def recent(self, n: int = 200) -> List[InfraEvent]:
        with self._lock:
            return list(self._history[-n:])

    def count_by_severity(self) -> dict:
        with self._lock:
            counts: dict = {"info": 0, "warn": 0, "critical": 0}
            for e in self._history:
                counts[e.severity] = counts.get(e.severity, 0) + 1
        return counts

    def total(self) -> int:
        with self._lock:
            return len(self._history)
