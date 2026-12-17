"""Plain, JSON-serialisable snapshots of chain and subnet state.

The exporter never hands SDK objects to the metrics layer. Every poll turns the
SDK's ``Metagraph`` into these dataclasses first. That keeps the metrics,
health rules and tests independent of the SDK version, and lets a recorded
snapshot be replayed offline (``--replay file.json``) with no network at all.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

RAO_PER_TAO = 1_000_000_000


def _to_float(value: Any) -> float:
    """Balance-like objects (``.rao``), ints in rao, or plain floats -> whole units."""
    if value is None:
        return 0.0
    rao = getattr(value, "rao", None)
    if rao is not None:
        return int(rao) / RAO_PER_TAO
    return float(value)


@dataclass
class NeuronSnapshot:
    uid: int
    hotkey: str
    coldkey: str
    active: bool
    validator_permit: bool
    last_update: int
    block_at_registration: int
    incentive: float
    consensus: float
    dividends: float
    emission: float  # alpha emitted to this UID in the last epoch
    alpha_stake: float
    tao_stake: float
    total_stake: float  # alpha-equivalent stake weight
    axon: str | None = None
    identity_name: str | None = None


@dataclass
class SubnetSnapshot:
    netuid: int
    name: str
    symbol: str
    block: int
    tempo: int
    blocks_since_last_step: int
    num_uids: int
    max_uids: int
    max_validators: int
    activity_cutoff: int
    immunity_period: int
    weights_rate_limit: int
    commit_reveal_enabled: bool
    registration_allowed: bool
    burn_tao: float
    price_tao: float | None
    moving_price_tao: float | None
    tao_in_pool: float
    alpha_in_pool: float
    neurons: list[NeuronSnapshot] = field(default_factory=list)
    fetched_at: float = 0.0  # unix seconds this subnet was read; older than the chain head if a read failed

    def by_hotkey(self, hotkey: str) -> NeuronSnapshot | None:
        for neuron in self.neurons:
            if neuron.hotkey == hotkey:
                return neuron
        return None


@dataclass
class SubnetOverview:
    netuid: int
    tempo: int
    burn_tao: float
    neuron_count: int
    state: str


@dataclass
class ChainSnapshot:
    network: str
    head_block: int
    finalized_block: int
    head_timestamp: float  # unix seconds of the head block
    fetched_at: float  # unix seconds when the poll finished
    rpc_latency_seconds: float
    subnets: list[SubnetSnapshot] = field(default_factory=list)
    overview: list[SubnetOverview] = field(default_factory=list)

    def subnet(self, netuid: int) -> SubnetSnapshot | None:
        for subnet in self.subnets:
            if subnet.netuid == netuid:
                return subnet
        return None

    # -- persistence -------------------------------------------------------
    def to_json(self) -> str:
        return json.dumps(asdict(self), indent=1, sort_keys=True)

    def save(self, path: str | Path) -> None:
        Path(path).write_text(self.to_json())

    @classmethod
    def from_dict(cls, data: dict) -> ChainSnapshot:
        subnets = []
        for raw in data.get("subnets", []):
            raw = dict(raw)
            neurons = [NeuronSnapshot(**n) for n in raw.pop("neurons", [])]
            subnets.append(SubnetSnapshot(**raw, neurons=neurons))
        overview = [SubnetOverview(**o) for o in data.get("overview", [])]
        rest = {k: v for k, v in data.items() if k not in ("subnets", "overview")}
        return cls(**rest, subnets=subnets, overview=overview)

    @classmethod
    def load(cls, path: str | Path) -> ChainSnapshot:
        return cls.from_dict(json.loads(Path(path).read_text()))


def subnet_from_metagraph(mg: Any) -> SubnetSnapshot:
    """Convert a ``bittensor.Metagraph`` (SDK >= 11) into a :class:`SubnetSnapshot`."""
    raw = getattr(mg, "raw", {}) or {}
    neurons = []
    for n in mg.neurons:
        identity = n.identity or {}
        neurons.append(
            NeuronSnapshot(
                uid=int(n.uid),
                hotkey=str(n.hotkey),
                coldkey=str(n.coldkey),
                active=bool(n.active),
                validator_permit=bool(n.validator_permit),
                last_update=int(n.last_update),
                block_at_registration=int(n.block_at_registration),
                incentive=float(n.incentive),
                consensus=float(n.consensus),
                dividends=float(n.dividends),
                emission=_to_float(n.emission),
                alpha_stake=_to_float(n.alpha_stake),
                tao_stake=_to_float(n.tao_stake),
                total_stake=_to_float(n.total_stake),
                axon=str(n.axon) if n.axon else None,
                identity_name=(identity.get("name") or None) if isinstance(identity, dict) else None,
            )
        )
    return SubnetSnapshot(
        netuid=int(mg.netuid),
        name=str(mg.name or ""),
        symbol=str(mg.symbol or ""),
        block=int(mg.block),
        tempo=int(mg.tempo),
        blocks_since_last_step=int(mg.blocks_since_last_step),
        num_uids=int(mg.num_uids),
        max_uids=int(mg.max_uids),
        max_validators=int(raw.get("max_validators", 0) or 0),
        activity_cutoff=int(raw.get("activity_cutoff", 0) or 0),
        immunity_period=int(raw.get("immunity_period", 0) or 0),
        weights_rate_limit=int(raw.get("weights_rate_limit", 0) or 0),
        commit_reveal_enabled=bool(raw.get("commit_reveal_weights_enabled", False)),
        registration_allowed=bool(raw.get("registration_allowed", False)),
        burn_tao=int(raw.get("burn", 0) or 0) / RAO_PER_TAO,
        price_tao=float(mg.price) if mg.price is not None else None,
        moving_price_tao=float(mg.moving_price) if mg.moving_price is not None else None,
        tao_in_pool=int(raw.get("tao_in", 0) or 0) / RAO_PER_TAO,
        alpha_in_pool=int(raw.get("alpha_in", 0) or 0) / RAO_PER_TAO,
        neurons=neurons,
    )
