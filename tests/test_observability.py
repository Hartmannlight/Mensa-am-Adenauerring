from __future__ import annotations

import json
import logging
import sys
from urllib.error import HTTPError
from urllib.request import urlopen

import pytest

from mensa_bot.observability import (
    HealthState,
    JsonFormatter,
    Metrics,
    ObservabilityServer,
    log_context,
)


def test_json_logging_contains_context_and_exception() -> None:
    formatter = JsonFormatter()
    try:
        raise ValueError("kaputt")
    except ValueError:
        record = logging.getLogger("test").makeRecord(
            "test",
            logging.ERROR,
            __file__,
            20,
            "Operation failed",
            (),
            exc_info=sys.exc_info(),
            extra={"event": "test.failed"},
        )
    with log_context("request-42", user_id=123):
        payload = json.loads(formatter.format(record))
    assert payload["correlation_id"] == "request-42"
    assert payload["user_id"] == 123
    assert payload["event"] == "test.failed"
    assert "ValueError: kaputt" in payload["exception"]


def test_health_and_metrics_http_endpoints() -> None:
    metrics = Metrics()
    health = HealthState()
    server = ObservabilityServer("127.0.0.1", 0, metrics, health)
    server.start()
    try:
        with pytest.raises(HTTPError) as raised:
            urlopen(f"http://127.0.0.1:{server.bound_port}/health/ready", timeout=2)
        assert raised.value.code == 503

        health.update(
            discord_connected=True,
            database_ready=True,
            permissions_valid=True,
            scheduler_started=True,
        )
        metrics.mark_health(health)
        with urlopen(f"http://127.0.0.1:{server.bound_port}/health/ready", timeout=2) as response:
            assert response.status == 200
            assert json.load(response)["ready"] is True
        with urlopen(f"http://127.0.0.1:{server.bound_port}/metrics", timeout=2) as response:
            body = response.read().decode()
        assert "mensa_bot_ready 1.0" in body
    finally:
        server.close()


def test_export_excludes_private_context_and_unstructured_lines():
    from mensa_bot.export_logs import export

    assert export("Traceback with private data") is None
    assert export('{"level":"INFO","event":"scheduler.completed"}') is None
    record = {
        "level": "ERROR",
        "event": "interaction.failed",
        "message": "private text",
        "exception": "sensitive traceback",
        "user_id": 42,
        "message_id": 43,
        "channel_id": 44,
        "discord_code": 50013,
    }
    assert export(json.dumps(record)) == {
        "level": "ERROR",
        "event": "interaction.failed",
        "discord_code": 50013,
    }
