"""
agents/k8s_agent.py  —  Kubernetes monitoring agent
"""
from __future__ import annotations
import time, threading, logging
from kubernetes import client, config, watch
from kubernetes.client.rest import ApiException
from core.models import InfraEvent, bus
from core import config_store

log = logging.getLogger(__name__)

RESTART_WARN     = 3
RESTART_CRITICAL = 8
NODE_POLL_SEC    = 30
METRICS_POLL_SEC = 20
WATCH_TIMEOUT    = 300

K8S_SEVERITY = {
    "OOMKilling": "critical", "OOMKilled": "critical",
    "BackOff": "warn", "CrashLoopBackOff": "critical",
    "Evicted": "critical", "FailedScheduling": "warn",
    "NodeNotReady": "critical", "Unhealthy": "warn",
    "FailedMount": "warn", "ImagePullBackOff": "warn",
    "ErrImagePull": "warn", "NodeHasDiskPressure": "warn",
    "NodeHasMemoryPressure": "warn",
}

def _emit(sev, entity, metric, value, tags, raw):
    bus.publish(InfraEvent(
        source_agent="k8s_agent", tier="container",
        severity=sev, entity=entity, metric=metric,
        value=value, tags=["stack:k8s"] + tags, raw=raw,
    ))

def _parse_cpu(s: str) -> float:
    if not s: return 0.0
    if s.endswith("m"): return float(s[:-1])
    if s.endswith("n"): return float(s[:-1]) / 1_000_000
    return float(s) * 1000

def _parse_mem(s: str) -> float:
    if not s: return 0.0
    for suf, fac in [("Ki",1/1024),("Mi",1),("Gi",1024),("Ti",1024**2),("K",1/1024),("M",1),("G",1024)]:
        if s.endswith(suf): return float(s[:-len(suf)]) * fac
    return float(s) / (1024**2)

