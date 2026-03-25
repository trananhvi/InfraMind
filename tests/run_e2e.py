"""
tests/run_e2e.py
─────────────────
End-to-end testbed runner for InfraMind KubernetesAgent POC.

Validates all five data streams from the diagram:
  Stream 1 — Pods & workloads
  Stream 2 — Nodes & resources
  Stream 3 — Events & conditions
  Stream 4 — Metrics server
  Stream 5 — Container logs

Usage (from inframind/ directory):
    python tests/run_e2e.py

Environment variables:
    KUBECONFIG      path to kubeconfig (default: ~/.kube/config)
    K8S_CONTEXT     context name (default: docker-desktop)
    BEARER_TOKEN    Option C bearer token
    API_SERVER      Option C API server URL
    DURATION        seconds to run (default: 150)
    NAMESPACE       namespace to watch (default: inframind-test)
"""

from __future__ import annotations
import os, sys, time, threading, json
from collections import defaultdict
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.event        import EventBus, InfraEvent
from agents.k8s_agent  import KubernetesAgent

# ── config ────────────────────────────────────────────────────────────────────
KUBECONFIG   = os.getenv("KUBECONFIG")
K8S_CONTEXT  = os.getenv("K8S_CONTEXT",  "docker-desktop")
BEARER_TOKEN = os.getenv("BEARER_TOKEN")
API_SERVER   = os.getenv("API_SERVER")
DURATION     = int(os.getenv("DURATION",  "150"))
NAMESPACE    = os.getenv("NAMESPACE",     "inframind-test")

import logging
logging.basicConfig(level=logging.WARNING,
                    format="%(levelname)s %(name)s %(message)s")
logging.getLogger("agents").setLevel(logging.INFO)

# ── expected scenario → metric detections ────────────────────────────────────
SCENARIOS = {
    "S1-healthy"    : ("test-s1-healthy",     ["pod_running"],
                       "Stream 1 — healthy pod baseline"),
    "S2-crashloop"  : ("test-s2-crashloop",   ["restart_count","container_state","log_error"],
                       "Stream 1+3+5 — CrashLoopBackOff + log errors"),
    "S3-oomkill"    : ("test-s3-oomkill",     ["exit_code","k8s_event"],
                       "Stream 1+3 — OOMKilled exit_code=137"),
    "S4-badimage"   : ("test-s4-badimage",    ["container_state","k8s_event"],
                       "Stream 1+3 — ImagePullBackOff"),
    "S5-unsched"    : ("test-s5-unschedulable",["k8s_event"],
                       "Stream 3 — FailedScheduling"),
    "S6-cpustress"  : ("test-s6-cpustress",   ["cpu_millicores"],
                       "Stream 4 — high CPU metrics"),
    "S7-memstress"  : ("test-s7-memstress",   ["memory_mib"],
                       "Stream 4 — high memory metrics"),
    "S8-logerrors"  : ("test-s8-logerrors",   ["log_error"],
                       "Stream 5 — log error pattern match"),
    "S9-deploy"     : ("test-s9-deployment",  ["pod_running"],
                       "Stream 1 — Deployment 3 replicas"),
    "S10-probe"     : ("test-s10-badprobe",   ["readiness_probe"],
                       "Stream 1 — failing readiness probe"),
}


# ── tracker ───────────────────────────────────────────────────────────────────
class Tracker:
    def __init__(self) -> None:
        self._lock       = threading.Lock()
        self.all         : list[InfraEvent]           = []
        self.by_scenario : dict[str,list[InfraEvent]] = defaultdict(list)
        self.by_metric   : dict[str,int]              = defaultdict(int)
        self.by_sev      : dict[str,int]              = defaultdict(int)

    def on_event(self, evt: InfraEvent) -> None:
        with self._lock:
            self.all.append(evt)
            self.by_metric[evt.metric] += 1
            self.by_sev[evt.severity]  += 1
            # map to scenario by entity substring
            for sid, (pod_substr, metrics, _) in SCENARIOS.items():
                if pod_substr in evt.entity or pod_substr.replace("test-","") in evt.entity:
                    self.by_scenario[sid].append(evt)

    def scenario_hit(self, sid: str) -> bool:
        pod_substr, required_metrics, _ = SCENARIOS[sid]
        evts = self.by_scenario.get(sid, [])
        found_metrics = {e.metric for e in evts}
        return any(m in found_metrics for m in required_metrics)

    def snapshot(self):
        with self._lock:
            return (list(self.all), dict(self.by_sev),
                    dict(self.by_metric), {k: list(v) for k,v in self.by_scenario.items()})


# ── dashboard ─────────────────────────────────────────────────────────────────
CLEAR = "\033[2J\033[H"
GREEN = "\033[92m"
RED   = "\033[91m"
YEL   = "\033[93m"
CYN   = "\033[96m"
RST   = "\033[0m"
BOLD  = "\033[1m"

