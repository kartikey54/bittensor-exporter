import json
import threading
import urllib.request

from conftest import FIXTURE, SN1_VALIDATOR, UNKNOWN_HOTKEY, FakeSource, PollResult, neuron, subnet

from bittensor_exporter.cli import main
from bittensor_exporter.config import Settings
from bittensor_exporter.server import serve
from bittensor_exporter.snapshot import ChainSnapshot
from bittensor_exporter.state import ExporterState


def chain(*subnets, t=1000.0):
    return ChainSnapshot(
        network="fake",
        head_block=10_000,
        finalized_block=9_998,
        head_timestamp=t,
        fetched_at=t,
        rpc_latency_seconds=0.2,
        subnets=list(subnets),
    )


def test_failed_subnet_read_keeps_last_good_copy():
    s1, s2 = subnet([neuron(1)], netuid=1), subnet([neuron(1)], netuid=2)
    src = FakeSource(
        [
            PollResult(chain(s1, s2)),
            PollResult(chain(s1, t=1060.0), {"metagraph:2": "TimeoutError"}),
            PollResult(None, {"chain": "ConnectionRefused"}),
        ]
    )
    now = {"t": 1000.0}
    state = ExporterState(Settings(netuids=[1, 2]), src, clock=lambda: now["t"])
    assert state.poll_once()
    now["t"] = 1060.0
    assert state.poll_once()  # partial failure: chain is fine
    assert [s.netuid for s in state.current_snapshot().subnets] == [1, 2]
    now["t"] = 1120.0
    assert not state.poll_once()
    assert state.errors_total == {"metagraph:2": 1, "chain": 1}
    assert state.current_snapshot().head_block == 10_000  # still serving last good data
    assert state.last_ok is False


def test_poller_survives_exceptions():
    class Boom:
        network = "boom"

        def poll(self, netuids, overview=True):
            raise RuntimeError("bug")

    state = ExporterState(Settings(), Boom())
    state.start()
    state.stop()


def test_http_endpoints():
    import time

    snap_time = time.time()
    settings = Settings(netuids=[1], watches=[], replay=str(FIXTURE))
    from bittensor_exporter.config import parse_watch
    from bittensor_exporter.source import ReplaySource

    settings.watches = [parse_watch(f"kraken={SN1_VALIDATOR}@1"), parse_watch(f"gone={UNKNOWN_HOTKEY}@1")]
    state = ExporterState(settings, ReplaySource(str(FIXTURE)), clock=lambda: snap_time + 10)
    state.poll_once()
    httpd = serve(state, "127.0.0.1", 0)
    port = httpd.server_address[1]
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        base = f"http://127.0.0.1:{port}"
        body = urllib.request.urlopen(base + "/metrics").read().decode()
        assert 'bittensor_subnet_neurons{netuid="1"} 256.0' in body
        assert urllib.request.urlopen(base + "/healthz").status == 200
        doc = json.loads(urllib.request.urlopen(base + "/api/health").read())
        assert doc["status"] == "critical"
        by_alias = {w["hotkey"]: w for w in doc["watched"]}
        assert by_alias[UNKNOWN_HOTKEY]["issues"][0]["code"] == "NOT_REGISTERED"
        assert by_alias[SN1_VALIDATOR]["role"] == "validator"
        try:
            urllib.request.urlopen(base + "/nope")
        except urllib.error.HTTPError as e:
            assert e.code == 404
    finally:
        httpd.shutdown()


def test_cli_check_exit_codes(capsys):
    base = ["check", "--replay", str(FIXTURE), "--netuids", "1"]
    assert main([*base, "--watch", f"kraken={SN1_VALIDATOR}@1"]) == 0
    assert "OK" in capsys.readouterr().out
    assert main([*base, "--watch", f"gone={UNKNOWN_HOTKEY}@1"]) == 2
    assert "NOT_REGISTERED" not in capsys.readouterr().out  # table shows the message, not the code
    assert main([*base, "--json"]) == 2
    doc = json.loads(capsys.readouterr().out)
    assert doc["status"] == "critical" and doc["neurons"]


def test_cli_check_unknown_when_subnet_missing(capsys):
    assert main(["check", "--replay", str(FIXTURE), "--netuids", "3"]) == 3


def test_cli_snapshot_roundtrip(tmp_path):
    out = tmp_path / "s.json"
    assert main(["snapshot", "--replay", str(FIXTURE), "--netuids", "64", "-o", str(out)]) == 0
    snap = ChainSnapshot.load(out)
    assert [s.netuid for s in snap.subnets] == [64]


def test_failed_subnet_ages_and_is_dropped_when_too_old():
    s1, s2 = subnet([neuron(1)], netuid=1), subnet([neuron(1)], netuid=2)
    now = {"t": 1000.0}
    results = [PollResult(chain(s1, s2))] + [
        PollResult(chain(subnet([neuron(1)], netuid=1), t=1000.0 + 60 * i), {"metagraph:2": "TimeoutError"})
        for i in range(1, 20)
    ]
    state = ExporterState(Settings(netuids=[1, 2], interval=60), FakeSource(results), clock=lambda: now["t"])
    state.poll_once()
    for i in range(1, 6):
        now["t"] = 1000.0 + 60 * i
        state.poll_once()
    from bittensor_exporter.metrics import build_families

    ages = dict(build_families(state)["bittensor_subnet_snapshot_age_seconds"].samples)
    assert ages[("1",)] == 0 and ages[("2",)] == 300
    assert state.healthy()  # chain fine; subnet 2 is late but still within the staleness window
    for i in range(6, 13):
        now["t"] = 1000.0 + 60 * i
        state.poll_once()
    assert [s.netuid for s in state.current_snapshot().subnets] == [1]
    assert not state.healthy()  # a monitored subnet has no usable data


def test_cli_check_unknown_when_watched_subnet_unreadable(capsys):
    # subnet 3 is not in the recording: the watched hotkey cannot be judged, so UNKNOWN, never OK
    code = main(["check", "--replay", str(FIXTURE), "--netuids", "1,3", "--watch", f"v={SN1_VALIDATOR}@3"])
    assert code == 3 and "UNKNOWN" in capsys.readouterr().out
