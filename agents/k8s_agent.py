"""
agents/k8s_agent.py
────────────────────
Full KubernetesAgent implementing all five data streams from the diagram:

  ┌─────────────────────────────────────────────────────────┐
  │               Kubernetes API server                      │
  │         REST · Watch · WebSocket streams                 │
  └──┬──────────┬──────────┬──────────┬──────────┬──────────┘
     │          │          │          │          │
  Pods &    Nodes &   Events &   Metrics    Container
 workloads  resources conditions  server      logs
     │          │          │          │          │
  └──────────────────────────────────────────────────────────┘
                           │
              K8s agent normaliser
          (maps to InfraEvent schema)
                           │
        Shared event bus → orchestrator + Linux agent
"""

from __future__ import annotations
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import time
import threading
import logging
from kubernetes.client.rest import ApiException

from core.event         import InfraEvent, EventBus
from agents.k8s_connection import K8sConnection

log = logging.getLogger(__name__)

# ── thresholds & config ───────────────────────────────────────────────────────
RESTART_WARN        = 3
RESTART_CRITICAL    = 8
NODE_POLL_SEC       = 30
METRICS_POLL_SEC    = 20
WATCH_TIMEOUT_SEC   = 300
LOG_TAIL_DEADLINE   = 90      # seconds before log-tail thread auto-stops

# K8s Warning event reason → InfraMind severity
REASON_SEVERITY: dict[str, str] = {
    "OOMKilling"           : "critical",
    "OOMKilled"            : "critical",
    "BackOff"              : "warn",
    "CrashLoopBackOff"     : "critical",
    "Evicted"              : "critical",
    "FailedScheduling"     : "warn",
    "NodeNotReady"         : "critical",
    "Unhealthy"            : "warn",
    "FailedMount"          : "warn",
    "ImagePullBackOff"     : "warn",
    "ErrImagePull"         : "warn",
    "PreemptingForPriority": "warn",
    "NodeHasDiskPressure"  : "warn",
    "NodeHasMemoryPressure": "warn",
    "NodeHasPIDPressure"   : "warn",
}

# Log patterns that always generate a critical event
CRITICAL_LOG_PATTERNS = [
    "OOM", "out of memory", "FATAL", "panic:",
    "Traceback (most recent",
    "java.lang.OutOfMemoryError",
    "connection refused",
    "context deadline exceeded",
    "too many open files",
    "no space left on device",
    "segfault",
    "killed process",
]


