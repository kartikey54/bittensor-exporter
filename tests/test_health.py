from conftest import neuron, subnet

from bittensor_exporter.health import (
    CRIT,
    OK,
    WARN,
    Thresholds,
    deregistration_ranks,
    evaluate_neuron,
    not_registered,
)


def codes(h):
    return {i.code: i.severity for i in h.issues}


def test_healthy_validator():
    v = neuron(1, validator_permit=True, last_update=9_900, dividends=0.2, incentive=0)
    h = evaluate_neuron(subnet([v]), v)
    assert h.role == "validator" and h.status == OK and h.blocks_since_update == 100
    assert abs(h.update_cutoff_ratio - 0.02) < 1e-9


def test_weights_stale_warning_then_critical():
    warn = neuron(1, validator_permit=True, last_update=10_000 - 3_000, dividends=0.1)
    crit = neuron(2, validator_permit=True, last_update=10_000 - 4_500, dividends=0.1)
    sn = subnet([warn, crit])
    assert codes(evaluate_neuron(sn, warn)) == {"WEIGHTS_STALE": WARN}
    assert codes(evaluate_neuron(sn, crit)) == {"WEIGHTS_STALE": CRIT}


def test_custom_thresholds():
    v = neuron(1, validator_permit=True, last_update=10_000 - 3_000, dividends=0.1)
    h = evaluate_neuron(subnet([v]), v, thresholds=Thresholds(stale_weights_warn=0.7, stale_weights_crit=0.9))
    assert h.status == OK


def test_inactive_validator_is_critical_and_not_double_reported():
    v = neuron(1, validator_permit=True, active=False, last_update=1_000, dividends=0)
    h = evaluate_neuron(subnet([v]), v)
    assert codes(h) == {"INACTIVE": CRIT}


def test_inactive_miner_is_not_an_issue():
    # miners do not call the chain after registering; "inactive" is normal for them
    m = neuron(1, active=False, last_update=1_000, incentive=0.3, emission=5)
    others = [neuron(i, emission=0.1 * i) for i in range(2, 8)]
    h = evaluate_neuron(subnet([m, *others]), m)
    assert h.status == OK


def test_zero_incentive_miner_out_of_immunity():
    m = neuron(1, incentive=0, emission=0)
    sn = subnet([m] + [neuron(i, emission=1) for i in range(2, 10)])
    h = evaluate_neuron(sn, m)
    assert "ZERO_INCENTIVE" in codes(h) and codes(h)["DEREGISTRATION_RISK"] == WARN
    assert h.deregistration_rank == 1


def test_immune_miner_is_never_at_risk():
    m = neuron(1, incentive=0, emission=0, block_at_registration=9_000)
    sn = subnet([m, neuron(2, emission=1)])
    h = evaluate_neuron(sn, m)
    assert h.immune and h.immunity_remaining_blocks == 4_000 and h.deregistration_rank is None
    assert h.status == OK


def test_deregistration_order_emission_then_age():
    a = neuron(1, emission=0.0, block_at_registration=2_000)
    b = neuron(2, emission=0.0, block_at_registration=1_000)  # older -> pruned first on tie
    c = neuron(3, emission=5.0)
    d = neuron(4, emission=0.0, block_at_registration=9_500)  # immune: excluded
    assert deregistration_ranks(subnet([a, b, c, d])) == {2: 1, 1: 2, 3: 3}


def test_validator_without_dividends_warns():
    v = neuron(1, validator_permit=True, dividends=0)
    assert codes(evaluate_neuron(subnet([v]), v)) == {"NO_DIVIDENDS": WARN}


def test_zero_activity_cutoff_does_not_divide_by_zero():
    v = neuron(1, validator_permit=True, dividends=0.1)
    h = evaluate_neuron(subnet([v], activity_cutoff=0), v)
    assert h.update_cutoff_ratio == 0.0


def test_not_registered_record():
    h = not_registered(1, "5Hot")
    assert h.status == CRIT and h.as_dict()["issues"][0]["code"] == "NOT_REGISTERED"


def test_real_snapshot_finds_inactive_permit_holders(snapshot):
    from bittensor_exporter.health import evaluate_subnet

    sn1 = snapshot.subnet(1)
    inactive = [h for h in evaluate_subnet(sn1) if "INACTIVE" in codes(h)]
    assert inactive and all(h.role == "validator" for h in inactive)
