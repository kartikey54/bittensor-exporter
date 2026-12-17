#!/usr/bin/env python3
"""Write docs/metrics.md from the metric catalogue in bittensor_exporter.metrics."""

from pathlib import Path

from bittensor_exporter.metrics import METRICS

OUT = Path(__file__).resolve().parent.parent / "docs/metrics.md"

SECTIONS = [
    ("Exporter", "bittensor_exporter_"),
    ("Chain", "bittensor_chain_"),
    ("Network overview (every subnet)", "bittensor_network_"),
    ("Monitored subnets", "bittensor_subnet_"),
    ("Neurons (per UID)", "bittensor_neuron_"),
    ("Watched hotkeys", "bittensor_watched_"),
]


def render() -> str:
    lines = [
        "# Metrics reference",
        "",
        "Generated from the exporter's metric catalogue (`scripts/gen_metrics_doc.py`). "
        "All metrics are gauges unless marked counter. Per-UID labels: `netuid`, `uid`, `hotkey`, "
        "`role` (`validator` if the UID holds a validator permit, else `miner`) and `alias` "
        "(set for hotkeys you `--watch`, empty otherwise).",
        "",
        "Units: `_tao` and `_alpha` are whole tokens (not rao). `_blocks` are 12-second blocks. "
        "Scores (`incentive`, `consensus`, `dividends`) are shares from 0 to 1.",
        "",
    ]
    for title, prefix in SECTIONS:
        lines += [f"## {title}", "", "| Metric | Type | Labels | Meaning |", "|---|---|---|---|"]
        for name, d in METRICS.items():
            if name.startswith(prefix):
                labels = ", ".join(d.labels) or "-"
                lines.append(f"| `{name}` | {d.kind} | {labels} | {d.help} |")
        lines.append("")
    return "\n".join(lines)


if __name__ == "__main__":
    OUT.write_text(render())
    print(f"wrote {OUT}")
