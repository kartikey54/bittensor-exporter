# bittensor-exporter

**Prometheus and OpenTelemetry metrics, a Grafana dashboard and tested alert rules for Bittensor validators, miners and subnets.**

[![ci](https://github.com/kartikey54/bittensor-exporter/actions/workflows/ci.yml/badge.svg)](https://github.com/kartikey54/bittensor-exporter/actions/workflows/ci.yml)
![license](https://img.shields.io/badge/license-Apache--2.0-blue)

**Demo video (1:55):** [bittensor-exporter-demo.mp4](https://github.com/kartikey54/bittensor-exporter/releases/download/v0.1.0/bittensor-exporter-demo.mp4)

![Grafana dashboard: watched validators and miners on mainnet subnets 1 and 64](docs/img/dashboard-top.png)

## Why

A Bittensor validator earns nothing once it stops setting weights for one activity cutoff, about 16 hours.
A miner earns nothing once validators score it zero, and it gets replaced by the next registration.
Today most operators find out from a block explorer, after the money is gone.

The rest of the infrastructure world solved this years ago with Prometheus, Grafana and alerting.
I could not find a public Prometheus exporter or Grafana dashboard for Bittensor neurons. The Subtensor node's own metrics cover block import and peers,
not whether *your* validator set weights or *your* miner is about to be pruned.

`bittensor-exporter` closes that gap. It reads the chain (read only, no wallet), turns each subnet's
metagraph into clean metrics and health signals, and ships the dashboard and alerts to act on them.
It fits the stack you already run: Prometheus, Grafana, Alertmanager, Kubernetes, or any OpenTelemetry backend.

On its first run against mainnet it found 10 validators on subnets 1 and 64 that hold a validator permit
but have not set weights for weeks or months. Each one occupies a permit slot and earns nothing.

## Quickstart

One command brings up the exporter, Prometheus (with 20 alert rules) and Grafana (with the dashboard):

```bash
git clone https://github.com/kartikey54/bittensor-exporter && cd bittensor-exporter
BT_EXPORTER_NETUIDS=1,64 BT_EXPORTER_WATCH="my-vali=5F...YOUR_HOTKEY@1" docker compose up -d
```

- Grafana: http://localhost:3000 (the dashboard is the home page)
- Prometheus and its alerts: http://localhost:9090/alerts
- Raw metrics: http://localhost:9946/metrics, health JSON: http://localhost:9946/api/health

Replace the hotkey with yours (`@NETUID` is required when you monitor several subnets). No wallet, keys or
funds are needed. Ports bind to localhost only. Copy `.env.example` to `.env` to keep your settings.

### Without Docker

```bash
pip install "git+https://github.com/kartikey54/bittensor-exporter"
bittensor-exporter serve --netuids 1 --watch my-vali=5F...@1      # metrics on :9946
```

Then point Prometheus at it and import [`deploy/grafana/dashboards/bittensor-subnet-health.json`](deploy/grafana/dashboards/bittensor-subnet-health.json).

### One-shot check (cron, CI, Nagios, a shell)

```console
$ bittensor-exporter check --netuids 1,64 --watch vali-a=5HbNZ7...@1 --watch miner-edge=5G1Kux...@1 --watch vali-idle=5G6wUY...@64
finney head #9744749 (finalized #9744747), rpc 1121 ms
  subnet 1 Apex: 256/256 UIDs, epoch in 45 blocks, activity cutoff 4950
  subnet 64 Chutes: 256/256 UIDs, epoch in 134 blocks, activity cutoff 5000
STATUS     SN  UID ROLE         HOTKEY       DETAIL
CRITICAL   64   82 validator    5G6wUYjqDJ.. inactive: no weights set for 624068 blocks (activity cutoff 5000), earning nothing
WARNING     1  141 miner        5G1KuxpMoq.. miner out of immunity earned no incentive last epoch; #1 in line to be replaced by the next registration
OK          1  252 validator    5HbNZ77cXQ.. updated 56 blocks ago
CRITICAL: 2 of 3 with issues
$ echo $?
2
```

Exit codes follow the Nagios convention: 0 ok, 1 warning, 2 critical, 3 unknown. `--json` prints machine-readable
output. Without `--watch` it reports every UID with an issue on the subnets you name.

## What you get

| | |
|---|---|
| **Exporter** | 61 metric families: chain head, finality lag and RPC latency; every subnet's size, burn and tempo; per monitored subnet: epoch timing, permits, pool, price, registration; per UID: incentive, consensus, dividends, emission, stakes, last update, immunity, axon, prune-queue rank and health. [Full reference](docs/metrics.md). |
| **Health rules** | Validator inactive, weights stale (50% / 80% of the activity cutoff), no dividends, permit lost; miner zero incentive, deregistration risk, immunity ending; watched hotkey deregistered or moved UID. Each issue is a metric (`bittensor_neuron_issue{code,severity}`), a CLI row and a JSON entry. |
| **Grafana dashboard** | Your neurons at the top (health table, weight-freshness saw-tooth, emission, stake), then subnet health (every validator's weight freshness, prune queue, issues by type, top miners), then chain and exporter health. Subnet and watched-hotkey selectors. Firing alerts drawn as annotations. |
| **Alert rules** | 20 Prometheus rules with summaries and a [runbook](docs/alerts.md), unit tested with `promtool test rules`. Also shipped as a Kubernetes `PrometheusRule`. |
| **OpenTelemetry** | `--otlp` pushes the same metrics over OTLP using the standard `OTEL_EXPORTER_OTLP_*` variables (Grafana Cloud, Honeycomb, Datadog, New Relic...). Or run the bundled OpenTelemetry Collector profile. |
| **Kubernetes** | Hardened Deployment (non-root, read-only root filesystem), Service, ServiceMonitor and PrometheusRule for kube-prometheus-stack in [`deploy/kubernetes`](deploy/kubernetes). |

![Subnet health: every validator's weight freshness, the prune queue and open issues](docs/img/dashboard-subnet.png)

![Chain and exporter health](docs/img/dashboard-chain.png)

## How it works

```mermaid
flowchart LR
  chain[("Subtensor<br/>finney / test / your node")] -- "read-only RPC<br/>1 poll per interval" --> poller
  subgraph exporter [bittensor-exporter]
    poller[Poller thread] --> snap[ChainSnapshot<br/>plain dataclasses]
    snap --> health[Health rules]
    snap --> cat[Metric catalogue]
    health --> cat
    cat --> prom["/metrics"]
    cat --> otel[OTLP push]
    health --> api["/api/health, check CLI"]
  end
  prom --> P[(Prometheus<br/>+ alert rules)] --> G[Grafana dashboard]
  P --> AM[Alertmanager]
  otel --> O[(Any OTLP backend)]
```

Design choices an SRE will care about:

- **Scrapes never touch the chain.** One background thread polls every `--interval` seconds (default 60, five blocks).
  Any number of Prometheus servers can scrape without adding RPC load. One poll reads the head, the finalized head
  and one metagraph runtime call per subnet, about one second each.
- **Honest staleness.** If a subnet read fails, its last good copy is kept, its own
  `bittensor_subnet_snapshot_age_seconds` keeps growing, and the failure is counted in
  `bittensor_exporter_poll_errors_total{stage}` (both alerted on). After ten intervals the subnet is dropped instead
  of serving frozen numbers as live; the same goes for the whole snapshot if the chain is unreachable. `/healthz`
  fails while any monitored subnet has no usable data, and `check` exits 3 (unknown) rather than "OK".
- **Cardinality under control.** A full subnet is 256 UIDs times about 20 series. `--neuron-metrics validators` or
  `watched` cuts that to the UIDs you care about while subnet aggregates stay.
- **One catalogue.** Every metric is declared once. The Prometheus collector, the OpenTelemetry bridge,
  `docs/metrics.md` and the tests all read it, and CI fails if the dashboard or an alert queries a metric that
  does not exist.
- **SDK-proof.** The SDK's `Metagraph` is converted to plain dataclasses at the edge. The same snapshot can be
  recorded (`bittensor-exporter snapshot -o file.json`) and replayed offline (`--replay file.json`) for demos and tests.
- **Read only.** No wallet is loaded and nothing is signed. The container runs as a non-root user.

## Configuration

Every flag has an environment variable (flags win).

| Flag | Env | Default | Meaning |
|---|---|---|---|
| `--network` | `BT_EXPORTER_NETWORK` | `finney` | `finney`, `test`, `local` or a `ws(s)://` endpoint. Use your own node for production. |
| `--netuids` | `BT_EXPORTER_NETUIDS` | `1` | Subnets to monitor in depth, comma separated. |
| `--watch` | `BT_EXPORTER_WATCH` | | `alias=HOTKEY@NETUID`, repeatable (comma separated in env). Alerts about your neurons key off these. |
| `--interval` | `BT_EXPORTER_INTERVAL` | `60` | Seconds between chain polls. Minimum 5. |
| `--neuron-metrics` | `BT_EXPORTER_NEURON_METRICS` | `all` | `all`, `validators`, `watched` or `none`. |
| `--no-overview` | `BT_EXPORTER_OVERVIEW=false` | on | Skip the all-subnets overview read. |
| `--port` / `--listen` | `BT_EXPORTER_PORT` / `_LISTEN` | `9946` / `0.0.0.0` | HTTP endpoint. |
| `--otlp` | `OTEL_EXPORTER_OTLP_ENDPOINT` | off | Push metrics over OTLP as well. Needs `pip install "bittensor-exporter[otel]"`. |
| `--replay` | `BT_EXPORTER_REPLAY` | | Serve a recorded snapshot instead of the chain. |

## Health rules

| Code | Who | Severity | Fires when |
|---|---|---|---|
| `INACTIVE` | validator | critical | The chain marks it inactive: no weights within the activity cutoff. |
| `WEIGHTS_STALE` | validator | warning / critical | 50% / 80% of the activity cutoff has passed since its last weights. |
| `NO_DIVIDENDS` | validator | warning | Active permit holder out of immunity with zero dividends. |
| `ZERO_INCENTIVE` | miner | warning | Out of immunity and earning no incentive. |
| `DEREGISTRATION_RISK` | miner | warning | Among the first 3 non-immune UIDs to be replaced by the next registration. |
| `NOT_REGISTERED` | watched hotkey | critical | The hotkey holds no UID on the subnet. |

The prune-queue rank orders non-immune UIDs by last-epoch emission, older registration first. Recent runtimes no
longer publish `pruning_score`, so treat it as an early warning, not a promise of which UID the chain picks.
Miners are not flagged for the chain's "inactive" flag: they rarely call the chain after registering, so it is
normal for them.

## Development

```bash
uv venv && uv pip install -e ".[dev,otel]"
pytest                      # 46 offline tests on a recorded mainnet snapshot, no network
pytest -m live              # read-only checks against finney (BT_LIVE_NETWORK=test for testnet)
promtool test rules deploy/prometheus/alerts_test.yml
python scripts/gen_dashboard.py && python scripts/gen_k8s_rules.py && python scripts/gen_metrics_doc.py
```

CI runs lint, the unit tests on Python 3.10 to 3.13, `promtool` rule tests, live reads of mainnet and testnet
(also daily, so SDK or runtime changes surface fast), a full `docker compose up` that checks Prometheus scrapes
the exporter and Grafana answers the dashboard's queries, a gitleaks scan, and publishes a multi-arch image to
`ghcr.io/kartikey54/bittensor-exporter`.

## Roadmap

- Validator consensus alignment (weights vs consensus) from the full weights matrix, behind a flag because of its size.
- Axon reachability probes for watched miners.
- Commit-reveal reveal-failure detection.
- A Helm chart.

## Hackathon note

Built for the 2026 Bittensor Global Hackathon, Developer Tools and Infrastructure track. Everything in this
repository was written during the hackathon. Example hotkeys in docs and screenshots are public mainnet UIDs
picked to show each health state; the aliases are made up.

## License

Apache-2.0
