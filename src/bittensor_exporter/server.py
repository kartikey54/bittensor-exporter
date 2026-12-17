"""HTTP endpoints: /metrics (Prometheus), /healthz, /api/health (JSON)."""

from __future__ import annotations

import json
import logging
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from prometheus_client import CollectorRegistry, generate_latest
from prometheus_client.core import CounterMetricFamily, GaugeMetricFamily
from prometheus_client.exposition import CONTENT_TYPE_LATEST

from .metrics import build_families, watched_health
from .state import ExporterState

log = logging.getLogger(__name__)


class SnapshotCollector:
    """prometheus_client collector that renders the cached snapshot on scrape."""

    def __init__(self, state: ExporterState):
        self.state = state

    def collect(self):
        for fam in build_families(self.state).values():
            d = fam.definition
            if d.kind == "counter":
                base = d.name.removesuffix("_total")
                m = CounterMetricFamily(base, d.help, labels=list(d.labels))
            else:
                m = GaugeMetricFamily(d.name, d.help, labels=list(d.labels))
            for labels, value in fam.samples:
                m.add_metric(list(labels), value)
            yield m


def make_registry(state: ExporterState) -> CollectorRegistry:
    registry = CollectorRegistry()
    registry.register(SnapshotCollector(state))
    return registry


def health_document(state: ExporterState) -> dict:
    snap = state.current_snapshot()
    watched = [h.as_dict() for h in watched_health(state)]
    worst = max((w["status"] for w in watched), key=["ok", "warning", "critical"].index, default="ok")
    return {
        "exporter": {
            "network": state.network,
            "healthy": state.healthy(),
            "last_success": state.last_success or None,
            "last_errors": state.last_errors,
        },
        "chain": None
        if snap is None
        else {
            "head_block": snap.head_block,
            "finalized_block": snap.finalized_block,
            "rpc_latency_seconds": round(snap.rpc_latency_seconds, 3),
        },
        "status": worst,
        "watched": watched,
    }


INDEX = b"""<!doctype html><title>bittensor-exporter</title>
<h1>bittensor-exporter</h1>
<ul><li><a href="/metrics">/metrics</a> Prometheus metrics</li>
<li><a href="/api/health">/api/health</a> watched hotkey health (JSON)</li>
<li><a href="/healthz">/healthz</a> liveness</li></ul>"""


def make_handler(state: ExporterState, registry: CollectorRegistry):
    class Handler(BaseHTTPRequestHandler):
        server_version = "bittensor-exporter"

        def _send(self, code: int, body: bytes, ctype: str) -> None:
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):  # noqa: N802 - stdlib name
            path = self.path.split("?", 1)[0]
            try:
                if path == "/metrics":
                    self._send(200, generate_latest(registry), CONTENT_TYPE_LATEST)
                elif path == "/healthz":
                    ok = state.healthy()
                    self._send(200 if ok else 503, b"ok\n" if ok else b"no recent successful poll\n", "text/plain")
                elif path == "/api/health":
                    body = json.dumps(health_document(state), indent=1).encode()
                    self._send(200, body, "application/json")
                elif path == "/":
                    self._send(200, INDEX, "text/html")
                else:
                    self._send(404, b"not found\n", "text/plain")
            except Exception:  # noqa: BLE001
                log.exception("request failed")
                self._send(500, b"internal error\n", "text/plain")

        def log_message(self, fmt, *args):  # quiet access log
            log.debug("%s " + fmt, self.address_string(), *args)

    return Handler


def serve(state: ExporterState, listen: str, port: int) -> ThreadingHTTPServer:
    registry = make_registry(state)
    httpd = ThreadingHTTPServer((listen, port), make_handler(state, registry))
    httpd.daemon_threads = True
    return httpd
