#!/usr/bin/env python3
"""Generate deploy/grafana/dashboards/bittensor-subnet-health.json.

The dashboard is code so it can be reviewed and diffed; CI checks the committed
JSON matches this script and that every metric it queries exists.
Run: python scripts/gen_dashboard.py
"""

from __future__ import annotations

import json
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "deploy/grafana/dashboards/bittensor-subnet-health.json"
DS = {"type": "prometheus", "uid": "${datasource}"}
SN = 'netuid=~"$netuid"'
W = f'{SN}, alias=~"$alias", alias!=""'
# the first five UIDs of each subnet's prune queue
Q5 = "bittensor_neuron_deregistration_rank{{{sel}}} <= 5"

_id = 0


def nid() -> int:
    global _id
    _id += 1
    return _id


def target(expr: str, legend: str = "", ref: str = "A", instant: bool = False, table: bool = False) -> dict:
    t = {"datasource": DS, "expr": expr, "refId": ref, "legendFormat": legend or "__auto"}
    if instant:
        t["instant"] = True
        t["range"] = False
    if table:
        t["format"] = "table"
    return t


def stat(
    title,
    expr,
    x,
    y,
    w=4,
    h=4,
    unit="none",
    thresholds=None,
    legend="",
    desc="",
    decimals=None,
    mappings=None,
    color_mode="value",
    text_mode="auto",
):
    p = {
        "id": nid(),
        "type": "stat",
        "title": title,
        "description": desc,
        "datasource": DS,
        "gridPos": {"x": x, "y": y, "w": w, "h": h},
        "targets": [target(expr, legend, instant=True)],
        "options": {
            "reduceOptions": {"calcs": ["lastNotNull"], "fields": "", "values": False},
            "colorMode": color_mode,
            "graphMode": "none",
            "textMode": text_mode,
            "justifyMode": "center",
        },
        "fieldConfig": {
            "defaults": {"unit": unit, "thresholds": thresholds or _th([(None, "green")]), "mappings": mappings or []},
            "overrides": [],
        },
    }
    if decimals is not None:
        p["fieldConfig"]["defaults"]["decimals"] = decimals
    return p


def _th(steps):
    return {"mode": "absolute", "steps": [{"color": c, "value": v} for v, c in steps]}


def timeseries(
    title, targets, x, y, w=12, h=8, unit="none", desc="", thresholds=None, max_=None, stack=False, draw_threshold=False
):
    defaults = {"unit": unit, "custom": {"lineWidth": 2, "fillOpacity": 8, "showPoints": "never", "spanNulls": True}}
    if stack:
        defaults["custom"]["stacking"] = {"mode": "normal"}
    if thresholds:
        defaults["thresholds"] = thresholds
        if draw_threshold:
            defaults["custom"]["thresholdsStyle"] = {"mode": "line+area"}
    if max_ is not None:
        defaults["max"] = max_
    return {
        "id": nid(),
        "type": "timeseries",
        "title": title,
        "description": desc,
        "datasource": DS,
        "gridPos": {"x": x, "y": y, "w": w, "h": h},
        "targets": targets,
        "options": {
            "legend": {"displayMode": "list", "placement": "bottom", "showLegend": True},
            "tooltip": {"mode": "multi", "sort": "desc"},
        },
        "fieldConfig": {"defaults": defaults, "overrides": []},
    }


def row(title, y):
    return {
        "id": nid(),
        "type": "row",
        "title": title,
        "collapsed": False,
        "gridPos": {"x": 0, "y": y, "w": 24, "h": 1},
        "panels": [],
    }


