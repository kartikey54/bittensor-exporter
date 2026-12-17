"""Command line: ``serve`` (default), ``check`` and ``snapshot``."""

from __future__ import annotations

import argparse
import json
import logging
import signal
import sys
import threading

from . import __version__
from .config import NEURON_MODES, ConfigError, Settings, env_defaults, parse_netuids, parse_watch
from .health import CRIT, SEVERITY_NAMES, WARN, evaluate_subnet
from .metrics import watched_health
from .source import BittensorSource, ReplaySource
from .state import ExporterState

EXIT_UNKNOWN = 3


def _common(p: argparse.ArgumentParser, d: dict) -> None:
    p.add_argument("-v", "--verbose", action="store_true", help="debug logging")
    p.add_argument(
        "--network", default=d["network"], help="finney, test, local or a ws(s):// endpoint (env BT_EXPORTER_NETWORK)"
    )
    p.add_argument(
        "--netuids",
        default=d["netuids"],
        help="comma-separated subnets to monitor, e.g. 1,64 (env BT_EXPORTER_NETUIDS)",
    )
    p.add_argument(
        "--watch",
        action="append",
        default=list(d["watch"]),
        metavar="[ALIAS=]HOTKEY[@NETUID]",
        help="hotkey you operate; repeatable; @NETUID is required with several --netuids (env BT_EXPORTER_WATCH)",
    )
    p.add_argument(
        "--replay",
        default=d["replay"],
        metavar="FILE",
        help="serve a recorded snapshot instead of the live chain (offline demo)",
    )


def build_parser() -> argparse.ArgumentParser:
    d = env_defaults()
    parser = argparse.ArgumentParser(
        prog="bittensor-exporter",
        description="Prometheus and OpenTelemetry exporter for Bittensor subnet, validator and miner health.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command")

    serve = sub.add_parser("serve", help="run the exporter (default)")
    _common(serve, d)
    serve.add_argument("--interval", type=float, default=d["interval"], help="seconds between chain polls")
    serve.add_argument(
        "--neuron-metrics",
        choices=NEURON_MODES,
        default=d["neuron_metrics"],
        help="which UIDs get per-neuron series (cardinality control)",
    )
    serve.add_argument(
        "--no-overview",
        dest="overview",
        action="store_false",
        default=d["overview"],
        help="skip the cheap all-subnets overview read",
    )
    serve.add_argument("--listen", default=d["listen"])
    serve.add_argument("--port", type=int, default=d["port"])
    serve.add_argument(
        "--otlp",
        action="store_true",
        default=d["otlp"],
        help="also push metrics over OTLP (uses OTEL_EXPORTER_OTLP_* variables)",
    )

    check = sub.add_parser("check", help="one-shot health check; exit 0 ok, 1 warning, 2 critical, 3 unknown")
    _common(check, d)
    check.add_argument("--json", action="store_true", help="print JSON instead of a table")
    check.add_argument("--limit", type=int, default=15, help="rows to print in subnet-wide mode")

    snap = sub.add_parser("snapshot", help="record the current chain state to a JSON file")
    _common(snap, d)
    snap.add_argument("-o", "--output", default="-", help="file to write, - for stdout")
    return parser


def _settings(args, **extra) -> Settings:
    settings = Settings(
        network=args.network,
        netuids=parse_netuids(str(args.netuids)),
        watches=[parse_watch(w) for w in args.watch],
        replay=args.replay,
        **extra,
    )
    return settings.validate()


def _source(settings: Settings):
    return ReplaySource(settings.replay) if settings.replay else BittensorSource(settings.network)


def cmd_serve(args) -> int:
    from .server import serve

    settings = _settings(
        args,
        interval=args.interval,
        neuron_metrics=args.neuron_metrics,
        overview=args.overview,
        listen=args.listen,
        port=args.port,
        otlp=args.otlp,
    )
    state = ExporterState(settings, _source(settings))
    log = logging.getLogger("bittensor_exporter")
    log.info(
        "bittensor-exporter %s network=%s netuids=%s watched=%d listen=%s:%d",
        __version__,
        state.network,
        settings.netuids,
        len(settings.watches),
        settings.listen,
        settings.port,
    )
    httpd = serve(state, settings.listen, settings.port)
    state.start()
    provider = None
    if settings.otlp:
        from .otel import start_otlp

        provider = start_otlp(state)

    def shutdown(*_):
        state.stop()
        threading.Thread(target=httpd.shutdown, daemon=True).start()

    signal.signal(signal.SIGTERM, shutdown)
    signal.signal(signal.SIGINT, shutdown)
    httpd.serve_forever()
    if provider is not None:
        provider.shutdown()
    return 0


