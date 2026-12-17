from __future__ import annotations

import time
from pathlib import Path

import pytest

from bittensor_exporter.config import Settings, parse_watch
from bittensor_exporter.snapshot import ChainSnapshot, NeuronSnapshot, SubnetSnapshot
from bittensor_exporter.source import PollResult, ReplaySource
from bittensor_exporter.state import ExporterState

FIXTURE = Path(__file__).parent / "fixtures" / "finney-sn1-sn64.json"
ROOT = Path(__file__).resolve().parent.parent
# A real permit-holding validator on SN1 in the recorded mainnet snapshot.
SN1_VALIDATOR = "5Ev5mQXPh6Ch22MmTQMTrZjj7a1atSSE5i8z8USZAW8Pnh9s"
UNKNOWN_HOTKEY = "5C4hrfjw9DjXZTzV3MwzrrAr9P1MJhSrvWGWqi1eSuyUpnhM"


def neuron(uid: int, **kw) -> NeuronSnapshot:
    base = dict(
        uid=uid,
        hotkey=f"5Hk{uid:045d}"[:48],
        coldkey="5Cold",
        active=True,
        validator_permit=False,
        last_update=9_990,
        block_at_registration=1_000,
        incentive=0.01,
        consensus=0.01,
        dividends=0.0,
        emission=1.0,
        alpha_stake=10.0,
        tao_stake=0.0,
        total_stake=10.0,
        axon="1.2.3.4:8091",
    )
    base.update(kw)
    return NeuronSnapshot(**base)


def subnet(neurons, **kw) -> SubnetSnapshot:
    base = dict(
        netuid=7,
        name="test",
        symbol="t",
        block=10_000,
        tempo=360,
        blocks_since_last_step=100,
        num_uids=len(neurons),
        max_uids=256,
        max_validators=64,
        activity_cutoff=5_000,
        immunity_period=5_000,
        weights_rate_limit=100,
        commit_reveal_enabled=True,
        registration_allowed=True,
        burn_tao=0.5,
        price_tao=0.01,
        moving_price_tao=0.011,
        tao_in_pool=100.0,
        alpha_in_pool=10_000.0,
        neurons=neurons,
    )
    base.update(kw)
    return SubnetSnapshot(**base)


class FakeSource:
    """Returns queued PollResults; used to drive failure paths."""

    network = "fake"

    def __init__(self, results):
        self.results = list(results)

    def poll(self, netuids, overview=True):
        return self.results.pop(0)


@pytest.fixture
def snapshot() -> ChainSnapshot:
    return ChainSnapshot.load(FIXTURE)


@pytest.fixture
def replay_state():
    def make(watch=(), netuids=(1, 64), mode="all", clock=None):
        settings = Settings(
            network="finney",
            netuids=list(netuids),
            watches=[parse_watch(w) for w in watch],
            neuron_metrics=mode,
            replay=str(FIXTURE),
        ).validate()
        state = ExporterState(settings, ReplaySource(str(FIXTURE)), clock=clock or (lambda: time.time() + 30))
        state.poll_once()
        return state

    return make


__all__ = ["neuron", "subnet", "FakeSource", "PollResult", "SN1_VALIDATOR", "UNKNOWN_HOTKEY", "ROOT", "FIXTURE"]