def neuron_table(title, metrics, x, y, w, h, desc="", selector=W, sort_by="Health"):
    """One instant query per column, merged on (netuid, uid, hotkey)."""
    targets = []
    rename = {}
    for i, (col, expr) in enumerate(metrics):
        ref = chr(ord("A") + i)
        targets.append(target(expr.format(sel=selector), ref=ref, instant=True, table=True))
        rename[f"Value #{ref}"] = col
    keep = {"netuid": False, "uid": False, "alias": False, "role": False, "hotkey": False}
    exclude = {
        "Time": True,
        "__name__": True,
        "instance": True,
        "job": True,
        "coldkey": True,
        "axon": True,
        "identity": True,
        "code": True,
        "severity": True,
    }
    rename.update({"netuid": "SN", "uid": "UID", "alias": "Alias", "role": "Role", "hotkey": "Hotkey"})
    order = ["netuid", "uid", "alias", "role", "hotkey"] + [f"Value #{chr(ord('A') + i)}" for i in range(len(metrics))]
    return {
        "id": nid(),
        "type": "table",
        "title": title,
        "description": desc,
        "datasource": DS,
        "gridPos": {"x": x, "y": y, "w": w, "h": h},
        "targets": targets,
        "transformations": [
            # drop Time and __name__ (differs per metric) so merge joins rows on the neuron labels
            {"id": "organize", "options": {"excludeByName": {"Time": True, "__name__": True}}},
            {"id": "merge", "options": {}},
            {
                "id": "organize",
                "options": {
                    "excludeByName": {**exclude, **{k: v for k, v in keep.items()}},
                    "indexByName": {k: i for i, k in enumerate(order)},
                    "renameByName": rename,
                },
            },
        ],
        "options": {"showHeader": True, "cellHeight": "sm", "sortBy": [{"displayName": sort_by, "desc": True}]},
        "fieldConfig": {
            "defaults": {"custom": {"align": "auto", "cellOptions": {"type": "auto"}}},
            "overrides": [
                _ov("Hotkey", {"custom.width": 170}),
                _ov("SN", {"custom.width": 50}),
                _ov("UID", {"custom.width": 60}),
                _ov("Role", {"custom.width": 90}),
                _ov("Alias", {"custom.width": 110}),
                _ov(
                    "Health",
                    {
                        "mappings": [
                            {
                                "type": "value",
                                "options": {
                                    "0": {"text": "OK", "color": "green", "index": 0},
                                    "1": {"text": "WARN", "color": "orange", "index": 1},
                                    "2": {"text": "CRIT", "color": "red", "index": 2},
                                },
                            }
                        ],
                        "custom.cellOptions": {"type": "color-background", "mode": "basic"},
                    },
                ),
                _ov(
                    "Cutoff used",
                    {
                        "unit": "percentunit",
                        "decimals": 0,
                        "thresholds": _th([(None, "green"), (0.5, "orange"), (0.8, "red")]),
                        "custom.cellOptions": {"type": "gauge", "mode": "basic"},
                        "max": 1,
                        "min": 0,
                    },
                ),
                _ov("Incentive", {"decimals": 4}),
                _ov("Dividends", {"decimals": 4}),
                _ov("Emission (α/epoch)", {"decimals": 3}),
                _ov("Stake (α)", {"unit": "short", "decimals": 0}),
                _ov(
                    "Prune rank",
                    {
                        "thresholds": _th([(None, "red"), (4, "orange"), (11, "green")]),
                        "custom.cellOptions": {"type": "color-text"},
                    },
                ),
            ],
        },
    }


def _ov(name, props):
    return {
        "matcher": {"id": "byName", "options": name},
        "properties": [{"id": k, "value": v} for k, v in props.items()],
    }


