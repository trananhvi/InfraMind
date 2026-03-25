"""
agents/k8s_connection.py
─────────────────────────
Handles the three auth paths shown in the diagram:
  Option A  kubeconfig (~/.kube/config)  – local dev / Docker Desktop
  Option B  ServiceAccount token        – InfraMind running as a K8s pod
  Option C  Bearer token + server URL   – remote / CI environment
"""

from __future__ import annotations
import os, logging
from kubernetes import client, config, watch

log = logging.getLogger(__name__)


class K8sConnection:

    def __init__(
        self,
        kubeconfig   : str | None = None,   # Option A – explicit path
        context      : str | None = None,   # kubeconfig context name
        bearer_token : str | None = None,   # Option C
        api_server   : str | None = None,   # Option C – e.g. https://10.0.0.1:6443
        verify_ssl   : bool       = True,
    ) -> None:
        self._kubeconfig   = kubeconfig
        self._context      = context
        self._bearer_token = bearer_token
        self._api_server   = api_server
        self._verify_ssl   = verify_ssl
        self._auth_mode    = "not-connected"

        # typed API clients initialised in connect()
        self.core_v1    : client.CoreV1Api         | None = None
        self.apps_v1    : client.AppsV1Api         | None = None
        self.batch_v1   : client.BatchV1Api        | None = None
        self.autoscaling: client.AutoscalingV1Api  | None = None
        self.custom     : client.CustomObjectsApi  | None = None
        self._ready = False

    # ── public ────────────────────────────────────────────────────────────────
    def connect(self) -> None:
        self._load_config()
        self.core_v1     = client.CoreV1Api()
        self.apps_v1     = client.AppsV1Api()
        self.batch_v1    = client.BatchV1Api()
        self.autoscaling = client.AutoscalingV1Api()
        self.custom      = client.CustomObjectsApi()
        self._smoke_test()
        self._ready = True
        log.info("K8sConnection ready  auth=%s", self._auth_mode)

    def watcher(self) -> watch.Watch:
        return watch.Watch()

    @property
    def ready(self) -> bool:
        return self._ready

    @property
    def auth_mode(self) -> str:
        return self._auth_mode

    # ── private ───────────────────────────────────────────────────────────────
    def _load_config(self) -> None:
        # Option C – bearer token (explicit remote cluster)
        if self._bearer_token and self._api_server:
            cfg = client.Configuration()
            cfg.host       = self._api_server
            cfg.verify_ssl = self._verify_ssl
            cfg.api_key    = {"authorization": f"Bearer {self._bearer_token}"}
            client.Configuration.set_default(cfg)
            self._auth_mode = f"bearer-token  server={self._api_server}"
            return

        # Option A – explicit kubeconfig path
        if self._kubeconfig:
            config.load_kube_config(
                config_file=self._kubeconfig,
                context=self._context,
            )
            self._auth_mode = f"kubeconfig:{self._kubeconfig}"
            return

        # Option B – in-cluster ServiceAccount (when running as a pod)
        try:
            config.load_incluster_config()
            self._auth_mode = "in-cluster-serviceaccount"
            return
        except config.ConfigException:
            pass

        # Option A fallback – ~/.kube/config (Docker Desktop default)
        config.load_kube_config(context=self._context)
        ctx = self._context or "default"
        self._auth_mode = f"kubeconfig:~/.kube/config  ctx={ctx}"

    def _smoke_test(self) -> None:
        ns = [n.metadata.name for n in self.core_v1.list_namespace().items]
        log.info("Namespaces visible: %s", ns)
