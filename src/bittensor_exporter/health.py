"""Health rules for validators and miners, computed from a SubnetSnapshot.

These are pure functions with no I/O, so they are easy to test and reuse. The
same rules drive the Prometheus metrics (``bittensor_neuron_health_status``,
``bittensor_neuron_issue``), the ``check`` command and the ``/api/health`` JSON.

Thresholds are deliberately conservative defaults and can be overridden with
:class:`Thresholds`.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .snapshot import NeuronSnapshot, SubnetSnapshot

OK, WARN, CRIT = 0, 1, 2
SEVERITY_NAMES = {OK: "ok", WARN: "warning", CRIT: "critical"}


@dataclass(frozen=True)
class Thresholds:
    # Fraction of the subnet's activity_cutoff since a validator last set weights.
    # Past 1.0 the chain marks the neuron inactive and it stops earning dividends.
    stale_weights_warn: float = 0.5
    stale_weights_crit: float = 0.8
    # A non-immune miner this close to the front of the prune queue is at risk.
    dereg_rank_warn: int = 3


@dataclass
class Issue:
    code: str
    severity: int
    message: str

    def as_dict(self) -> dict:
        return {"code": self.code, "severity": SEVERITY_NAMES[self.severity], "message": self.message}


@dataclass
class NeuronHealth:
    netuid: int
    uid: int
    hotkey: str
    role: str  # "validator" (holds a validator permit) or "miner"
    blocks_since_update: int
    update_cutoff_ratio: float
    immune: bool
    immunity_remaining_blocks: int
    deregistration_rank: int | None  # 1 = pruned first on the next registration; None while immune
    issues: list[Issue] = field(default_factory=list)

    @property
    def status(self) -> int:
        return max((i.severity for i in self.issues), default=OK)

    @property
    def status_name(self) -> str:
        return SEVERITY_NAMES[self.status]

    def as_dict(self) -> dict:
        return {
            "netuid": self.netuid,
            "uid": self.uid,
            "hotkey": self.hotkey,
            "role": self.role,
            "status": self.status_name,
            "blocks_since_update": self.blocks_since_update,
            "update_cutoff_ratio": round(self.update_cutoff_ratio, 4),
            "immune": self.immune,
            "immunity_remaining_blocks": self.immunity_remaining_blocks,
            "deregistration_rank": self.deregistration_rank,
            "issues": [i.as_dict() for i in self.issues],
        }


def role_of(neuron: NeuronSnapshot) -> str:
    return "validator" if neuron.validator_permit else "miner"


def deregistration_ranks(subnet: SubnetSnapshot) -> dict[int, int]:
    """Order non-immune UIDs by how soon they would be replaced by a new registration.

    When a subnet is full, a new registration replaces the non-immune UID with
    the lowest score. Recent runtimes no longer publish ``pruning_score``, so this
    uses last-epoch emission as the score (lowest first) and the older
    registration as the tie-breaker. Treat it as an early-warning heuristic, not
    a guarantee of which UID the chain picks.
    """
    candidates = [n for n in subnet.neurons if subnet.block - n.block_at_registration >= subnet.immunity_period]
    candidates.sort(key=lambda n: (n.emission, n.block_at_registration, n.uid))
    return {n.uid: rank for rank, n in enumerate(candidates, start=1)}


def evaluate_neuron(
    subnet: SubnetSnapshot,
    neuron: NeuronSnapshot,
    ranks: dict[int, int] | None = None,
    thresholds: Thresholds = Thresholds(),
) -> NeuronHealth:
    if ranks is None:
        ranks = deregistration_ranks(subnet)
    role = role_of(neuron)
    since = max(0, subnet.block - neuron.last_update)
    cutoff = subnet.activity_cutoff or 0
    ratio = since / cutoff if cutoff > 0 else 0.0
    age = subnet.block - neuron.block_at_registration
    immune = age < subnet.immunity_period
    remaining = max(0, subnet.immunity_period - age)
    rank = None if immune else ranks.get(neuron.uid)

    issues: list[Issue] = []
    # Miners rarely call the chain after registering, so the chain's "active" flag
    # (last update within activity_cutoff) is a validator signal only.
    if role == "validator" and not neuron.active:
        issues.append(
            Issue(
                "INACTIVE",
                CRIT,
                f"inactive: no weights set for {since} blocks (activity cutoff {cutoff}), earning nothing",
            )
        )
    elif role == "validator" and cutoff > 0:
        if ratio >= thresholds.stale_weights_crit:
            issues.append(
                Issue(
                    "WEIGHTS_STALE",
                    CRIT,
                    f"last set weights {since} blocks ago, {ratio:.0%} of the activity cutoff",
                )
            )
        elif ratio >= thresholds.stale_weights_warn:
            issues.append(
                Issue(
                    "WEIGHTS_STALE",
                    WARN,
                    f"last set weights {since} blocks ago, {ratio:.0%} of the activity cutoff",
                )
            )
    if role == "validator" and neuron.active and not immune and neuron.dividends == 0:
        issues.append(Issue("NO_DIVIDENDS", WARN, "validator permit held but no dividends last epoch"))
    if role == "miner" and not immune and neuron.incentive == 0:
        issues.append(Issue("ZERO_INCENTIVE", WARN, "miner out of immunity earned no incentive last epoch"))
    if role == "miner" and rank is not None and rank <= thresholds.dereg_rank_warn:
        issues.append(
            Issue(
                "DEREGISTRATION_RISK",
                WARN,
                f"#{rank} in line to be replaced by the next registration",
            )
        )
    return NeuronHealth(
        netuid=subnet.netuid,
        uid=neuron.uid,
        hotkey=neuron.hotkey,
        role=role,
        blocks_since_update=since,
        update_cutoff_ratio=ratio,
        immune=immune,
        immunity_remaining_blocks=remaining,
        deregistration_rank=rank,
        issues=issues,
    )


def evaluate_subnet(subnet: SubnetSnapshot, thresholds: Thresholds = Thresholds()) -> list[NeuronHealth]:
    ranks = deregistration_ranks(subnet)
    return [evaluate_neuron(subnet, n, ranks, thresholds) for n in subnet.neurons]


def not_registered(netuid: int, hotkey: str) -> NeuronHealth:
    """Health record for a watched hotkey that holds no UID on the subnet."""
    return NeuronHealth(
        netuid=netuid,
        uid=-1,
        hotkey=hotkey,
        role="unregistered",
        blocks_since_update=0,
        update_cutoff_ratio=0.0,
        immune=False,
        immunity_remaining_blocks=0,
        deregistration_rank=None,
        issues=[Issue("NOT_REGISTERED", CRIT, f"hotkey holds no UID on subnet {netuid}")],
    )