def build() -> dict:
    panels = []
    y = 0
    # ---- Your neurons -----------------------------------------------------------------------------
    panels.append(row("Your neurons (watched hotkeys)", y))
    y += 1
    panels += [
        stat(
            "Watched UIDs registered",
            f'sum(bittensor_watched_hotkey_registered{{{SN}, alias=~"$alias"}})',
            0,
            y,
            desc="Watched hotkeys that still hold a UID. Drops when one is deregistered.",
            thresholds=_th([(None, "blue")]),
        ),
        stat(
            "Deregistered",
            f'count(bittensor_watched_hotkey_registered{{{SN}, alias=~"$alias"}} == 0) or vector(0)',
            4,
            y,
            thresholds=_th([(None, "green"), (1, "red")]),
            desc="Watched hotkeys that lost their UID.",
        ),
        stat(
            "Critical",
            f"count(bittensor_neuron_health_status{{{W}}} == 2) or vector(0)",
            8,
            y,
            thresholds=_th([(None, "green"), (1, "red")]),
            desc="Watched UIDs with a critical issue.",
        ),
        stat(
            "Warnings",
            f"count(bittensor_neuron_health_status{{{W}}} == 1) or vector(0)",
            12,
            y,
            thresholds=_th([(None, "green"), (1, "orange")]),
            desc="Watched UIDs with a warning.",
        ),
        stat(
            "Emission, last epoch",
            f"sum(bittensor_neuron_emission_alpha{{{W}}})",
            16,
            y,
            unit="none",
            decimals=2,
            desc="Alpha emitted to all watched UIDs in their subnets' last epochs.",
            thresholds=_th([(None, "purple")]),
        ),
        stat(
            "Next epoch in",
            f"min(bittensor_subnet_blocks_until_epoch{{{SN}}}) * 12",
            20,
            y,
            unit="s",
            desc="Time until the soonest epoch among the selected subnets (12 s blocks).",
            thresholds=_th([(None, "text")]),
        ),
    ]
    y += 4
    panels.append(
        neuron_table(
            "Watched UIDs",
            [
                ("Health", "bittensor_neuron_health_status{{{sel}}}"),
                ("Cutoff used", 'clamp_max(bittensor_neuron_update_cutoff_ratio{{{sel}, role="validator"}}, 1)'),
                ("Blocks since update", "bittensor_neuron_blocks_since_update{{{sel}}}"),
                ("Incentive", "bittensor_neuron_incentive{{{sel}}}"),
                ("Dividends", "bittensor_neuron_dividends{{{sel}}}"),
                ("Emission (α/epoch)", "bittensor_neuron_emission_alpha{{{sel}}}"),
                ("Stake (α)", "bittensor_neuron_stake_weight_alpha{{{sel}}}"),
                ("Prune rank", "bittensor_neuron_deregistration_rank{{{sel}}}"),
                ("Immunity left", "bittensor_neuron_immunity_remaining_blocks{{{sel}}}"),
            ],
            0,
            y,
            24,
            7,
            desc="One row per watched UID. Cutoff used = blocks since last weights / activity cutoff; at 100% a "
            "validator goes inactive. Prune rank 1 = first to be replaced by the next registration.",
        )
    )
    y += 7
    panels.append(
        neuron_table(
            "Open issues",
            [("Issue", "bittensor_neuron_issue{{{sel}}}")],
            0,
            y,
            24,
            5,
            selector=W,
            sort_by="SN",
            desc="Every open health issue on watched UIDs, with its code and severity.",
        )
    )
    # show code and severity columns for the issue table
    issues = panels[-1]
    issues["transformations"][2]["options"]["excludeByName"].update(
        {"code": False, "severity": False, "Issue": True, "Value": True, "Value #A": True}
    )
    issues["transformations"][2]["options"]["renameByName"].update({"code": "Code", "severity": "Severity"})
    issues["fieldConfig"]["overrides"].append(
        _ov(
            "Severity",
            {
                "mappings": [
                    {
                        "type": "value",
                        "options": {
                            "critical": {"color": "red", "index": 0},
                            "warning": {"color": "orange", "index": 1},
                        },
                    }
                ],
                "custom.cellOptions": {"type": "color-text"},
            },
        )
    )
    y += 5
    th_cut = _th([(None, "green"), (0.5, "orange"), (0.8, "red")])
    panels += [
        timeseries(
            "Weight freshness (share of activity cutoff)",
            [
                target(
                    f'clamp_max(bittensor_neuron_update_cutoff_ratio{{{W}, role="validator"}}, 1)',
                    "{{alias}} SN{{netuid}} UID {{uid}}",
                )
            ],
            0,
            y,
            unit="percentunit",
            thresholds=th_cut,
            draw_threshold=True,
            max_=1,
            desc="Saw-tooth is healthy: it resets each time weights land. A line that keeps climbing "
            "toward the red band is a validator that stopped setting weights.",
        ),
        timeseries(
            "Emission per epoch (α)",
            [target(f"bittensor_neuron_emission_alpha{{{W}}}", "{{alias}} SN{{netuid}} UID {{uid}}")],
            12,
            y,
            desc="Alpha emitted to each watched UID in the last epoch.",
        ),
    ]
    y += 8
    panels += [
        timeseries(
            "Incentive and dividends",
            [
                target(f'bittensor_neuron_incentive{{{W}, role="miner"}}', "incentive {{alias}}"),
                target(f'bittensor_neuron_dividends{{{W}, role="validator"}}', "dividends {{alias}}", "B"),
            ],
            0,
            y,
            unit="percentunit",
            desc="Miner incentive share and validator dividend share, 0-100%.",
        ),
        timeseries(
            "Stake weight (α)",
            [target(f"bittensor_neuron_stake_weight_alpha{{{W}}}", "{{alias}} SN{{netuid}}")],
            12,
            y,
            unit="short",
            desc="Total stake weight behind each watched hotkey.",
        ),
    ]
    y += 8
    # ---- Subnet ----------------------------------------------------------------------------------
    panels.append(row("Subnet health", y))
    y += 1
    panels += [
        stat(
            "UIDs",
            f"sum(bittensor_subnet_neurons{{{SN}}})",
            0,
            y,
            legend="",
            thresholds=_th([(None, "blue")]),
            desc="Registered UIDs across the selected subnets.",
        ),
        stat(
            "Validators with permit",
            f"sum(bittensor_subnet_validators{{{SN}}})",
            4,
            y,
            thresholds=_th([(None, "blue")]),
        ),
        stat(
            "Inactive permit holders",
            f'count(bittensor_neuron_active{{{SN}, role="validator"}} == 0) or vector(0)',
            8,
            y,
            thresholds=_th([(None, "green"), (1, "orange")]),
            desc="Validators holding a permit slot but not setting weights. They take a permit and earn nothing.",
        ),
        stat(
            "Late validators",
            f"sum(bittensor_subnet_stale_validators{{{SN}}})",
            12,
            y,
            thresholds=_th([(None, "green"), (1, "orange")]),
            desc="Active permit holders past 50% of the activity cutoff since their last weights.",
        ),
        stat(
            "Registration burn",
            f"max(bittensor_subnet_registration_burn_tao{{{SN}}})",
            16,
            y,
            decimals=4,
            unit="none",
            thresholds=_th([(None, "text")]),
            desc="TAO burned to register a UID now.",
        ),
        stat(
            "Alpha price",
            f"max(bittensor_subnet_alpha_price_tao{{{SN}}})",
            20,
            y,
            decimals=5,
            thresholds=_th([(None, "text")]),
            desc="Spot price of the subnet token in TAO.",
        ),
    ]
    y += 4
    panels.append(
        {
            "id": nid(),
            "type": "bargauge",
            "title": "Every validator: weight freshness",
            "datasource": DS,
            "description": "All permit holders by share of the activity cutoff used since they last set weights. "
            "Red bars at 100% are inactive validators occupying permit slots.",
            "gridPos": {"x": 0, "y": y, "w": 12, "h": 12},
            "targets": [
                target(
                    f'sort_desc(clamp_max(bittensor_neuron_update_cutoff_ratio{{{SN}, role="validator"}}, 1))',
                    "SN{{netuid}} UID {{uid}} {{alias}}",
                    instant=True,
                )
            ],
            "options": {
                "orientation": "horizontal",
                "displayMode": "gradient",
                "showUnfilled": True,
                "valueMode": "color",
                "namePlacement": "left",
                "sizing": "manual",
                "minVizHeight": 14,
                "maxVizHeight": 18,
                "reduceOptions": {"calcs": ["lastNotNull"], "fields": "", "values": False},
            },
            "fieldConfig": {
                "defaults": {"unit": "percentunit", "min": 0, "max": 1, "decimals": 0, "thresholds": th_cut},
                "overrides": [],
            },
        }
    )
    panels.append(
        neuron_table(
            "Prune queue: first 5 UIDs to be replaced, per subnet",
            [
                ("Prune rank", "bittensor_neuron_deregistration_rank{{{sel}}} <= 5"),
                ("Emission (α/epoch)", f"bittensor_neuron_emission_alpha{{{{{{sel}}}}}} and on (netuid, uid) {Q5}"),
                ("Incentive", f"bittensor_neuron_incentive{{{{{{sel}}}}}} and on (netuid, uid) {Q5}"),
            ],
            12,
            y,
            12,
            6,
            selector=SN,
            sort_by="Prune rank",
            desc="Non-immune UIDs with the lowest emission go first when a new registration arrives on a full subnet. "
            "Heuristic: recent runtimes no longer publish pruning_score.",
        )
    )
    panels[-1]["options"]["sortBy"] = [{"displayName": "Prune rank", "desc": False}]
    panels.append(
        {
            "id": nid(),
            "type": "table",
            "title": "Open issues by type",
            "datasource": DS,
            "gridPos": {"x": 12, "y": y + 6, "w": 12, "h": 6},
            "description": "Count of UIDs per issue code across the selected subnets.",
            "targets": [
                target(
                    f"count by (netuid, role, code, severity) (bittensor_neuron_issue{{{SN}}})",
                    instant=True,
                    table=True,
                )
            ],
            "transformations": [
                {
                    "id": "organize",
                    "options": {
                        "excludeByName": {"Time": True},
                        "renameByName": {
                            "Value": "UIDs",
                            "netuid": "SN",
                            "role": "Role",
                            "code": "Code",
                            "severity": "Severity",
                        },
                    },
                }
            ],
            "options": {"showHeader": True, "cellHeight": "sm", "sortBy": [{"displayName": "UIDs", "desc": True}]},
            "fieldConfig": {"defaults": {}, "overrides": []},
        }
    )
    y += 12
    panels += [
        timeseries(
            "Top 10 miners by incentive",
            [target(f'topk(10, bittensor_neuron_incentive{{{SN}, role="miner"}})', "SN{{netuid}} UID {{uid}}")],
            0,
            y,
            unit="percentunit",
            desc="The ten miners earning the largest incentive share.",
        ),
        timeseries(
            "Registration burn (τ) and epoch progress",
            [
                target(f"bittensor_subnet_registration_burn_tao{{{SN}}}", "burn SN{{netuid}}"),
                target(
                    f"bittensor_subnet_blocks_since_epoch{{{SN}}} / bittensor_subnet_tempo_blocks{{{SN}}}",
                    "epoch progress SN{{netuid}}",
                    "B",
                ),
            ],
            12,
            y,
            desc="Burn cost rises during registration waves. Epoch progress resets each tempo.",
        ),
    ]
    y += 8
    # ---- Chain and exporter ---------------------------------------------------------------------
    panels.append(row("Chain and exporter", y))
    y += 1
    panels += [
        stat("Head block", "max(bittensor_chain_head_block)", 0, y, thresholds=_th([(None, "text")]), decimals=0),
        stat(
            "Seconds since last block",
            "time() - max(bittensor_chain_head_timestamp_seconds)",
            4,
            y,
            unit="s",
            thresholds=_th([(None, "green"), (60, "orange"), (120, "red")]),
            decimals=0,
        ),
        stat(
            "Finality lag",
            "max(bittensor_chain_finality_lag_blocks)",
            8,
            y,
            unit="none",
            thresholds=_th([(None, "green"), (10, "orange"), (20, "red")]),
        ),
        stat(
            "RPC latency",
            "max(bittensor_chain_rpc_latency_seconds)",
            12,
            y,
            unit="s",
            thresholds=_th([(None, "green"), (1, "orange"), (2, "red")]),
        ),
        stat(
            "Exporter",
            "min(bittensor_exporter_up)",
            16,
            y,
            mappings=[
                {
                    "type": "value",
                    "options": {"0": {"text": "DOWN", "color": "red"}, "1": {"text": "UP", "color": "green"}},
                }
            ],
            thresholds=_th([(None, "red"), (1, "green")]),
            color_mode="background",
        ),
        stat("Subnets on network", "max(bittensor_network_subnets)", 20, y, thresholds=_th([(None, "text")])),
    ]
    y += 4
    panels += [
        timeseries(
            "Block production (blocks/min)",
            [
                target("rate(bittensor_chain_head_block[5m]) * 60", "head"),
                target("rate(bittensor_chain_finalized_block[5m]) * 60", "finalized", "B"),
            ],
            0,
            y,
            w=8,
            desc="Expected: 5 blocks per minute.",
        ),
        timeseries(
            "RPC latency and poll time",
            [
                target("bittensor_chain_rpc_latency_seconds", "rpc round trip"),
                target("bittensor_exporter_poll_duration_seconds", "full poll", "B"),
            ],
            8,
            y,
            w=8,
            unit="s",
        ),
        timeseries(
            "Poll errors",
            [target("sum by (stage) (increase(bittensor_exporter_poll_errors_total[15m])) or vector(0)", "{{stage}}")],
            16,
            y,
            w=8,
            desc="Failed reads by stage over 15 minutes.",
        ),
    ]
    return {
        "uid": "bittensor-subnet-health",
        "title": "Bittensor subnet health",
        "description": "Validator and miner health from bittensor-exporter",
        "tags": ["bittensor", "subnet", "validator", "miner"],
        "timezone": "browser",
        "editable": True,
        "graphTooltip": 1,
        "refresh": "30s",
        "schemaVersion": 39,
        "version": 1,
        "time": {"from": "now-3h", "to": "now"},
        "links": [
            {
                "title": "bittensor-exporter",
                "type": "link",
                "url": "https://github.com/kartikey54/bittensor-exporter",
                "targetBlank": True,
                "icon": "doc",
            }
        ],
        "templating": {
            "list": [
                {
                    "name": "datasource",
                    "label": "Data source",
                    "type": "datasource",
                    "query": "prometheus",
                    "current": {},
                    "hide": 0,
                },
                {
                    "name": "netuid",
                    "label": "Subnet",
                    "type": "query",
                    "datasource": DS,
                    "query": {"query": "label_values(bittensor_subnet_info, netuid)", "refId": "netuid"},
                    "definition": "label_values(bittensor_subnet_info, netuid)",
                    "refresh": 2,
                    "multi": True,
                    "includeAll": True,
                    "current": {"text": "All", "value": "$__all"},
                    "sort": 3,
                },
                {
                    "name": "alias",
                    "label": "Watched",
                    "type": "query",
                    "datasource": DS,
                    "query": {
                        "query": f"label_values(bittensor_watched_hotkey_registered{{{SN}}}, alias)",
                        "refId": "alias",
                    },
                    "definition": f"label_values(bittensor_watched_hotkey_registered{{{SN}}}, alias)",
                    "refresh": 2,
                    "multi": True,
                    "includeAll": True,
                    "allValue": ".+",
                    "current": {"text": "All", "value": "$__all"},
                },
            ]
        },
        "annotations": {
            "list": [
                {
                    "name": "Alerts",
                    "datasource": DS,
                    "enable": False,
                    "iconColor": "red",
                    "expr": 'ALERTS{alertstate="firing", alertname=~"Bittensor.*"}',
                    "titleFormat": "{{alertname}}",
                    "textFormat": "{{alias}} SN{{netuid}}",
                    "step": "60s",
                },
            ]
        },
        "panels": panels,
    }


def render() -> str:
    global _id
    _id = 0
    return json.dumps(build(), indent=2, ensure_ascii=False) + "\n"


if __name__ == "__main__":
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(render())
    print(f"wrote {OUT}")
