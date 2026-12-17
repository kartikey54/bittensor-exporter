"""Read-only checks against the real chain. Run with: pytest -m live"""

import os

import pytest

from bittensor_exporter.source import BittensorSource

pytestmark = pytest.mark.live
NETWORK = os.environ.get("BT_LIVE_NETWORK", "finney")


def test_live_poll_reads_a_full_metagraph():
    result = BittensorSource(NETWORK).poll([1], overview=True)
    assert result.snapshot is not None, result.errors
    snap = result.snapshot
    assert snap.head_block >= snap.finalized_block > 0
    sn = snap.subnet(1)
    assert sn is not None and sn.num_uids == len(sn.neurons) > 0
    assert sn.activity_cutoff > 0 and sn.tempo > 0
    assert any(n.validator_permit for n in sn.neurons)
    assert len(snap.overview) > 1
