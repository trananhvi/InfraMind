"""
agents/mock_agents.py
─────────────────────
Realistic mock agents for SONiC, Cisco, Linux, Docker.
Each agent emits InfraEvents on a background thread (simulating real polling)
and provides a get_dashboard() method for the API.

Replace each class's _poll() method with real protocol code when ready:
  SONiC  → gNMI + Redis Config DB
  Cisco  → NETCONF / RESTCONF
  Linux  → SSH + /proc + journald
  Docker → Docker Engine API socket
"""
from __future__ import annotations
import time, threading, random, logging
from core.models import InfraEvent, bus
from core        import config_store

log = logging.getLogger(__name__)


# ── Base ──────────────────────────────────────────────────────────────────────
class MockAgent:
    STACK     : str = ""
    SOURCE    : str = ""
    TIER      : str = ""
    POLL_SEC  : int = 30

    def __init__(self):
        self._running = False

    def _emit(self, sev, entity, metric, value, tags, raw):
        bus.publish(InfraEvent(
            source_agent=self.SOURCE, tier=self.TIER,
            severity=sev, entity=entity,
            metric=metric, value=value,
            tags=[f"stack:{self.STACK}"] + tags, raw=raw,
        ))

    def start(self) -> bool:
        cfg    = config_store.get_config(self.STACK)
        fields = cfg.get("fields", {})
        host   = fields.get("host", "")
        if not host:
            config_store.set_status(self.STACK, "disconnected", "No host configured")
            return False
        config_store.set_status(self.STACK, "connected", f"Mock connected to {host}")
        self._running = True
        t = threading.Thread(target=self._loop, name=f"{self.STACK}:poll", daemon=True)
        t.start()
        return True

    def stop(self):
        self._running = False

    def test_connection(self) -> tuple[bool, str]:
        cfg    = config_store.get_config(self.STACK)
        fields = cfg.get("fields", {})
        host   = fields.get("host", "")
        if not host:
            return False, "No host configured — fill in the host field first"
        msg = f"Mock: connected to {host} (latency {random.randint(2,12)}ms)"
        config_store.set_status(self.STACK, "connected", msg)
        return True, msg

    def _loop(self):
        while self._running:
            try:
                self._poll()
            except Exception as e:
                log.debug(f"{self.STACK} poll: {e}")
            time.sleep(self.POLL_SEC)

    def _poll(self):
        pass  # override

    def get_dashboard(self) -> dict:
        return {"metrics": {}, "issues": [], "healthy": [], "history": []}


