"""Metric catalogue and the function that turns exporter state into samples.

One catalogue (:data:`METRICS`) feeds the Prometheus collector, the
OpenTelemetry bridge, ``docs/metrics.md`` and the dashboard lint test, so the
names can never drift apart.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from . import __version__
from .health import CRIT, NeuronHealth, evaluate_subnet, not_registered, role_of

if TYPE_CHECKING:
    from .state import ExporterState


@dataclass(frozen=True)
class MetricDef:
    name: str
    kind: str  # gauge | counter
    help: str
    labels: tuple[str, ...]


NEURON_LABELS = ("netuid", "uid", "hotkey", "role", "alias")

_DEFS = [
    # exporter
    MetricDef("bittensor_exporter_build_info", "gauge", "Exporter version and target network.", ("version", "network")),
    MetricDef("bittensor_exporter_up", "gauge", "1 if the last poll of the chain succeeded.", ()),
    MetricDef("bittensor_exporter_polls_total", "counter", "Chain polls attempted.", ()),
    MetricDef(
        "bittensor_exporter_poll_errors_total",
        "counter",
        "Poll failures by stage (chain, metagraph:<netuid>, overview).",
        ("stage",),
    ),
    MetricDef("bittensor_exporter_poll_duration_seconds", "gauge", "Wall time of the last poll.", ()),
    MetricDef(
        "bittensor_exporter_last_success_timestamp_seconds", "gauge", "Unix time of the last successful poll.", ()
    ),
    MetricDef(
        "bittensor_exporter_snapshot_age_seconds",
        "gauge",
        "Age of the snapshot being served. Grows while the chain is unreachable.",
        (),
    ),
    # chain
    MetricDef("bittensor_chain_head_block", "gauge", "Best block number seen by the endpoint.", ()),
    MetricDef("bittensor_chain_finalized_block", "gauge", "Latest finalized block number.", ()),
    MetricDef("bittensor_chain_finality_lag_blocks", "gauge", "Head minus finalized block.", ()),
    MetricDef("bittensor_chain_head_timestamp_seconds", "gauge", "Unix time stamped in the head block.", ()),
    MetricDef("bittensor_chain_rpc_latency_seconds", "gauge", "Round trip of a head-block read.", ()),
    # network overview (every subnet, cheap)
    MetricDef("bittensor_network_subnets", "gauge", "Number of subnets on the network.", ()),
    MetricDef("bittensor_network_subnet_neurons", "gauge", "Registered UIDs per subnet.", ("netuid", "state")),
    MetricDef(
        "bittensor_network_subnet_registration_burn_tao",
        "gauge",
        "TAO burned to register a UID, per subnet.",
        ("netuid",),
    ),
    MetricDef("bittensor_network_subnet_tempo_blocks", "gauge", "Blocks per epoch, per subnet.", ("netuid",)),
    # monitored subnets
    MetricDef(
        "bittensor_subnet_info", "gauge", "Monitored subnet name and token symbol.", ("netuid", "name", "symbol")
    ),
    MetricDef("bittensor_subnet_block", "gauge", "Block the metagraph was read at.", ("netuid",)),
    MetricDef(
        "bittensor_subnet_snapshot_age_seconds",
        "gauge",
        "Seconds since this subnet's metagraph was last read successfully. Grows while its reads fail.",
        ("netuid",),
    ),
    MetricDef("bittensor_subnet_neurons", "gauge", "Registered UIDs.", ("netuid",)),
    MetricDef("bittensor_subnet_max_neurons", "gauge", "UID capacity.", ("netuid",)),
    MetricDef("bittensor_subnet_validators", "gauge", "UIDs holding a validator permit.", ("netuid",)),
    MetricDef("bittensor_subnet_max_validators", "gauge", "Validator permit capacity.", ("netuid",)),
    MetricDef("bittensor_subnet_active_neurons", "gauge", "UIDs the chain marks active.", ("netuid",)),
    MetricDef("bittensor_subnet_tempo_blocks", "gauge", "Blocks per epoch.", ("netuid",)),
    MetricDef("bittensor_subnet_blocks_since_epoch", "gauge", "Blocks since the last epoch ran.", ("netuid",)),
    MetricDef("bittensor_subnet_blocks_until_epoch", "gauge", "Blocks until the next epoch.", ("netuid",)),
    MetricDef(
        "bittensor_subnet_activity_cutoff_blocks",
        "gauge",
        "Blocks without an update before a UID is marked inactive.",
        ("netuid",),
    ),
    MetricDef(
        "bittensor_subnet_immunity_period_blocks", "gauge", "Blocks a new UID is protected from pruning.", ("netuid",)
    ),
    MetricDef(
        "bittensor_subnet_weights_rate_limit_blocks", "gauge", "Minimum blocks between weight updates.", ("netuid",)
    ),
    MetricDef("bittensor_subnet_commit_reveal_enabled", "gauge", "1 if commit-reveal weights are on.", ("netuid",)),
    MetricDef("bittensor_subnet_registration_allowed", "gauge", "1 if registration is open.", ("netuid",)),
    MetricDef("bittensor_subnet_registration_burn_tao", "gauge", "TAO burned to register a UID.", ("netuid",)),
    MetricDef("bittensor_subnet_alpha_price_tao", "gauge", "Spot price of the subnet token in TAO.", ("netuid",)),
    MetricDef("bittensor_subnet_alpha_moving_price_tao", "gauge", "Moving average price in TAO.", ("netuid",)),
    MetricDef("bittensor_subnet_pool_tao", "gauge", "TAO reserve in the subnet pool.", ("netuid",)),
    MetricDef("bittensor_subnet_pool_alpha", "gauge", "Alpha reserve in the subnet pool.", ("netuid",)),
    MetricDef(
        "bittensor_subnet_unhealthy_neurons",
        "gauge",
        "UIDs with at least one issue, by worst severity and role.",
        ("netuid", "role", "severity"),
    ),
    MetricDef(
        "bittensor_subnet_stale_validators",
        "gauge",
        "Permit holders past the stale-weights warning threshold.",
        ("netuid",),
    ),
    # neurons
    MetricDef(
        "bittensor_neuron_info",
        "gauge",
        "Static facts about a UID.",
        ("netuid", "uid", "hotkey", "coldkey", "role", "alias", "axon", "identity"),
    ),
    MetricDef("bittensor_neuron_incentive", "gauge", "Incentive share, 0..1.", NEURON_LABELS),
    MetricDef("bittensor_neuron_consensus", "gauge", "Consensus score, 0..1.", NEURON_LABELS),
    MetricDef("bittensor_neuron_dividends", "gauge", "Dividend share, 0..1.", NEURON_LABELS),
    MetricDef("bittensor_neuron_emission_alpha", "gauge", "Alpha emitted to the UID in the last epoch.", NEURON_LABELS),
    MetricDef("bittensor_neuron_stake_alpha", "gauge", "Alpha staked on the hotkey.", NEURON_LABELS),
    MetricDef("bittensor_neuron_stake_tao", "gauge", "TAO (root) stake on the hotkey.", NEURON_LABELS),
    MetricDef("bittensor_neuron_stake_weight_alpha", "gauge", "Total stake weight in alpha.", NEURON_LABELS),
    MetricDef("bittensor_neuron_active", "gauge", "1 if the chain marks the UID active.", NEURON_LABELS),
    MetricDef("bittensor_neuron_validator_permit", "gauge", "1 if the UID holds a validator permit.", NEURON_LABELS),
    MetricDef("bittensor_neuron_last_update_block", "gauge", "Block of the UID's last update.", NEURON_LABELS),
    MetricDef(
        "bittensor_neuron_blocks_since_update",
        "gauge",
        "Blocks since the UID last updated (for validators: last set weights).",
        NEURON_LABELS,
    ),
    MetricDef(
        "bittensor_neuron_update_cutoff_ratio",
        "gauge",
        "blocks_since_update / activity_cutoff. At 1.0 the UID goes inactive.",
        NEURON_LABELS,
    ),
    MetricDef("bittensor_neuron_registered_block", "gauge", "Block the UID was registered at.", NEURON_LABELS),
    MetricDef("bittensor_neuron_immune", "gauge", "1 while inside the immunity period.", NEURON_LABELS),
    MetricDef("bittensor_neuron_immunity_remaining_blocks", "gauge", "Blocks of immunity left.", NEURON_LABELS),
    MetricDef(
        "bittensor_neuron_deregistration_rank",
        "gauge",
        "Position in the prune queue (1 = replaced first). Absent while immune.",
        NEURON_LABELS,
    ),
    MetricDef("bittensor_neuron_axon_serving", "gauge", "1 if an axon endpoint is published.", NEURON_LABELS),
    MetricDef(
        "bittensor_neuron_health_status", "gauge", "Worst issue severity: 0 ok, 1 warning, 2 critical.", NEURON_LABELS
    ),
    MetricDef(
        "bittensor_neuron_issue",
        "gauge",
        "One series per open health issue.",
        ("netuid", "uid", "hotkey", "role", "alias", "code", "severity"),
    ),
    # watched hotkeys
    MetricDef(
        "bittensor_watched_hotkey_registered",
        "gauge",
        "1 if a watched hotkey holds a UID on the subnet, 0 if it was deregistered.",
        ("netuid", "hotkey", "alias"),
    ),
    MetricDef(
        "bittensor_watched_hotkey_uid", "gauge", "Current UID of a watched hotkey.", ("netuid", "hotkey", "alias")
    ),
]

METRICS: dict[str, MetricDef] = {d.name: d for d in _DEFS}


@dataclass
class Family:
    definition: MetricDef
    samples: list[tuple[tuple[str, ...], float]] = field(default_factory=list)

    def add(self, labels: tuple, value: float | int | bool | None) -> None:
        if value is None:
            return
        value = float(value)
        if math.isnan(value):
            return
        self.samples.append((tuple("" if v is None else str(v) for v in labels), value))


def build_families(state: ExporterState) -> dict[str, Family]:
    fam = {name: Family(d) for name, d in METRICS.items()}
    s = state.settings

    fam["bittensor_exporter_build_info"].add((__version__, state.network), 1)
    fam["bittensor_exporter_up"].add((), 1 if state.last_ok else 0)
    fam["bittensor_exporter_polls_total"].add((), state.polls_total)
    for stage, count in sorted(state.errors_total.items()):
        fam["bittensor_exporter_poll_errors_total"].add((stage,), count)
    fam["bittensor_exporter_poll_duration_seconds"].add((), state.last_duration)
    if state.last_success:
        fam["bittensor_exporter_last_success_timestamp_seconds"].add((), state.last_success)

    snap = state.current_snapshot()
    if snap is None:
        return fam
    fam["bittensor_exporter_snapshot_age_seconds"].add((), state.snapshot_age())

    fam["bittensor_chain_head_block"].add((), snap.head_block)
    fam["bittensor_chain_finalized_block"].add((), snap.finalized_block)
    fam["bittensor_chain_finality_lag_blocks"].add((), snap.head_block - snap.finalized_block)
    fam["bittensor_chain_head_timestamp_seconds"].add((), snap.head_timestamp)
    fam["bittensor_chain_rpc_latency_seconds"].add((), snap.rpc_latency_seconds)

    if snap.overview:
        fam["bittensor_network_subnets"].add((), len(snap.overview))
        for o in snap.overview:
            fam["bittensor_network_subnet_neurons"].add((o.netuid, o.state), o.neuron_count)
            fam["bittensor_network_subnet_registration_burn_tao"].add((o.netuid,), o.burn_tao)
            fam["bittensor_network_subnet_tempo_blocks"].add((o.netuid,), o.tempo)

    for sub in snap.subnets:
        n = sub.netuid
        g = lambda name, value, n=n: fam[name].add((n,), value)  # noqa: E731
        fam["bittensor_subnet_info"].add((n, sub.name, sub.symbol), 1)
        g("bittensor_subnet_block", sub.block)
        if sub.fetched_at:
            g("bittensor_subnet_snapshot_age_seconds", max(0.0, state.now() - sub.fetched_at))
        g("bittensor_subnet_neurons", sub.num_uids)
        g("bittensor_subnet_max_neurons", sub.max_uids)
        g("bittensor_subnet_validators", sum(1 for x in sub.neurons if x.validator_permit))
        g("bittensor_subnet_max_validators", sub.max_validators)
        g("bittensor_subnet_active_neurons", sum(1 for x in sub.neurons if x.active))
        g("bittensor_subnet_tempo_blocks", sub.tempo)
        g("bittensor_subnet_blocks_since_epoch", sub.blocks_since_last_step)
        g("bittensor_subnet_blocks_until_epoch", max(0, sub.tempo - sub.blocks_since_last_step))
        g("bittensor_subnet_activity_cutoff_blocks", sub.activity_cutoff)
        g("bittensor_subnet_immunity_period_blocks", sub.immunity_period)
        g("bittensor_subnet_weights_rate_limit_blocks", sub.weights_rate_limit)
        g("bittensor_subnet_commit_reveal_enabled", sub.commit_reveal_enabled)
        g("bittensor_subnet_registration_allowed", sub.registration_allowed)
        g("bittensor_subnet_registration_burn_tao", sub.burn_tao)
        g("bittensor_subnet_alpha_price_tao", sub.price_tao)
        g("bittensor_subnet_alpha_moving_price_tao", sub.moving_price_tao)
        g("bittensor_subnet_pool_tao", sub.tao_in_pool)
        g("bittensor_subnet_pool_alpha", sub.alpha_in_pool)

        healths = {h.uid: h for h in evaluate_subnet(sub, s.thresholds)}
        unhealthy: dict[tuple[str, str], int] = {}
        stale = 0
        for h in healths.values():
            if h.issues:
                key = (h.role, "critical" if h.status == CRIT else "warning")
                unhealthy[key] = unhealthy.get(key, 0) + 1
            if any(i.code == "WEIGHTS_STALE" for i in h.issues):
                stale += 1
        for role in ("validator", "miner"):
            for sev in ("warning", "critical"):
                fam["bittensor_subnet_unhealthy_neurons"].add((n, role, sev), unhealthy.get((role, sev), 0))
        g("bittensor_subnet_stale_validators", stale)

        watches = {w.hotkey: w for w in s.watches_for(n)}
        for w in watches.values():
            neuron = sub.by_hotkey(w.hotkey)
            fam["bittensor_watched_hotkey_registered"].add((n, w.hotkey, w.label), neuron is not None)
            if neuron is not None:
                fam["bittensor_watched_hotkey_uid"].add((n, w.hotkey, w.label), neuron.uid)

        for neuron in sub.neurons:
            watch = watches.get(neuron.hotkey)
            if not _include(s.neuron_metrics, neuron.validator_permit, watch is not None):
                continue
            h = healths[neuron.uid]
            alias = watch.label if watch else ""
            role = role_of(neuron)
            labels = (n, neuron.uid, neuron.hotkey, role, alias)
            add = lambda name, value, labels=labels: fam[name].add(labels, value)  # noqa: E731
            fam["bittensor_neuron_info"].add(
                (
                    n,
                    neuron.uid,
                    neuron.hotkey,
                    neuron.coldkey,
                    role,
                    alias,
                    neuron.axon or "",
                    neuron.identity_name or "",
                ),
                1,
            )
            add("bittensor_neuron_incentive", neuron.incentive)
            add("bittensor_neuron_consensus", neuron.consensus)
            add("bittensor_neuron_dividends", neuron.dividends)
            add("bittensor_neuron_emission_alpha", neuron.emission)
            add("bittensor_neuron_stake_alpha", neuron.alpha_stake)
            add("bittensor_neuron_stake_tao", neuron.tao_stake)
            add("bittensor_neuron_stake_weight_alpha", neuron.total_stake)
            add("bittensor_neuron_active", neuron.active)
            add("bittensor_neuron_validator_permit", neuron.validator_permit)
            add("bittensor_neuron_last_update_block", neuron.last_update)
            add("bittensor_neuron_blocks_since_update", h.blocks_since_update)
            add("bittensor_neuron_update_cutoff_ratio", h.update_cutoff_ratio)
            add("bittensor_neuron_registered_block", neuron.block_at_registration)
            add("bittensor_neuron_immune", h.immune)
            add("bittensor_neuron_immunity_remaining_blocks", h.immunity_remaining_blocks)
            add("bittensor_neuron_deregistration_rank", h.deregistration_rank)
            add("bittensor_neuron_axon_serving", neuron.axon is not None)
            add("bittensor_neuron_health_status", h.status)
            for issue in h.issues:
                fam["bittensor_neuron_issue"].add(
                    (*labels, issue.code, "critical" if issue.severity == CRIT else "warning"), 1
                )
    return fam


def _include(mode: str, permit: bool, watched: bool) -> bool:
    if mode == "all":
        return True
    if mode == "validators":
        return permit or watched
    if mode == "watched":
        return watched
    return False


def watched_health(state: ExporterState) -> list[NeuronHealth]:
    """Health for every watched hotkey, including ones that lost their UID."""
    snap = state.current_snapshot()
    out: list[NeuronHealth] = []
    if snap is None:
        return out
    for sub in snap.subnets:
        healths = None
        for w in state.settings.watches_for(sub.netuid):
            neuron = sub.by_hotkey(w.hotkey)
            if neuron is None:
                out.append(not_registered(sub.netuid, w.hotkey))
                continue
            if healths is None:
                healths = {h.uid: h for h in evaluate_subnet(sub, state.settings.thresholds)}
            out.append(healths[neuron.uid])
    return out
