import json
import re

import yaml
from conftest import ROOT, SN1_VALIDATOR, UNKNOWN_HOTKEY
from prometheus_client import generate_latest
from prometheus_client.parser import text_string_to_metric_families

from bittensor_exporter.metrics import METRICS, build_families
from bittensor_exporter.server import make_registry


def scrape(state) -> dict:
    text = generate_latest(make_registry(state)).decode()
    out = {}
    for fam in text_string_to_metric_families(text):
        for s in fam.samples:
            out.setdefault(s.name, []).append((s.labels, s.value))
    return out


def one(samples, metric, **labels):
    hits = [v for lab, v in samples[metric] if all(lab.get(k) == str(v2) for k, v2 in labels.items())]
    assert len(hits) == 1, (metric, labels, hits)
    return hits[0]


def test_exposition_parses_and_has_core_series(replay_state):
    m = scrape(replay_state(watch=[f"kraken={SN1_VALIDATOR}@1"]))
    assert one(m, "bittensor_exporter_up") == 1
    assert one(m, "bittensor_chain_head_block") > 9_000_000
    assert one(m, "bittensor_subnet_neurons", netuid=1) == 256
    assert one(m, "bittensor_subnet_info", netuid=64, name="Chutes") == 1
    assert one(m, "bittensor_network_subnets") > 100
    assert len(m["bittensor_neuron_incentive"]) == 512  # two full subnets
    assert one(m, "bittensor_watched_hotkey_registered", alias="kraken") == 1
    assert one(m, "bittensor_neuron_validator_permit", hotkey=SN1_VALIDATOR, alias="kraken", role="validator") == 1


def test_deregistered_watch_reports_zero(replay_state):
    m = scrape(replay_state(watch=[f"gone={UNKNOWN_HOTKEY}@1"]))
    assert one(m, "bittensor_watched_hotkey_registered", alias="gone", netuid=1) == 0
    assert "bittensor_watched_hotkey_uid" not in m


def test_cardinality_modes(replay_state):
    watched = [f"kraken={SN1_VALIDATOR}@1"]
    validators = scrape(replay_state(watch=watched, mode="validators"))
    only = scrape(replay_state(watch=watched, mode="watched"))
    none = scrape(replay_state(watch=watched, mode="none"))
    assert 0 < len(validators["bittensor_neuron_incentive"]) < 100
    assert len(only["bittensor_neuron_incentive"]) == 1
    assert "bittensor_neuron_incentive" not in none
    # subnet-level aggregates are still there with neuron series off
    assert one(none, "bittensor_subnet_validators", netuid=1) >= 1


def test_issue_and_unhealthy_counts_agree(replay_state):
    m = scrape(replay_state())
    issue_uids = {(lab["netuid"], lab["uid"]) for lab, _ in m["bittensor_neuron_issue"]}
    unhealthy = sum(v for _, v in m["bittensor_subnet_unhealthy_neurons"])
    assert len(issue_uids) == unhealthy > 0


def test_stale_snapshot_is_withheld(replay_state):
    import time

    clock = {"now": time.time() + 30}
    state = replay_state(clock=lambda: clock["now"])
    assert "bittensor_chain_head_block" in scrape(state)
    clock["now"] += 3600  # an hour with no successful poll
    m = scrape(state)
    assert "bittensor_chain_head_block" not in m and "bittensor_neuron_incentive" not in m
    assert one(m, "bittensor_exporter_polls_total") == 1


def test_every_family_is_declared(replay_state):
    fams = build_families(replay_state())
    assert set(fams) == set(METRICS)
    for fam in fams.values():
        for labels, _ in fam.samples:
            assert len(labels) == len(fam.definition.labels), fam.definition.name


# ---------------------------------------------------------------------------
# The dashboard, alert rules and docs must only use metrics the exporter emits.
_NAME = re.compile(r"\b(bittensor_[a-z_]+)\b")


def _known(name: str) -> bool:
    return name in METRICS or name.removesuffix("_total") + "_total" in METRICS


def test_dashboard_queries_reference_real_metrics():
    dash = json.loads((ROOT / "deploy/grafana/dashboards/bittensor-subnet-health.json").read_text())
    exprs = []

    def walk(node):
        if isinstance(node, dict):
            for k, v in node.items():
                if k in ("expr", "definition") and isinstance(v, str):
                    exprs.append(v)
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)

    walk(dash)
    used = {n for e in exprs for n in _NAME.findall(e)}
    assert used and not {n for n in used if not _known(n)}


def test_dashboard_is_generated_from_script():
    import importlib.util

    spec = importlib.util.spec_from_file_location("gen", ROOT / "scripts/gen_dashboard.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    committed = (ROOT / "deploy/grafana/dashboards/bittensor-subnet-health.json").read_text()
    assert committed == mod.render(), "run: python scripts/gen_dashboard.py"
    ids = [p["id"] for p in json.loads(committed)["panels"]]
    assert len(ids) == len(set(ids))


def test_alert_rules_reference_real_metrics():
    rules = yaml.safe_load((ROOT / "deploy/prometheus/alerts.yml").read_text())
    exprs = [r["expr"] for g in rules["groups"] for r in g["rules"]]
    used = {n for e in exprs for n in _NAME.findall(e)}
    assert used and not {n for n in used if not _known(n)}
    runbook = (ROOT / "docs/alerts.md").read_text().lower()
    for g in rules["groups"]:
        for r in g["rules"]:
            assert f"## {r['alert'].lower()}" in runbook, f"missing runbook entry for {r['alert']}"


def test_k8s_rules_in_sync():
    import importlib.util

    spec = importlib.util.spec_from_file_location("genk", ROOT / "scripts/gen_k8s_rules.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert (ROOT / "deploy/kubernetes/prometheusrule.yaml").read_text() == mod.render()
    yaml.safe_load(mod.render())


def test_metrics_reference_documents_every_metric():
    doc = (ROOT / "docs/metrics.md").read_text()
    missing = [n for n in METRICS if f"`{n}`" not in doc]
    assert not missing, f"document these in docs/metrics.md: {missing}"