# ── SONiC ─────────────────────────────────────────────────────────────────────
class SONiCAgent(MockAgent):
    STACK  = "sonic"
    SOURCE = "sonic_agent"
    TIER   = "network"
    POLL_SEC = 20

    _iface_loss: dict[str, float] = {}
    _bgp_state:  dict[str, str]   = {}

    def start(self) -> bool:
        ok = super().start()
        if ok:
            # init state
            self._iface_loss = {f"Ethernet{i*4}": round(random.uniform(0, 0.5), 2) for i in range(6)}
            self._iface_loss["Ethernet4"] = round(random.uniform(10, 15), 1)  # pre-broken
            self._bgp_state = {"10.0.0.1": "Established", "10.0.0.2": "Established",
                               "10.0.0.3": "Established", "10.0.0.4": "Established"}
        return ok

    def _poll(self):
        # drift loss values slightly each cycle
        for iface in self._iface_loss:
            drift = random.uniform(-0.5, 0.5)
            self._iface_loss[iface] = max(0, self._iface_loss[iface] + drift)

        for iface, loss in self._iface_loss.items():
            sev = "critical" if loss >= 10 else "warn" if loss >= 5 else "info"
            self._emit(sev, f"switch-01/interface/{iface}", "rx_drop_pct",
                       round(loss, 1), [f"iface:{iface}", "site:dc1"],
                       {"rx_drops_pct": loss, "interface": iface, "speed": "100G",
                        "peer": "host-03" if iface == "Ethernet4" else f"peer-{iface}"})

        # BGP
        for peer, state in self._bgp_state.items():
            sev = "critical" if state != "Established" else "info"
            self._emit(sev, f"switch-01/bgp/{peer}", "bgp_state",
                       1 if state == "Established" else 0,
                       [f"peer:{peer}"], {"state": state, "peer": peer})

        # hw health
        temp = random.uniform(68, 74)
        self._emit("info", "switch-01/asic", "temperature_c", round(temp, 1),
                   ["component:asic"], {"temp_c": temp, "threshold": 80})

        psu_v = random.uniform(11.3, 11.5) if random.random() < .8 else 12.0
        sev   = "warn" if psu_v < 11.8 else "info"
        self._emit(sev, "switch-01/psu/PSU-1", "voltage_v", round(psu_v, 2),
                   ["component:psu"], {"voltage": psu_v, "nominal": 12.0})

    def get_dashboard(self) -> dict:
        cfg    = config_store.get_config(self.STACK)
        status = cfg.get("status", "disconnected")
        if status != "connected":
            return {"metrics": {}, "issues": [], "healthy": [], "history": []}

        issues = [i.to_dict() for i in bus.issues() if "stack:sonic" in (i.tags or [])]
        ok_ifaces = [
            {"name": iface, "value": f"{round(loss,1)}% loss · 100G"}
            for iface, loss in self._iface_loss.items()
            if loss < 5
        ]
        # history: rx_drop_pct on Ethernet4
        history = [
            {"t": e.timestamp[11:19], "v": e.value}
            for e in bus.recent(100)
            if e.source_agent == "sonic_agent" and "Ethernet4" in e.entity and e.metric == "rx_drop_pct"
        ][-30:]

        up_count   = sum(1 for l in self._iface_loss.values() if l < 50)
        bgp_ok     = sum(1 for s in self._bgp_state.values() if s == "Established")
        worst_loss = max(self._iface_loss.values())

        return {
            "metrics": {
                "interfaces_up":   f"{up_count}/24",
                "bgp_peers":       f"{bgp_ok}/4",
                "packet_loss_max": f"{round(worst_loss,1)}%",
                "asic_temp":       "71°C",
                "psu_1_voltage":   "11.4V",
            },
            "issues":  issues,
            "healthy": ok_ifaces,
            "history": history,
        }


# ── Cisco ─────────────────────────────────────────────────────────────────────
class CiscoAgent(MockAgent):
    STACK  = "cisco"
    SOURCE = "cisco_agent"
    TIER   = "network"
    POLL_SEC = 30

    def _poll(self):
        cpu = random.uniform(20, 35)
        self._emit("info", "cisco-01/cpu", "cpu_pct", round(cpu, 1),
                   ["device:cisco-01"], {"cpu_pct": cpu})
        mem = random.uniform(40, 60)
        self._emit("info", "cisco-01/memory", "mem_pct", round(mem, 1),
                   ["device:cisco-01"], {"mem_pct": mem})
        if random.random() < 0.05:
            self._emit("warn", "cisco-01/interface/GigabitEthernet0/1",
                       "interface_errors", random.randint(10, 100),
                       ["iface:Gi0/1"], {"errors": random.randint(10, 100),
                                         "reason": "CRC errors detected"})

    def get_dashboard(self) -> dict:
        cfg = config_store.get_config(self.STACK)
        if cfg.get("status") != "connected":
            return {"metrics": {}, "issues": [], "healthy": [], "history": []}
        issues = [i.to_dict() for i in bus.issues() if "stack:cisco" in (i.tags or [])]
        return {
            "metrics": {
                "device": "cisco-01",
                "cpu_pct": f"{round(random.uniform(20,35),1)}%",
                "mem_pct": f"{round(random.uniform(40,60),1)}%",
                "interfaces_up": "24/24",
            },
            "issues": issues,
            "healthy": [
                {"name": f"GigabitEthernet0/{i}", "value": "1G · OK"}
                for i in range(8)
            ],
            "history": [],
        }


