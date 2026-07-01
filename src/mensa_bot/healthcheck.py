"""Container readiness check via the in-process observability server."""

from __future__ import annotations

import os
import urllib.request


def check() -> None:
    if os.getenv("METRICS_ENABLED", "true").lower() in {"0", "false", "no"}:
        return
    port = int(os.getenv("METRICS_PORT", "9091"))
    with urllib.request.urlopen(f"http://127.0.0.1:{port}/health/ready", timeout=5) as response:
        if response.status != 200:
            raise SystemExit(1)


if __name__ == "__main__":
    check()