def cmd_check(args) -> int:
    settings = _settings(args, overview=False)
    state = ExporterState(settings, _source(settings))
    state.poll_once()
    snap = state.current_snapshot()
    if snap is None or not snap.subnets:
        msg = "; ".join(f"{k}: {v}" for k, v in state.last_errors.items()) or "no data"
        print(f"UNKNOWN: could not read the chain ({msg})")
        return EXIT_UNKNOWN

    watched_netuids = {w.netuid for w in settings.watches}
    unread = sorted(n for n in (watched_netuids or set(settings.netuids)) if snap.subnet(n) is None)
    if unread:
        msg = "; ".join(f"{k}: {v}" for k, v in state.last_errors.items()) or "no data"
        print(f"UNKNOWN: could not read subnet(s) {unread} ({msg})")
        return EXIT_UNKNOWN

    if settings.watches:
        rows = watched_health(state)
    else:
        # no hotkey given: report every UID with an issue on the monitored subnets
        rows = [h for sub in snap.subnets for h in evaluate_subnet(sub, settings.thresholds) if h.issues]
    worst = max((h.status for h in rows), default=0)

    if args.json:
        print(
            json.dumps(
                {
                    "status": SEVERITY_NAMES[worst],
                    "head_block": snap.head_block,
                    "neurons": [h.as_dict() for h in rows],
                },
                indent=1,
            )
        )
        return worst

    print(
        f"{state.network} head #{snap.head_block} (finalized #{snap.finalized_block}), "
        f"rpc {snap.rpc_latency_seconds * 1000:.0f} ms"
    )
    for sub in snap.subnets:
        print(
            f"  subnet {sub.netuid} {sub.name}: {sub.num_uids}/{sub.max_uids} UIDs, "
            f"epoch in {max(0, sub.tempo - sub.blocks_since_last_step)} blocks, "
            f"activity cutoff {sub.activity_cutoff}"
        )
    if not rows:
        print("OK: no issues" if not settings.watches else "OK")
        return 0
    if not settings.watches:
        counts: dict[tuple[str, str], int] = {}
        for h in rows:
            for i in h.issues:
                counts[(h.role, i.code)] = counts.get((h.role, i.code), 0) + 1
        print("issues: " + ", ".join(f"{role} {code} x{n}" for (role, code), n in sorted(counts.items())))
        shown = sorted(rows, key=lambda h: (-h.status, h.role != "validator", h.netuid, h.uid))[: args.limit]
    else:
        shown = sorted(rows, key=lambda h: (-h.status, h.netuid, h.uid))
    print(f"{'STATUS':9} {'SN':>3} {'UID':>4} {'ROLE':12} {'HOTKEY':12} DETAIL")
    for h in shown:
        detail = "; ".join(i.message for i in h.issues) or (
            f"updated {h.blocks_since_update} blocks ago"
            + (f", immune {h.immunity_remaining_blocks} more blocks" if h.immune else "")
        )
        uid = "-" if h.uid < 0 else str(h.uid)
        print(f"{h.status_name.upper():9} {h.netuid:>3} {uid:>4} {h.role:12} {h.hotkey[:10] + '..':12} {detail}")
    if len(shown) < len(rows):
        print(f"... {len(rows) - len(shown)} more (use --limit or --json)")
    summary = {CRIT: "CRITICAL", WARN: "WARNING"}.get(worst, "OK")
    print(f"{summary}: {sum(1 for h in rows if h.status)} of {len(rows)} with issues")
    return worst


def cmd_snapshot(args) -> int:
    settings = _settings(args)
    result = _source(settings).poll(settings.netuids, overview=True)
    if result.snapshot is None:
        print(f"could not read the chain: {result.errors}", file=sys.stderr)
        return EXIT_UNKNOWN
    text = result.snapshot.to_json()
    if args.output == "-":
        print(text)
    else:
        with open(args.output, "w") as fh:
            fh.write(text)
    if result.errors:
        print(f"partial snapshot, errors: {result.errors}", file=sys.stderr)
    return 0


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0].startswith("-") and argv[0] not in ("-h", "--help", "--version"):
        argv = ["serve", *argv]
    try:
        parser = build_parser()
    except ConfigError as exc:
        print(f"bittensor-exporter: {exc}", file=sys.stderr)
        return 2
    args = parser.parse_args(argv)
    if args.command is None:
        args = parser.parse_args(["serve", *argv])
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    if not args.verbose:
        logging.getLogger("bittensor").setLevel(logging.WARNING)
    try:
        return {"serve": cmd_serve, "check": cmd_check, "snapshot": cmd_snapshot}[args.command](args)
    except ConfigError as exc:
        parser.error(str(exc))
        return 2


if __name__ == "__main__":
    sys.exit(main())
