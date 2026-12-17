"""Background poller that keeps the latest snapshot for the HTTP and OTLP sides.

Scrapes never touch the chain. A single thread polls every ``interval`` seconds
and the metrics endpoints read the cached result, so a burst of Prometheus
scrapes (or several Prometheus servers) cannot multiply RPC load.
"""

from __future__ import annotations

import logging
import threading
import time

from .config import Settings
from .snapshot import ChainSnapshot
from .source import Source

log = logging.getLogger(__name__)


class ExporterState:
    def __init__(self, settings: Settings, source: Source, clock=time.time):
        self.settings = settings
        self.source = source
        self.network = getattr(source, "network", settings.network)
        self._clock = clock
        self._lock = threading.Lock()
        self._snapshot: ChainSnapshot | None = None
        self.polls_total = 0
        self.errors_total: dict[str, int] = {}
        self.last_errors: dict[str, str] = {}
        self.last_ok = False
        self.last_success = 0.0
        self.last_duration = 0.0
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    # -- polling -----------------------------------------------------------
    def poll_once(self) -> bool:
        started = self._clock()
        result = self.source.poll(self.settings.netuids, self.settings.overview)
        duration = self._clock() - started
        with self._lock:
            self.polls_total += 1
            self.last_duration = duration
            self.last_errors = dict(result.errors)
            for stage in result.errors:
                self.errors_total[stage] = self.errors_total.get(stage, 0) + 1
            if result.snapshot is not None:
                now = self._clock()
                for sub in result.snapshot.subnets:
                    sub.fetched_at = now
                if self._snapshot is not None:
                    # keep the last good copy of a subnet whose read failed this round, until it is too old;
                    # it keeps its own fetched_at, so bittensor_subnet_snapshot_age_seconds shows the gap
                    fresh = {s.netuid for s in result.snapshot.subnets}
                    for old in self._snapshot.subnets:
                        if (
                            old.netuid not in fresh
                            and old.netuid in self.settings.netuids
                            and now - old.fetched_at <= self.max_staleness()
                        ):
                            result.snapshot.subnets.append(old)
                    result.snapshot.subnets.sort(key=lambda s: s.netuid)
                    if not result.snapshot.overview:
                        result.snapshot.overview = self._snapshot.overview
                self._snapshot = result.snapshot
                if not result.snapshot.fetched_at:
                    result.snapshot.fetched_at = self._clock()
            self.last_ok = result.snapshot is not None and "chain" not in result.errors
            if self.last_ok:
                self.last_success = self._clock()
        if result.errors:
            log.warning("poll finished with errors: %s", result.errors)
        else:
            log.info("poll ok in %.2fs", duration)
        return self.last_ok

    def now(self) -> float:
        return self._clock()

    def max_staleness(self) -> float:
        """Stop serving chain data this old: better no series than a frozen lie."""
        return max(600.0, self.settings.interval * 10)

    def current_snapshot(self) -> ChainSnapshot | None:
        with self._lock:
            snap = self._snapshot
        if snap is None or self._clock() - snap.fetched_at > self.max_staleness():
            return None
        return snap

    def snapshot_age(self) -> float:
        with self._lock:
            snap = self._snapshot
        return self._clock() - snap.fetched_at if snap else float("nan")

    def healthy(self) -> bool:
        """Chain read recently and every monitored subnet has data that is not stale."""
        if not (self.last_success > 0 and self._clock() - self.last_success < self.settings.interval * 3 + 30):
            return False
        snap = self.current_snapshot()
        have = {s.netuid for s in snap.subnets} if snap else set()
        return set(self.settings.netuids) <= have

    # -- thread ------------------------------------------------------------
    def start(self) -> None:
        self._thread = threading.Thread(target=self._run, name="bt-poller", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def _run(self) -> None:
        backoff = 5.0
        while not self._stop.is_set():
            try:
                ok = self.poll_once()
            except Exception:  # noqa: BLE001 - never let the poller die
                log.exception("poll crashed")
                ok = False
            if ok:
                backoff = 5.0
                wait = self.settings.interval
            else:
                wait = min(backoff, self.settings.interval)
                backoff = min(backoff * 2, 300.0)
            self._stop.wait(wait)
