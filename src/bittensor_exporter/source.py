"""Where snapshots come from: the live chain (read only) or a recorded file."""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from typing import Protocol

from .snapshot import ChainSnapshot, SubnetOverview, subnet_from_metagraph

log = logging.getLogger(__name__)


@dataclass
class PollResult:
    snapshot: ChainSnapshot | None
    errors: dict[str, str] = field(default_factory=dict)  # stage -> message


class Source(Protocol):
    def poll(self, netuids: list[int], overview: bool) -> PollResult: ...


class BittensorSource:
    """Reads the chain through the official ``bittensor`` SDK.

    Only read calls are made: no wallet is loaded, nothing is signed. ``network``
    is anything the SDK accepts: ``finney``, ``test``, ``local`` or a
    ``ws(s)://`` endpoint of your own subtensor node.
    """

    def __init__(self, network: str = "finney"):
        self.network = network
        self._client = None

    def _connect(self):
        if self._client is None:
            import bittensor as bt  # imported lazily so tests and replay need no network stack

            self._client = bt.Subtensor(self.network)
        return self._client

    def _reset(self) -> None:
        client, self._client = self._client, None
        if client is not None:
            try:
                client.close()
            except Exception:  # noqa: BLE001 - best effort teardown
                pass

    def poll(self, netuids: list[int], overview: bool = True) -> PollResult:
        errors: dict[str, str] = {}
        try:
            client = self._connect()
            started = time.monotonic()
            head = int(client.block)
            latency = time.monotonic() - started
            finalized = int(client.finalized_block)
            head_time = client.time.timestamp()
        except Exception as exc:  # noqa: BLE001 - any RPC failure means "chain unreachable"
            log.warning("chain head read failed: %s", exc)
            self._reset()
            return PollResult(None, {"chain": _short(exc)})

        snap = ChainSnapshot(
            network=self.network,
            head_block=head,
            finalized_block=finalized,
            head_timestamp=head_time,
            fetched_at=0.0,
            rpc_latency_seconds=latency,
        )
        for netuid in netuids:
            try:
                snap.subnets.append(subnet_from_metagraph(client.subnets.metagraph(netuid)))
            except Exception as exc:  # noqa: BLE001
                log.warning("metagraph read failed for netuid %s: %s", netuid, exc)
                errors[f"metagraph:{netuid}"] = _short(exc)
        if overview:
            try:
                for info in client.subnets.subnets():
                    state = getattr(info.state, "value", info.state)
                    snap.overview.append(
                        SubnetOverview(
                            netuid=int(info.netuid),
                            tempo=int(info.tempo),
                            burn_tao=int(info.burn.rao) / 1e9,
                            neuron_count=int(info.neuron_count),
                            state=str(state or "unknown"),
                        )
                    )
            except Exception as exc:  # noqa: BLE001
                log.warning("subnet overview read failed: %s", exc)
                errors["overview"] = _short(exc)
        snap.fetched_at = time.time()
        return PollResult(snap, errors)


class ReplaySource:
    """Serves a recorded snapshot as if it were live. For demos, tests and CI."""

    def __init__(self, path: str):
        self.path = path
        self.network = "replay"

    def poll(self, netuids: list[int], overview: bool = True) -> PollResult:
        snap = ChainSnapshot.load(self.path)
        snap.fetched_at = time.time()  # served as if just read, so staleness rules do not hide it
        wanted = set(netuids)
        snap.subnets = [s for s in snap.subnets if s.netuid in wanted]
        if not overview:
            snap.overview = []
        missing = wanted - {s.netuid for s in snap.subnets}
        errors = {f"metagraph:{n}": "not in replay file" for n in sorted(missing)}
        return PollResult(snap, errors)


def _short(exc: Exception) -> str:
    text = f"{type(exc).__name__}: {exc}"
    return text if len(text) <= 300 else text[:297] + "..."