def render(tracker: Tracker, elapsed: int, auth_mode: str) -> str:
    all_evts, by_sev, by_metric, _ = tracker.snapshot()
    total    = len(all_evts)
    crit     = by_sev.get("critical", 0)
    warn     = by_sev.get("warn",     0)
    info     = by_sev.get("info",     0)
    pct      = min(elapsed / DURATION, 1.0)
    bar_w    = 36
    filled   = int(bar_w * pct)
    bar      = "█" * filled + "░" * (bar_w - filled)
    passes   = sum(1 for sid in SCENARIOS if tracker.scenario_hit(sid))

    lines = [
        f"{BOLD}{CYN}{'═'*64}{RST}",
        f"{BOLD}  InfraMind — K8s Agent E2E Testbed   POC{RST}",
        f"{'═'*64}",
        f"  Auth    : {auth_mode}",
        f"  NS      : {NAMESPACE}",
        f"  Progress: [{CYN}{bar}{RST}] {elapsed}s / {DURATION}s",
        "",
        f"  {BOLD}Events captured: {total:4d}{RST}   "
        f"{RED}✖ critical:{crit:3d}{RST}  "
        f"{YEL}! warn:{warn:3d}{RST}  "
        f"· info:{info:3d}",
        "",
        f"  {BOLD}Scenario detection  ({passes}/{len(SCENARIOS)} passing){RST}",
    ]

    for sid, (pod, metrics, desc) in SCENARIOS.items():
        hit   = tracker.scenario_hit(sid)
        count = len(tracker.by_scenario.get(sid, []))
        icon  = f"{GREEN}✔{RST}" if hit else "·"
        color = GREEN if hit else YEL
        lines.append(f"    [{icon}] {color}{sid:15s}{RST}  {desc}  ({count})")

    lines += [
        "",
        f"  {BOLD}Metrics seen:{RST}",
    ]
    for m, cnt in sorted(by_metric.items()):
        lines.append(f"    {m:30s} {cnt:4d}x")

    lines += [
        "",
        f"  {BOLD}Recent warn/critical:{RST}",
    ]
    bad = [e for e in all_evts if e.severity in ("warn","critical")][-6:]
    if not bad:
        lines.append("    (waiting for pods to start...)")
    for e in bad:
        ts   = e.timestamp[11:19]
        sev  = (RED if e.severity=="critical" else YEL) + e.severity[:4] + RST
        lines.append(f"    {ts}  {sev}  {e.entity[:38]:38s}  {e.metric}")

    lines += [f"{'═'*64}", "  Ctrl+C to stop and see final report"]
    return "\n".join(lines)


def final_report(tracker: Tracker, elapsed: int) -> None:
    all_evts, by_sev, by_metric, _ = tracker.snapshot()
    passes  = sum(1 for sid in SCENARIOS if tracker.scenario_hit(sid))
    total   = len(all_evts)

    print(f"\n{BOLD}{'═'*64}{RST}")
    print(f"{BOLD}  FINAL TEST REPORT — InfraMind K8s Agent POC{RST}")
    print(f"{'═'*64}")
    print(f"  Duration : {elapsed}s")
    print(f"  Events   : {total}  "
          f"(critical:{by_sev.get('critical',0)}  "
          f"warn:{by_sev.get('warn',0)}  "
          f"info:{by_sev.get('info',0)})")
    print(f"  Scenarios: {passes}/{len(SCENARIOS)} passing\n")

    for sid, (pod, req_metrics, desc) in SCENARIOS.items():
        hit    = tracker.scenario_hit(sid)
        evts   = tracker.by_scenario.get(sid, [])
        status = f"{GREEN}PASS{RST}" if hit else f"{RED}MISS{RST}"
        print(f"  [{status}]  {sid:16s}  {desc}")
        if hit:
            sample = evts[-1]
            print(f"           ↳ last: {sample.metric}={sample.value}  "
                  f"tags={sample.tags[:2]}")
        else:
            print(f"           ↳ expected one of: {req_metrics}")

    print(f"\n  {BOLD}All metrics observed:{RST}")
    for m in sorted(by_metric):
        print(f"    • {m}")

    print(f"\n{'═'*64}")
    if passes == len(SCENARIOS):
        print(f"  {GREEN}{BOLD}★  ALL SCENARIOS PASSING — agent is working correctly!{RST}")
    elif passes >= len(SCENARIOS) * 0.7:
        print(f"  {YEL}✔  MOSTLY PASSING ({passes}/{len(SCENARIOS)}) — see MISS rows above.{RST}")
    else:
        print(f"  {RED}✖  LOW DETECTION ({passes}/{len(SCENARIOS)})")
        print(f"     Check: kubectl get pods -n {NAMESPACE}{RST}")
    print(f"{'═'*64}\n")


# ── main ──────────────────────────────────────────────────────────────────────
def main() -> None:
    print(f"\n{BOLD}{CYN}  InfraMind K8s Agent — E2E Testbed Runner{RST}")
    print(f"  Context  : {K8S_CONTEXT}")
    print(f"  Namespace: {NAMESPACE}")
    print(f"  Duration : {DURATION}s")
    print()
    print("  Prerequisites:")
    print(f"    kubectl apply -f k8s/testbed.yaml")
    print()
    input("  Press ENTER to start ›")

    bus     = EventBus()
    tracker = Tracker()
    bus.subscribe(tracker.on_event)

    agent = KubernetesAgent(
        bus          = bus,
        kubeconfig   = KUBECONFIG,
        context      = K8S_CONTEXT,
        bearer_token = BEARER_TOKEN,
        api_server   = API_SERVER,
    )

    print("\n  Connecting to Kubernetes API server...")
    agent.start()
    auth = agent.conn.auth_mode
    print(f"  Connected  [{auth}]\n")

    start = time.time()
    try:
        while True:
            elapsed = int(time.time() - start)
            print(CLEAR + render(tracker, elapsed, auth), flush=True)
            if elapsed >= DURATION:
                break
            time.sleep(2)
    except KeyboardInterrupt:
        pass
    finally:
        agent.stop()
        final_report(tracker, int(time.time() - start))


if __name__ == "__main__":
    main()
