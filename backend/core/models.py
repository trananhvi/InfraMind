"""
core/models.py  —  shared data models and event bus
"""
from __future__ import annotations
import uuid, threading, asyncio, logging
from dataclasses import dataclass, field
from datetime    import datetime, timezone
from typing      import Callable, Any

log = logging.getLogger(__name__)

# ── InfraEvent ────────────────────────────────────────────────────────────────
@dataclass
class InfraEvent:
    source_agent : str
    tier         : str
    severity     : str          # info | warn | critical
    entity       : str
    metric       : str
    value        : float
    tags         : list[str]  = field(default_factory=list)
    raw          : dict       = field(default_factory=dict)
    id           : str        = field(default_factory=lambda: str(uuid.uuid4())[:8])
    timestamp    : str        = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())

    def to_dict(self) -> dict:
        return {
            "id": self.id, "timestamp": self.timestamp,
            "source_agent": self.source_agent, "tier": self.tier,
            "severity": self.severity, "entity": self.entity,
            "metric": self.metric, "value": self.value,
            "tags": self.tags, "raw": self.raw,
        }

@dataclass
class Issue:
    id        : str
    entity    : str
    metric    : str
    value     : float
    severity  : str
    timestamp : str
    tags      : list[str]
    raw       : dict
    diagnosis : str | None = None
    fixes     : list[dict] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "id": self.id, "entity": self.entity, "metric": self.metric,
            "value": self.value, "severity": self.severity,
            "timestamp": self.timestamp, "tags": self.tags, "raw": self.raw,
            "diagnosis": self.diagnosis, "fixes": self.fixes,
        }

# ── Event Bus ─────────────────────────────────────────────────────────────────
class EventBus:
    """Thread-safe in-process pub/sub with async broadcast support."""

    def __init__(self):
        self._subs   : list[Callable[[InfraEvent], None]] = []
        self._async_queues: list[asyncio.Queue] = []
        self._history: list[InfraEvent] = []
        self._issues : dict[str, Issue]  = {}
        self._lock   = threading.Lock()

    def subscribe(self, fn: Callable[[InfraEvent], None]) -> None:
        with self._lock:
            self._subs.append(fn)

    def add_ws_queue(self, q: asyncio.Queue) -> None:
        with self._lock:
            self._async_queues.append(q)

    def remove_ws_queue(self, q: asyncio.Queue) -> None:
        with self._lock:
            self._async_queues = [x for x in self._async_queues if x is not q]

    def publish(self, evt: InfraEvent) -> None:
        with self._lock:
            self._history.append(evt)
            if len(self._history) > 500:
                self._history = self._history[-500:]
            subs  = list(self._subs)
            queues = list(self._async_queues)

            # track issues
            if evt.severity in ('warn', 'critical'):
                iss = Issue(
                    id=evt.id, entity=evt.entity, metric=evt.metric,
                    value=evt.value, severity=evt.severity,
                    timestamp=evt.timestamp, tags=evt.tags, raw=evt.raw,
                )
                self._issues[evt.id] = iss

        for fn in subs:
            try: fn(evt)
            except Exception as e: log.error(f"bus subscriber: {e}")

        import json
        payload = json.dumps(evt.to_dict())
        for q in queues:
            try: q.put_nowait(payload)
            except asyncio.QueueFull: pass

    def recent(self, n: int = 100) -> list[InfraEvent]:
        with self._lock:
            return list(self._history[-n:])

    def issues(self) -> list[Issue]:
        with self._lock:
            evts = sorted(self._issues.values(), key=lambda x: x.timestamp, reverse=True)
            return evts[:50]

    def get_issue(self, id: str) -> Issue | None:
        with self._lock:
            return self._issues.get(id)

    def counts(self, stack: str | None = None) -> dict:
        with self._lock:
            issues = [i for i in self._issues.values()
                      if stack is None or stack in (i.tags or [])]
            return {
                "issue_count": sum(1 for i in issues if i.severity == 'critical'),
                "warn_count":  sum(1 for i in issues if i.severity == 'warn'),
            }

# Singleton
bus = EventBus()
