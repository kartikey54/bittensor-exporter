"""Configuration from flags and environment variables (flags win)."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field

from .health import Thresholds

NEURON_MODES = ("all", "validators", "watched", "none")
_SS58 = re.compile(r"^[1-9A-HJ-NP-Za-km-z]{46,48}$")


class ConfigError(ValueError):
    pass


@dataclass(frozen=True)
class Watch:
    """A hotkey you operate. ``netuid`` None means every monitored subnet."""

    hotkey: str
    netuid: int | None = None
    alias: str = ""

    @property
    def label(self) -> str:
        return self.alias or self.hotkey[:8]


def parse_watch(spec: str) -> Watch:
    """Parse ``[alias=]hotkey[@netuid]``, e.g. ``my-vali=5F3s...@1``."""
    spec = spec.strip()
    alias = ""
    if "=" in spec:
        alias, spec = spec.split("=", 1)
        alias = alias.strip()
    netuid = None
    if "@" in spec:
        spec, raw_netuid = spec.rsplit("@", 1)
        try:
            netuid = int(raw_netuid)
        except ValueError as exc:
            raise ConfigError(f"bad netuid in watch entry: {raw_netuid!r}") from exc
    hotkey = spec.strip()
    if not _SS58.match(hotkey):
        raise ConfigError(f"not an SS58 hotkey address: {hotkey!r}")
    if alias and not re.match(r"^[A-Za-z0-9_.:-]{1,40}$", alias):
        raise ConfigError(f"alias must be 1-40 chars of letters, digits, _ . : -: {alias!r}")
    return Watch(hotkey=hotkey, netuid=netuid, alias=alias)


def parse_netuids(value: str) -> list[int]:
    try:
        netuids = sorted({int(x) for x in re.split(r"[,\s]+", value.strip()) if x})
    except ValueError as exc:
        raise ConfigError(f"netuids must be integers: {value!r}") from exc
    if not netuids:
        raise ConfigError("at least one netuid is required")
    return netuids


def split_list(value: str | None) -> list[str]:
    if not value:
        return []
    return [x for x in re.split(r"[,\s]+", value.strip()) if x]


@dataclass
class Settings:
    network: str = "finney"
    netuids: list[int] = field(default_factory=lambda: [1])
    watches: list[Watch] = field(default_factory=list)
    interval: float = 60.0
    neuron_metrics: str = "all"
    overview: bool = True
    listen: str = "0.0.0.0"
    port: int = 9946
    replay: str | None = None
    otlp: bool = False
    thresholds: Thresholds = field(default_factory=Thresholds)

    def validate(self) -> Settings:
        if self.neuron_metrics not in NEURON_MODES:
            raise ConfigError(f"neuron metrics mode must be one of {NEURON_MODES}")
        if self.interval < 5:
            raise ConfigError("interval must be at least 5 seconds (blocks are 12 s)")
        resolved = []
        for w in self.watches:
            if w.netuid is None:
                if len(self.netuids) != 1:
                    raise ConfigError(f"watched hotkey {w.label}: add @NETUID, it is ambiguous with several --netuids")
                w = Watch(hotkey=w.hotkey, netuid=self.netuids[0], alias=w.alias)
            resolved.append(w)
        self.watches = resolved
        for w in self.watches:
            if w.netuid not in self.netuids:
                raise ConfigError(f"watched hotkey {w.label} is on subnet {w.netuid}, which is not in --netuids")
        return self

    def watches_for(self, netuid: int) -> list[Watch]:
        return [w for w in self.watches if w.netuid is None or w.netuid == netuid]


def env_defaults(env: dict | None = None) -> dict:
    """Defaults for argparse taken from BT_EXPORTER_* variables."""
    env = os.environ if env is None else env
    try:
        return _env_defaults(env)
    except ValueError as exc:
        raise ConfigError(f"bad BT_EXPORTER_* environment value: {exc}") from exc


def _env_defaults(env) -> dict:
    return {
        "network": env.get("BT_EXPORTER_NETWORK", "finney"),
        "netuids": env.get("BT_EXPORTER_NETUIDS", "1"),
        "watch": split_list(env.get("BT_EXPORTER_WATCH")),
        "interval": float(env.get("BT_EXPORTER_INTERVAL", "60")),
        "neuron_metrics": env.get("BT_EXPORTER_NEURON_METRICS", "all"),
        "overview": env.get("BT_EXPORTER_OVERVIEW", "true").lower() not in ("0", "false", "no"),
        "listen": env.get("BT_EXPORTER_LISTEN", "0.0.0.0"),
        "port": int(env.get("BT_EXPORTER_PORT", "9946")),
        "replay": env.get("BT_EXPORTER_REPLAY") or None,
        "otlp": bool(env.get("OTEL_EXPORTER_OTLP_ENDPOINT") or env.get("OTEL_EXPORTER_OTLP_METRICS_ENDPOINT")),
    }
