"""Bounded container smoke target for the production health server."""

from __future__ import annotations

import signal
import threading

from .observability import HealthState, Metrics, ObservabilityServer


def main() -> None:
    health = HealthState()
    health.update(
        discord_connected=True,
        database_ready=True,
        permissions_valid=True,
        scheduler_started=True,
    )
    metrics = Metrics()
    metrics.mark_health(health)
    server = ObservabilityServer("0.0.0.0", 9091, metrics, health)
    stopped = threading.Event()

    def stop(_signum: int, _frame: object) -> None:
        stopped.set()

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    server.start()
    try:
        stopped.wait()
    finally:
        server.close()


if __name__ == "__main__":
    main()