class KubernetesAgent:
    STACK = "k8s"

    def __init__(self):
        self._running  = False
        self._conn_ok  = False
        self._core     = None
        self._apps     = None
        self._custom   = None

    def start(self) -> bool:
        cfg = config_store.get_config(self.STACK)
        fields = cfg.get("fields", {})
        try:
            kc  = fields.get("kubeconfig") or None
            ctx = fields.get("context")    or "docker-desktop"
            try:
                config.load_incluster_config()
            except config.ConfigException:
                config.load_kube_config(config_file=kc, context=ctx)

            self._core   = client.CoreV1Api()
            self._apps   = client.AppsV1Api()
            self._custom = client.CustomObjectsApi()

            # smoke test
            self._core.list_namespace()
            self._conn_ok = True
            config_store.set_status(self.STACK, "connected", "Kubernetes API reachable")
            log.info("K8s agent: connected")
        except Exception as e:
            config_store.set_status(self.STACK, "error", str(e)[:200])
            log.warning(f"K8s agent: connect failed — {e}")
            return False

        self._running = True
        for name, fn in [
            ("k8s:pods",    self._watch_pods),
            ("k8s:events",  self._watch_events),
            ("k8s:nodes",   self._poll_nodes),
            ("k8s:metrics", self._poll_metrics),
        ]:
            t = threading.Thread(target=fn, name=name, daemon=True)
            t.start()
        return True

    def stop(self):
        self._running = False

    def test_connection(self) -> tuple[bool, str]:
        cfg    = config_store.get_config(self.STACK)
        fields = cfg.get("fields", {})
        try:
            kc  = fields.get("kubeconfig") or None
            ctx = fields.get("context") or "docker-desktop"
            try:
                config.load_incluster_config()
            except config.ConfigException:
                config.load_kube_config(config_file=kc, context=ctx)
            v1 = client.CoreV1Api()
            ns = [n.metadata.name for n in v1.list_namespace().items]
            pods = v1.list_pod_for_all_namespaces()
            config_store.set_status(self.STACK, "connected",
                f"Connected · {len(ns)} namespaces · {len(pods.items)} pods")
            return True, f"Connected · {len(ns)} namespaces · {len(pods.items)} pods"
        except Exception as e:
            config_store.set_status(self.STACK, "error", str(e)[:200])
            return False, str(e)[:200]

    # ── watchers ──────────────────────────────────────────────────────────────
    def _watch_pods(self):
        while self._running:
            w = watch.Watch()
            try:
                for raw in w.stream(self._core.list_pod_for_all_namespaces, timeout_seconds=WATCH_TIMEOUT):
                    if not self._running: break
                    self._handle_pod(raw)
            except Exception as e:
                log.debug(f"pod-watch: {e}")
                time.sleep(5)

    def _handle_pod(self, raw):
        action = raw["type"]
        pod    = raw["object"]
        ns     = pod.metadata.namespace or "default"
        name   = pod.metadata.name
        node   = (pod.spec.node_name or "unscheduled") if pod.spec else "unscheduled"
        phase  = (pod.status.phase or "Unknown") if pod.status else "Unknown"
        entity = f"pod/{ns}/{name}"
        base   = [f"ns:{ns}", f"node:{node}", f"phase:{phase}"]

        cs_list  = (pod.status.container_statuses or []) if pod.status else []
        restarts = sum(cs.restart_count or 0 for cs in cs_list)

        if restarts >= RESTART_CRITICAL:
            _emit("critical", entity, "restart_count", restarts, base+["reason:high_restarts"], {"restarts": restarts, "phase": phase})
        elif restarts >= RESTART_WARN:
            _emit("warn", entity, "restart_count", restarts, base+["reason:restarts"], {"restarts": restarts, "phase": phase})

        if phase in ("Failed", "Unknown"):
            msg = (pod.status.message or "") if pod.status else ""
            _emit("critical", entity, "pod_phase", 0, base+[f"reason:{phase.lower()}"], {"phase": phase, "msg": msg})

        for cs in cs_list:
            if not cs.state: continue
            w = cs.state.waiting
            if w and w.reason in K8S_SEVERITY:
                sev = K8S_SEVERITY[w.reason]
                _emit(sev, f"{entity}/c/{cs.name}", "container_state", cs.restart_count or 0,
                      base+[f"reason:{w.reason}", f"container:{cs.name}"],
                      {"reason": w.reason, "msg": w.message or ""})
            t = cs.state.terminated
            if t and (t.exit_code or 0) != 0:
                _emit("warn", f"{entity}/c/{cs.name}", "exit_code", t.exit_code,
                      base+[f"exit:{t.exit_code}"], {"exit_code": t.exit_code, "reason": t.reason or ""})

    def _watch_events(self):
        while self._running:
            w = watch.Watch()
            try:
                for raw in w.stream(self._core.list_event_for_all_namespaces, timeout_seconds=WATCH_TIMEOUT):
                    if not self._running: break
                    obj = raw["object"]
                    if obj.type != "Warning": continue
                    reason = obj.reason or "Unknown"
                    sev    = K8S_SEVERITY.get(reason, "warn")
                    ns     = obj.metadata.namespace or "default"
                    inv    = obj.involved_object
                    _emit(sev, f"{inv.kind}/{inv.name}", "k8s_event", obj.count or 1,
                          [f"reason:{reason}", f"ns:{ns}"],
                          {"reason": reason, "msg": (obj.message or "")[:200], "count": obj.count})
            except Exception as e:
                log.debug(f"event-watch: {e}")
                time.sleep(5)

    def _poll_nodes(self):
        while self._running:
            try:
                for node in self._core.list_node().items:
                    name  = node.metadata.name
                    conds = {c.type: c.status for c in (node.status.conditions or [])}
                    for cond, sev in [("MemoryPressure","critical"),("DiskPressure","warn"),("PIDPressure","warn")]:
                        if conds.get(cond) == "True":
                            _emit(sev, f"node/{name}", "node_pressure", 1,
                                  [f"node:{name}", f"cond:{cond}"], {"condition": cond})
                    if conds.get("Ready") == "False":
                        _emit("critical", f"node/{name}", "node_not_ready", 1,
                              [f"node:{name}"], {"conditions": conds})
            except Exception as e:
                log.debug(f"node-poll: {e}")
            time.sleep(NODE_POLL_SEC)

    def _poll_metrics(self):
        while self._running:
            try:
                result = self._custom.list_cluster_custom_object("metrics.k8s.io","v1beta1","pods")
                for item in result.get("items", []):
                    ns   = item["metadata"]["namespace"]
                    name = item["metadata"]["name"]
                    for c in item.get("containers", []):
                        cpu = _parse_cpu(c["usage"].get("cpu","0"))
                        mem = _parse_mem(c["usage"].get("memory","0"))
                        _emit("info", f"pod/{ns}/{name}/c/{c['name']}", "cpu_millicores",
                              round(cpu,1), [f"ns:{ns}"], {"cpu_m": cpu, "mem_mi": round(mem,1)})
            except ApiException as e:
                if e.status != 404: log.debug(f"metrics: {e.status}")
            except Exception as e:
                log.debug(f"metrics-poll: {e}")
            time.sleep(METRICS_POLL_SEC)

    def get_dashboard(self) -> dict:
        """Return dashboard data dict for the API."""
        from datetime import datetime, timezone
        if not self._conn_ok or not self._core:
            return {"metrics": {}, "issues": [], "healthy": [], "history": []}

        try:
            pods  = self._core.list_pod_for_all_namespaces().items
            nodes = self._core.list_node().items

            running = sum(1 for p in pods if p.status and p.status.phase == "Running")
            failing = sum(1 for p in pods if p.status and p.status.phase in ("Failed","Unknown"))
            total   = len(pods)
            restarts_total = sum(
                cs.restart_count or 0
                for p in pods
                for cs in (p.status.container_statuses or []) if p.status
            )

            metrics = {
                "pods_running":   f"{running}/{total}",
                "nodes_ready":    f"{sum(1 for n in nodes if any(c.type=='Ready' and c.status=='True' for c in (n.status.conditions or [])))}/{len(nodes)}",
                "restarts_1h":    restarts_total,
                "failing_pods":   failing,
            }

            all_issues = [i.to_dict() for i in bus.issues() if "stack:k8s" in (i.tags or [])]
            healthy = [
                {"name": p.metadata.name, "value": f"Running · 0 restarts"}
                for p in pods
                if p.status and p.status.phase == "Running"
                and all((cs.restart_count or 0) == 0 for cs in (p.status.container_statuses or []))
            ][:10]

            # simple history: use recent info events
            history = [
                {"t": e.timestamp[11:19], "v": e.value}
                for e in bus.recent(60)
                if e.source_agent == "k8s_agent" and e.metric == "cpu_millicores"
            ][-30:]

            return {"metrics": metrics, "issues": all_issues, "healthy": healthy, "history": history}
        except Exception as e:
            log.warning(f"k8s dashboard: {e}")
            return {"metrics": {}, "issues": [], "healthy": [], "history": []}


k8s_agent = KubernetesAgent()