# ── Linux ─────────────────────────────────────────────────────────────────────
class LinuxAgent(MockAgent):
    STACK  = "linux"
    SOURCE = "linux_agent"
    TIER   = "os"
    POLL_SEC = 15

    _cpu_hist: list[float] = []

    def _poll(self):
        cfg   = config_store.get_config(self.STACK)
        hosts = (cfg.get("fields",{}).get("hosts","host-01") or "host-01").split(",")
        cpu_warn = float(cfg.get("fields",{}).get("cpu_warn","80"))
        mem_warn = float(cfg.get("fields",{}).get("mem_warn","85"))

        for h in [hh.strip() for hh in hosts if hh.strip()]:
            cpu = random.uniform(15, 95)
            mem = random.uniform(30, 90)
            disk = random.uniform(20, 75)

            self._cpu_hist.append(round(cpu, 1))
            if len(self._cpu_hist) > 60:
                self._cpu_hist.pop(0)

            sev_cpu = "critical" if cpu > 95 else "warn" if cpu > cpu_warn else "info"
            self._emit(sev_cpu, f"host/{h}", "cpu_pct", round(cpu, 1),
                       [f"host:{h}"], {"cpu_pct": cpu, "host": h})

            sev_mem = "warn" if mem > mem_warn else "info"
            self._emit(sev_mem, f"host/{h}", "mem_pct", round(mem, 1),
                       [f"host:{h}"], {"mem_pct": mem, "host": h})

            self._emit("info", f"host/{h}", "disk_pct", round(disk, 1),
                       [f"host:{h}"], {"disk_pct": disk})

            if random.random() < 0.03:
                svc = random.choice(["nginx", "postgresql", "redis"])
                self._emit("critical", f"host/{h}/service/{svc}", "service_down", 1,
                           [f"host:{h}", f"service:{svc}"],
                           {"service": svc, "reason": "failed (exit code 1)"})

    def get_dashboard(self) -> dict:
        cfg = config_store.get_config(self.STACK)
        if cfg.get("status") != "connected":
            return {"metrics": {}, "issues": [], "healthy": [], "history": []}
        hosts = (cfg.get("fields",{}).get("hosts","host-01") or "host-01").split(",")
        issues  = [i.to_dict() for i in bus.issues() if "stack:linux" in (i.tags or [])]
        history = [{"t": str(i), "v": v} for i, v in enumerate(self._cpu_hist[-30:])]
        return {
            "metrics": {
                "hosts_monitored": len([h for h in hosts if h.strip()]),
                "avg_cpu":  f"{round(sum(self._cpu_hist[-5:])/max(1,len(self._cpu_hist[-5:])),1)}%",
                "services_checked": 12,
            },
            "issues": issues,
            "healthy": [{"name": h.strip(), "value": "SSH · OK"} for h in hosts if h.strip()],
            "history": history,
        }


# ── Docker ────────────────────────────────────────────────────────────────────
class DockerAgent(MockAgent):
    STACK  = "docker"
    SOURCE = "docker_agent"
    TIER   = "container"
    POLL_SEC = 20

    def _poll(self):
        containers = ["nginx-proxy", "redis-cache", "postgres-db", "app-server", "worker"]
        for name in containers:
            cpu = random.uniform(1, 40)
            mem = random.uniform(50, 300)
            self._emit("info", f"container/{name}", "cpu_pct", round(cpu, 1),
                       [f"container:{name}"], {"cpu_pct": cpu, "mem_mb": round(mem, 1)})
            if random.random() < 0.04:
                self._emit("warn", f"container/{name}", "mem_high",
                           round(mem, 1), [f"container:{name}"],
                           {"mem_mb": round(mem, 1), "limit_mb": 512})

    def get_dashboard(self) -> dict:
        cfg = config_store.get_config(self.STACK)
        if cfg.get("status") != "connected":
            return {"metrics": {}, "issues": [], "healthy": [], "history": []}
        issues = [i.to_dict() for i in bus.issues() if "stack:docker" in (i.tags or [])]
        containers = ["nginx-proxy", "redis-cache", "postgres-db", "app-server", "worker"]
        return {
            "metrics": {
                "containers_running": f"{len(containers)}/{len(containers)}",
                "avg_cpu": f"{round(random.uniform(10,25),1)}%",
                "images": 8,
            },
            "issues": issues,
            "healthy": [{"name": c, "value": f"Up · {round(random.uniform(1,40),1)}% CPU"}
                        for c in containers],
            "history": [],
        }


# Singletons
sonic_agent  = SONiCAgent()
cisco_agent  = CiscoAgent()
linux_agent  = LinuxAgent()
docker_agent = DockerAgent()