class KubernetesAgent:
    """
    Connects to K8s API server and publishes normalised InfraEvents
    for all five data streams shown in the architecture diagram.
    """

    SOURCE = "k8s_agent"
    TIER   = "container"

    def __init__(
        self,
        bus          : EventBus,
        kubeconfig   : str | None = None,
        context      : str | None = None,
        bearer_token : str | None = None,
        api_server   : str | None = None,
        verify_ssl   : bool       = True,
    ) -> None:
        self.bus      = bus
        self.conn     = K8sConnection(
            kubeconfig   = kubeconfig,
            context      = context,
            bearer_token = bearer_token,
            api_server   = api_server,
            verify_ssl   = verify_ssl,
        )
        self._running = False
        self._threads : list[threading.Thread] = []

    # ══════════════════════════════════════════════════════════════════════════
    # Public API
    # ══════════════════════════════════════════════════════════════════════════

    def start(self) -> None:
        """Connect to the API server and launch all watcher/poller threads."""
        log.info("KubernetesAgent: connecting…")
        self.conn.connect()
        log.info("Auth mode: %s", self.conn.auth_mode)
        self._running = True

        for name, fn in [
            ("k8s:stream1-pods",    self._stream_pods_workloads),
            ("k8s:stream2-nodes",   self._stream_nodes_resources),
            ("k8s:stream3-events",  self._stream_events_conditions),
            ("k8s:stream4-metrics", self._stream_metrics_server),
        ]:
            t = threading.Thread(target=fn, name=name, daemon=True)
            t.start()
            self._threads.append(t)
            log.info("  ↳ started %s", name)

    def stop(self) -> None:
        self._running = False
        log.info("KubernetesAgent: stop requested")

    # ══════════════════════════════════════════════════════════════════════════
    # Private: emit helper
    # ══════════════════════════════════════════════════════════════════════════

    def _emit(
        self,
        severity : str,
        entity   : str,
        metric   : str,
        value    : float,
        tags     : list[str],
        raw      : dict,
    ) -> None:
        self.bus.publish(InfraEvent(
            source_agent = self.SOURCE,
            tier         = self.TIER,
            severity     = severity,
            entity       = entity,
            metric       = metric,
            value        = value,
            tags         = tags,
            raw          = raw,
        ))

    # ══════════════════════════════════════════════════════════════════════════
    # STREAM 1 — Pods & workloads
    # phase · restarts · image · namespace · readiness probe
    # deploy · RS · DS · StatefulSet · Jobs
    # ══════════════════════════════════════════════════════════════════════════

    def _stream_pods_workloads(self) -> None:
        """Watch pod ADD/MODIFY/DELETE events across all namespaces."""
        while self._running:
            w = self.conn.watcher()
            try:
                for raw in w.stream(
                    self.conn.core_v1.list_pod_for_all_namespaces,
                    timeout_seconds=WATCH_TIMEOUT_SEC,
                ):
                    if not self._running:
                        break
                    self._handle_pod(raw)
            except Exception as exc:
                log.warning("stream1-pods reconnect: %s", exc)
                time.sleep(5)

    def _handle_pod(self, raw_event: dict) -> None:
        action = raw_event["type"]              # ADDED | MODIFIED | DELETED
        pod    = raw_event["object"]
        status = pod.status
        spec   = pod.spec
        meta   = pod.metadata

        ns     = meta.namespace or "default"
        name   = meta.name
        node   = (spec.node_name or "unscheduled") if spec else "unscheduled"
        phase  = (status.phase  or "Unknown")     if status else "Unknown"
        entity = f"pod/{ns}/{name}"

        base_tags = [
            f"ns:{ns}", f"node:{node}",
            f"phase:{phase}", f"action:{action}",
        ]

        cs_list  = (status.container_statuses or []) if status else []
        restarts = sum(cs.restart_count or 0 for cs in cs_list)

        # ── restart count ──────────────────────────────────────────────────
        if restarts >= RESTART_CRITICAL:
            self._emit("critical", entity, "restart_count", restarts,
                       base_tags + ["reason:high_restarts"],
                       {"restarts": restarts, "phase": phase})
        elif restarts >= RESTART_WARN:
            self._emit("warn", entity, "restart_count", restarts,
                       base_tags + ["reason:restarts"],
                       {"restarts": restarts, "phase": phase})

        # ── phase failures ─────────────────────────────────────────────────
        if phase in ("Failed", "Unknown"):
            msg = (status.message or "") if status else ""
            self._emit("critical", entity, "pod_phase", 0,
                       base_tags + [f"reason:{phase.lower()}"],
                       {"phase": phase, "message": msg})

        # ── per-container state ────────────────────────────────────────────
        for cs in cs_list:
            if not cs.state:
                continue

            waiting = cs.state.waiting
            if waiting and waiting.reason in REASON_SEVERITY:
                sev = REASON_SEVERITY[waiting.reason]
                self._emit(sev, f"{entity}/c/{cs.name}",
                           "container_state", cs.restart_count or 0,
                           base_tags + [
                               f"reason:{waiting.reason}",
                               f"container:{cs.name}",
                           ],
                           {"reason": waiting.reason,
                            "message": waiting.message or ""})
                if waiting.reason == "CrashLoopBackOff":
                    self._spawn_log_tail(ns, name, cs.name)

            terminated = cs.state.terminated
            if terminated and (terminated.exit_code or 0) != 0:
                self._emit("warn", f"{entity}/c/{cs.name}",
                           "exit_code", terminated.exit_code,
                           base_tags + [
                               f"exit_code:{terminated.exit_code}",
                               f"container:{cs.name}",
                               f"reason:{terminated.reason or 'unknown'}",
                           ],
                           {"exit_code": terminated.exit_code,
                            "reason"   : terminated.reason or ""})

        # ── readiness probe failures ───────────────────────────────────────
        conditions = (status.conditions or []) if status else []
        for cond in conditions:
            if cond.type == "Ready" and cond.status == "False":
                self._emit("warn", entity, "readiness_probe", 0,
                           base_tags + ["reason:probe_failing"],
                           {"message": cond.message or ""})

        # ── emit info-level baseline for healthy running pods ──────────────
        if phase == "Running" and restarts == 0:
            self._emit("info", entity, "pod_running", 1,
                       base_tags, {"phase": phase, "restarts": restarts})

    # ══════════════════════════════════════════════════════════════════════════
    # STREAM 2 — Nodes & resources
    # allocatable CPU · allocatable mem · node conditions · taints · labels
    # disk pressure
    # ══════════════════════════════════════════════════════════════════════════

    def _stream_nodes_resources(self) -> None:
        """Poll node conditions every NODE_POLL_SEC seconds."""
        while self._running:
            try:
                nodes = self.conn.core_v1.list_node()
                for node in nodes.items:
                    self._handle_node(node)
            except Exception as exc:
                log.warning("stream2-nodes error: %s", exc)
            time.sleep(NODE_POLL_SEC)

    def _handle_node(self, node) -> None:
        name        = node.metadata.name
        conditions  = {c.type: c.status for c in (node.status.conditions or [])}
        allocatable = node.status.allocatable or {}
        taints      = [t.key for t in (node.spec.taints or [])]
        labels      = node.metadata.labels or {}
        zone        = labels.get("topology.kubernetes.io/zone", "unknown")

        base_tags = [f"node:{name}", f"zone:{zone}"]

        # ── pressure conditions ────────────────────────────────────────────
        for cond, sev in [
            ("MemoryPressure", "critical"),
            ("DiskPressure",   "warn"),
            ("PIDPressure",    "warn"),
        ]:
            if conditions.get(cond) == "True":
                self._emit(sev, f"node/{name}", "node_pressure", 1,
                           base_tags + [f"condition:{cond}"],
                           {"condition"  : cond,
                            "allocatable": {k: str(v) for k, v in allocatable.items()},
                            "taints"     : taints})

        # ── node not ready ─────────────────────────────────────────────────
        if conditions.get("Ready") == "False":
            self._emit("critical", f"node/{name}", "node_not_ready", 1,
                       base_tags + ["reason:NotReady"],
                       {"conditions": conditions, "taints": taints})

        # ── node ready (baseline info) ─────────────────────────────────────
        if conditions.get("Ready") == "True":
            cpu_alloc = _parse_cpu(str(allocatable.get("cpu", "0")))
            mem_alloc = _parse_mem(str(allocatable.get("memory", "0")))
            self._emit("info", f"node/{name}", "node_ready", 1,
                       base_tags,
                       {"cpu_alloc_m": cpu_alloc,
                        "mem_alloc_mi": round(mem_alloc, 1),
                        "conditions"  : conditions})

    # ══════════════════════════════════════════════════════════════════════════
    # STREAM 3 — Events & conditions
    # OOMKilled · CrashLoopBackOff · ImagePullBackOff · Evicted
    # FailedScheduling
    # ══════════════════════════════════════════════════════════════════════════

    def _stream_events_conditions(self) -> None:
        """Stream Kubernetes Warning events — the richest diagnostic signal."""
        while self._running:
            w = self.conn.watcher()
            try:
                for raw in w.stream(
                    self.conn.core_v1.list_event_for_all_namespaces,
                    timeout_seconds=WATCH_TIMEOUT_SEC,
                ):
                    if not self._running:
                        break
                    obj = raw["object"]
                    if obj.type != "Warning":
                        continue
                    self._handle_k8s_event(obj)
            except Exception as exc:
                log.warning("stream3-events reconnect: %s", exc)
                time.sleep(5)

    def _handle_k8s_event(self, obj) -> None:
        reason  = obj.reason  or "Unknown"
        ns      = obj.metadata.namespace or "default"
        inv     = obj.involved_object
        count   = obj.count or 1
        message = (obj.message or "")[:300]
        sev     = REASON_SEVERITY.get(reason, "warn")

        self._emit(sev,
                   f"{inv.kind}/{inv.name}",
                   "k8s_event",
                   count,
                   [f"reason:{reason}", f"ns:{ns}", f"kind:{inv.kind}"],
                   {"reason" : reason,
                    "message": message,
                    "count"  : count,
                    "first"  : str(obj.first_timestamp),
                    "last"   : str(obj.last_timestamp)})

    # ══════════════════════════════════════════════════════════════════════════
    # STREAM 4 — Metrics server
    # CPU usage % · memory bytes · req vs limit · throttling % · HPA triggers
    # ══════════════════════════════════════════════════════════════════════════

    def _stream_metrics_server(self) -> None:
        """Poll metrics-server every METRICS_POLL_SEC seconds."""
        while self._running:
            self._collect_pod_metrics()
            self._collect_node_metrics()
            self._collect_hpa()
            time.sleep(METRICS_POLL_SEC)

    def _collect_pod_metrics(self) -> None:
        try:
            result = self.conn.custom.list_cluster_custom_object(
                "metrics.k8s.io", "v1beta1", "pods")
            for item in result.get("items", []):
                ns   = item["metadata"]["namespace"]
                name = item["metadata"]["name"]
                for c in item.get("containers", []):
                    cpu_m  = _parse_cpu(c["usage"].get("cpu",    "0"))
                    mem_mi = _parse_mem(c["usage"].get("memory", "0"))
                    cname  = c["name"]
                    self._emit("info",
                               f"pod/{ns}/{name}/c/{cname}",
                               "cpu_millicores", round(cpu_m, 2),
                               [f"ns:{ns}", f"container:{cname}"],
                               {"cpu_m": round(cpu_m, 2),
                                "mem_mi": round(mem_mi, 1)})
                    self._emit("info",
                               f"pod/{ns}/{name}/c/{cname}",
                               "memory_mib", round(mem_mi, 1),
                               [f"ns:{ns}", f"container:{cname}"],
                               {"cpu_m": round(cpu_m, 2),
                                "mem_mi": round(mem_mi, 1)})
        except ApiException as exc:
            if exc.status == 404:
                log.debug("metrics-server not installed — pod metrics skipped")
            else:
                log.warning("pod metrics ApiException: %s", exc.status)
        except Exception as exc:
            log.debug("pod metrics: %s", exc)

    def _collect_node_metrics(self) -> None:
        try:
            result = self.conn.custom.list_cluster_custom_object(
                "metrics.k8s.io", "v1beta1", "nodes")
            for item in result.get("items", []):
                name   = item["metadata"]["name"]
                cpu_m  = _parse_cpu(item["usage"].get("cpu",    "0"))
                mem_mi = _parse_mem(item["usage"].get("memory", "0"))

                self._emit("info", f"node/{name}", "cpu_millicores",
                           round(cpu_m, 2), [f"node:{name}"],
                           {"cpu_m": round(cpu_m, 2),
                            "mem_mi": round(mem_mi, 1)})

                # check against allocatable
                cap = self._node_capacity(name)
                if cap and cap["mem_mi"] > 0:
                    pct = round(mem_mi / cap["mem_mi"] * 100, 1)
                    sev = "critical" if pct > 90 else "warn" if pct > 80 else "info"
                    self._emit(sev, f"node/{name}", "memory_pct", pct,
                               [f"node:{name}", f"reason:mem_{sev}"],
                               {"mem_pct": pct,
                                "mem_mi" : round(mem_mi, 1),
                                "cap_mi" : round(cap["mem_mi"], 1)})
        except ApiException as exc:
            if exc.status == 404:
                log.debug("metrics-server not installed — node metrics skipped")
        except Exception as exc:
            log.debug("node metrics: %s", exc)

    def _collect_hpa(self) -> None:
        """Detect HPA scaling triggers."""
        try:
            hpas = self.conn.autoscaling.list_horizontal_pod_autoscaler_for_all_namespaces()
            for hpa in hpas.items:
                ns      = hpa.metadata.namespace
                name    = hpa.metadata.name
                current = hpa.status.current_replicas or 0
                desired = hpa.status.desired_replicas or 0
                maximum = hpa.spec.max_replicas or 0
                if desired > current:
                    self._emit("warn",
                               f"hpa/{ns}/{name}",
                               "hpa_scale_up", desired,
                               [f"ns:{ns}", "reason:hpa_trigger"],
                               {"current": current,
                                "desired": desired,
                                "max"    : maximum})
                if current >= maximum:
                    self._emit("warn",
                               f"hpa/{ns}/{name}",
                               "hpa_at_max", current,
                               [f"ns:{ns}", "reason:hpa_maxed"],
                               {"current": current, "max": maximum})
        except Exception as exc:
            log.debug("hpa collect: %s", exc)

    # ══════════════════════════════════════════════════════════════════════════
    # STREAM 5 — Container logs (spawned on-demand for crashing containers)
    # stdout/stderr · previous (crash) · tail-f stream · error patterns
    # OOM messages
    # ══════════════════════════════════════════════════════════════════════════

    def _spawn_log_tail(self, ns: str, pod: str, container: str) -> None:
        """
        Tail previous-crash logs for a CrashLooping container.
        Emits critical InfraEvents when CRITICAL_LOG_PATTERNS are matched.
        Auto-stops after LOG_TAIL_DEADLINE seconds.
        """
        def _tail() -> None:
            deadline = time.time() + LOG_TAIL_DEADLINE
            try:
                resp = self.conn.core_v1.read_namespaced_pod_log(
                    name              = pod,
                    namespace         = ns,
                    container         = container,
                    follow            = True,
                    previous          = True,     # read the crashed container's logs
                    _preload_content  = False,
                )
                for raw_line in resp.stream(amt=None):
                    if time.time() > deadline or not self._running:
                        break
                    line = raw_line.decode("utf-8", errors="replace").strip()
                    for pat in CRITICAL_LOG_PATTERNS:
                        if pat.lower() in line.lower():
                            self._emit("critical",
                                       f"pod/{ns}/{pod}/c/{container}",
                                       "log_error", 1,
                                       [f"ns:{ns}",
                                        f"pattern:{pat}",
                                        f"container:{container}"],
                                       {"line"   : line[:300],
                                        "pattern": pat})
                            break
            except Exception as exc:
                log.debug("log-tail %s/%s/%s: %s", ns, pod, container, exc)

        t = threading.Thread(
            target=_tail,
            name=f"k8s:log:{ns}/{pod}/{container}",
            daemon=True,
        )
        t.start()

    # ── utility ───────────────────────────────────────────────────────────────
    def _node_capacity(self, node_name: str) -> dict | None:
        try:
            node = self.conn.core_v1.read_node(node_name)
            alloc = node.status.allocatable or {}
            return {
                "cpu_m" : _parse_cpu(str(alloc.get("cpu",    "0"))),
                "mem_mi": _parse_mem(str(alloc.get("memory", "0"))),
            }
        except Exception:
            return None


# ── unit converters ───────────────────────────────────────────────────────────

def _parse_cpu(s: str) -> float:
    """K8s CPU string → millicores.  '250m'→250  '2'→2000  '500n'→0.0005"""
    if not s or s == "0":
        return 0.0
    s = s.strip()
    if s.endswith("m"):  return float(s[:-1])
    if s.endswith("n"):  return float(s[:-1]) / 1_000_000
    return float(s) * 1000

def _parse_mem(s: str) -> float:
    """K8s memory string → MiB.  '128Mi'→128  '1Gi'→1024  '512Ki'→0.5"""
    if not s or s == "0":
        return 0.0
    s = s.strip()
    for suf, fac in [
        ("Ki", 1/1024), ("Mi", 1),   ("Gi", 1024),
        ("Ti", 1024**2),("K",  1/1024),("M",  1),   ("G", 1024),
    ]:
        if s.endswith(suf):
            return float(s[: -len(suf)]) * fac
    return float(s) / (1024 ** 2)
