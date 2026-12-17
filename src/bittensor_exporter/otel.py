"""Optional OpenTelemetry bridge: push the same metrics over OTLP.

Enabled with ``--otlp`` or by setting the standard ``OTEL_EXPORTER_OTLP_ENDPOINT``
variable. Configuration (endpoint, headers, interval) follows the OpenTelemetry
SDK environment variables, so Grafana Cloud, Honeycomb, Datadog, New Relic or an
OpenTelemetry Collector all work without exporter-specific settings.

Install with ``pip install 'bittensor-exporter[otel]'``.
"""

from __future__ import annotations

import logging

from . import __version__
from .metrics import METRICS, build_families
from .state import ExporterState

log = logging.getLogger(__name__)


def start_otlp(state: ExporterState):
    """Push metrics to the OTLP endpoint named by the standard OTEL_* variables."""
    try:
        from opentelemetry.exporter.otlp.proto.http.metric_exporter import OTLPMetricExporter
        from opentelemetry.sdk.metrics.export import PeriodicExportingMetricReader
    except ImportError as exc:  # pragma: no cover - depends on optional extra
        raise SystemExit("OTLP export needs: pip install 'bittensor-exporter[otel]'") from exc

    reader = PeriodicExportingMetricReader(
        OTLPMetricExporter(), export_interval_millis=int(state.settings.interval * 1000)
    )
    return build_meter_provider(state, reader)


def build_meter_provider(state: ExporterState, reader):
    """Register one observable instrument per catalogue metric on a MeterProvider using ``reader``."""
    from opentelemetry.metrics import CallbackOptions, Observation
    from opentelemetry.sdk.metrics import MeterProvider
    from opentelemetry.sdk.resources import Resource

    resource = Resource.create(
        {"service.name": "bittensor-exporter", "service.version": __version__, "bittensor.network": state.network}
    )
    provider = MeterProvider(resource=resource, metric_readers=[reader])
    meter = provider.get_meter("bittensor_exporter", __version__)

    cache: dict = {}

    def families():
        # one build per export cycle, shared by every instrument callback
        key = (state.polls_total, state.last_success)
        if cache.get("key") != key:
            cache["key"] = key
            cache["fam"] = build_families(state)
        return cache["fam"]

    def make_callback(name: str):
        definition = METRICS[name]

        def callback(_options: CallbackOptions):
            fam = families().get(name)
            if fam is None:
                return []
            return [
                Observation(value, dict(zip(definition.labels, labels, strict=True))) for labels, value in fam.samples
            ]

        return callback

    for name, d in METRICS.items():
        if d.kind == "counter":
            meter.create_observable_counter(name, callbacks=[make_callback(name)], description=d.help)
        else:
            meter.create_observable_gauge(name, callbacks=[make_callback(name)], description=d.help)
    log.info("OpenTelemetry metrics enabled (%d instruments)", len(METRICS))
    return provider
