import pytest

from bittensor_exporter.config import ConfigError, Settings, env_defaults, parse_netuids, parse_watch

HK = "5Ev5mQXPh6Ch22MmTQMTrZjj7a1atSSE5i8z8USZAW8Pnh9s"


def test_parse_watch_full():
    w = parse_watch(f"my-vali={HK}@1")
    assert (w.alias, w.hotkey, w.netuid, w.label) == ("my-vali", HK, 1, "my-vali")


def test_parse_watch_bare_hotkey_gets_short_label():
    w = parse_watch(HK)
    assert w.netuid is None and w.alias == "" and w.label == HK[:8]


@pytest.mark.parametrize("bad", ["not-a-key", f"{HK}@x", f"bad alias!={HK}", "5abc"])
def test_parse_watch_rejects_garbage(bad):
    with pytest.raises(ConfigError):
        parse_watch(bad)


def test_parse_netuids():
    assert parse_netuids("64, 1,1") == [1, 64]
    with pytest.raises(ConfigError):
        parse_netuids("one")
    with pytest.raises(ConfigError):
        parse_netuids("")


def test_watch_on_unmonitored_subnet_is_an_error():
    with pytest.raises(ConfigError, match="not in --netuids"):
        Settings(netuids=[1], watches=[parse_watch(f"{HK}@64")]).validate()


def test_interval_floor_and_mode():
    with pytest.raises(ConfigError):
        Settings(interval=1).validate()
    with pytest.raises(ConfigError):
        Settings(neuron_metrics="some").validate()


def test_watches_for_filters_by_subnet():
    s = Settings(netuids=[1, 64], watches=[parse_watch(f"a={HK}@1"), parse_watch(f"b={HK}")])
    assert [w.alias for w in s.watches_for(1)] == ["a", "b"]
    assert [w.alias for w in s.watches_for(64)] == ["b"]


def test_env_defaults():
    d = env_defaults(
        {
            "BT_EXPORTER_NETUIDS": "1,2",
            "BT_EXPORTER_WATCH": f"a={HK}@1, b={HK}@2",
            "BT_EXPORTER_OVERVIEW": "false",
            "OTEL_EXPORTER_OTLP_ENDPOINT": "http://x",
        }
    )
    assert d["netuids"] == "1,2" and len(d["watch"]) == 2 and d["overview"] is False and d["otlp"] is True


def test_bare_watch_binds_to_the_only_subnet():
    s = Settings(netuids=[64], watches=[parse_watch(f"v={HK}")]).validate()
    assert s.watches[0].netuid == 64


def test_bare_watch_is_ambiguous_with_several_subnets():
    # otherwise the hotkey would be reported "deregistered" on every other subnet
    with pytest.raises(ConfigError, match="@NETUID"):
        Settings(netuids=[1, 64], watches=[parse_watch(f"v={HK}")]).validate()


def test_bad_env_value_is_a_config_error():
    with pytest.raises(ConfigError):
        env_defaults({"BT_EXPORTER_INTERVAL": "abc"})
