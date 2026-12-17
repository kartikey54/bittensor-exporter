# Alert runbook

Rules live in [`deploy/prometheus/alerts.yml`](../deploy/prometheus/alerts.yml) (and as a `PrometheusRule` in
`deploy/kubernetes/prometheusrule.yaml`). They are unit tested with `promtool test rules` in CI.

Alerts about *your* neurons only fire for hotkeys you watch (`--watch alias=HOTKEY@NETUID`), because they
select `alias!=""`. Nobody wants to be paged for a stranger's miner.

Quick triage for any neuron alert:

```bash
bittensor-exporter check --netuids <netuid> --watch <alias>=<hotkey>@<netuid>
```

It prints the same health rules the alerts use, with exit code 0 / 1 / 2 for ok / warning / critical.

## Exporter and chain

## BittensorExporterDown
Prometheus cannot scrape the exporter. Check the container (`docker compose ps`, `docker compose logs exporter`)
or the pod. Until this clears, every other Bittensor alert is blind.

## BittensorChainUnreachable
The exporter runs but its chain reads fail. Look at `bittensor_exporter_poll_errors_total` by `stage`:
`chain` means the endpoint itself is down or refusing connections. Try another endpoint with
`--network wss://...` (your own subtensor node is best). The exporter keeps serving the last good snapshot for up
to 10 poll intervals, then withholds chain series so dashboards do not show frozen numbers as live.

## BittensorChainHeadStalled
No new block in over two minutes, measured from the block's own timestamp. If public explorers show new blocks,
your RPC node is stuck: restart or resync it. Validators that read through the same node will also stall.

## BittensorFinalityLagging
GRANDPA finality is more than 20 blocks behind the head. Usually a network-wide event. Avoid acting on
unfinalized state (stake moves, registrations) until it recovers.

## BittensorRPCSlow
The head-block read averages over 2 s. Slow RPC delays weight setting for validators sharing the endpoint.
Move to a closer or dedicated node.

## BittensorSubnetDataStale
The chain head reads fine but one subnet's metagraph read keeps failing, so its numbers are old
(`bittensor_subnet_snapshot_age_seconds`). The exporter drops the subnet entirely after ten poll intervals rather
than serve frozen data. Check `bittensor_exporter_poll_errors_total{stage="metagraph:<netuid>"}` and the exporter
log; a runtime upgrade that the installed SDK cannot decode is the usual cause (upgrade `bittensor`).

## BittensorPollErrors
More than three failed reads in 15 minutes at one stage. Transient RPC errors are retried with backoff; a steady
rate means a bad endpoint or an SDK/runtime mismatch. The `stage` label says which read fails.

## Your neurons

## BittensorHotkeyDeregistered
A watched hotkey no longer holds a UID on the subnet: a new registration replaced it. It earns nothing until it is
registered again (`btcli subnets register`). Check the prune queue panel first: if your other UIDs are near the
front, fix their scores before paying to register again.

## BittensorHotkeyUIDChanged
The hotkey was deregistered and registered again and now has a different UID. Update anything keyed by UID.

## BittensorValidatorInactive
The validator has not set weights within the subnet's `activity_cutoff`, so the chain marks it inactive and it
earns no dividends. Check, in order: the validator process is running; its logs for `set_weights` errors; the
wallet hotkey is loaded; the RPC endpoint is reachable; the subnet's `weights_version` matches your code.

## BittensorValidatorWeightsStale
Warning at 50% and critical at 80% of the activity cutoff since the last weights. A healthy validator shows a
saw-tooth on the "Weight freshness" panel. A line that keeps climbing means weights are not landing. Common
causes: crashed loop, `set_weights` rate limit (`bittensor_subnet_weights_rate_limit_blocks`), failed
commit-reveal reveals (`bittensor_subnet_commit_reveal_enabled`), or RPC errors.

## BittensorValidatorPermitLost
The hotkey held a validator permit in the last 6 hours and no longer does. Permits go to the top
`max_validators` UIDs by stake. Without one, weights are ignored and dividends stop. Add stake or attract
delegation.

## BittensorMinerZeroIncentive
A miner past its immunity period earned no incentive for 30 minutes. Validators are scoring it zero. Check that the
axon is reachable from outside (`bittensor_neuron_axon_serving`, firewall, port), that the miner answers
the subnet's current task, and that its version matches the subnet.

## BittensorMinerDeregistrationRisk
The miner is in the first three places of the prune queue: on a full subnet, the next registrations replace the
lowest-emission non-immune UIDs first. Improve its score quickly or expect to be replaced. The rank is a
heuristic (lowest last-epoch emission, older registration first) because recent runtimes no longer publish
`pruning_score`.

## BittensorImmunityEndingSoon
The UID leaves its immunity period in under 300 blocks (one hour). After that it can be pruned. Make sure it
earns emission before then.

## BittensorEmissionDrop
Emission fell under half of its 6-hour average for 30 minutes. Compare incentive (miners) or dividends
(validators) on the dashboard to see whether the cause is your score or the subnet's price and emission share.

## Subnet owners

## BittensorSubnetEpochOverdue
More than 1.5 tempos have passed since the subnet's last epoch. Check the subnet's state on chain and for
network-wide incidents.

## BittensorSubnetStaleValidators
Some permit holders are past 50% of the activity cutoff. Many inactive permit holders mean the subnet's
consensus rests on fewer validators than it looks.

## BittensorSubnetRegistrationBurnSpike
The registration burn doubled against its 24-hour average: a registration wave is under way. Expect
low-emission UIDs to be pruned.
