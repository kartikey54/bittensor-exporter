import pytest
from conftest import SN1_VALIDATOR

pytest.importorskip("opentelemetry.sdk.metrics")
from opentelemetry.sdk.metrics.export import InMemoryMetricReader  # noqa: E402

from bittensor_exporter.otel import build_meter_provider  # noqa: E402


def test_otel_bridge_exports_the_same_metrics(replay_state):
    state = replay_state(watch=[f"kraken={SN1_VALIDATOR}@1"], mode="watched")
    reader = InMemoryMetricReader()
    provider = build_meter_provider(state, reader)
    data = reader.get_metrics_data()
    points = {}
    for rm in data.resource_metrics:
        assert rm.resource.attributes["service.name"] == "bittensor-exporter"
        for sm in rm.scope_metrics:
            for metric in sm.metrics:
                points[metric.name] = list(metric.data.data_points)
    assert points["bittensor_subnet_neurons"][0].value == 256
    (permit,) = points["bittensor_neuron_validator_permit"]
    assert permit.value == 1 and permit.attributes["alias"] == "kraken" and permit.attributes["netuid"] == "1"
    assert points["bittensor_exporter_polls_total"][0].value == 1
    provider.shutdown()
