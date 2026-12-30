"""Structured logging, Prometheus metrics, and operational health endpoints."""

from __future__ import annotations

import contextlib
import contextvars
import json
import logging
import re
import sys
import threading
import time
from collections.abc import Iterator
from datetime import UTC, datetime
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

from prometheus_client import (
    CONTENT_TYPE_LATEST,
    CollectorRegistry,
    Counter,
    Gauge,
    GCCollector,
    Histogram,
    Info,
    PlatformCollector,
    ProcessCollector,
    generate_latest,
)

from .config import Settings

correlation_id_var: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "correlation_id", default=None
)
log_fields_var: contextvars.ContextVar[dict[str, Any] | None] = contextvars.ContextVar(
    "log_fields", default=None
)

_RESERVED_LOG_FIELDS = frozenset(logging.makeLogRecord({}).__dict__) | {
    "message",
    "asctime",
    "correlation_id",
}


class JsonFormatter(logging.Formatter):
    def __init__(self, *, include_source: bool = False) -> None:
        super().__init__()
        self.include_source = include_source

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.now(UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        if correlation_id := correlation_id_var.get():
            payload["correlation_id"] = correlation_id
        payload.update(log_fields_var.get() or {})
        for key, value in record.__dict__.items():
            if key not in _RESERVED_LOG_FIELDS and not key.startswith("_"):
                payload[key] = _json_value(value)
        if self.include_source:
            payload.update({"source_file": record.pathname, "source_line": record.lineno})
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False, separators=(",", ":"))


class SecretFilter(logging.Formatter):
    """Redact configured credentials and interaction URLs, including tracebacks."""

    def __init__(self, formatter: logging.Formatter, settings: Settings) -> None:
        super().__init__()
        self.formatter = formatter
        self.secrets = [settings.discord_token.get_secret_value(), settings.database_url]
        if settings.moderation_webhook:
            self.secrets.append(settings.moderation_webhook.get_secret_value())

    def format(self, record: logging.LogRecord) -> str:
        line = self.formatter.format(record)
        for value in sorted(self.secrets, key=len, reverse=True):
            if value:
                line = line.replace(value, "[redacted]")
        line = re.sub(r"Session ID: [a-fA-F0-9]+", "Session ID: [redacted]", line)
        return re.sub(r"(/(?:webhooks|interactions)/[0-9]+/)[^/?\s\"]+", r"\1[redacted]", line)


def configure_logging(settings: Settings) -> None:
    handler = logging.StreamHandler(sys.stdout)
    if settings.log_format == "json":
        handler.setFormatter(JsonFormatter(include_source=settings.log_include_source))
    else:
        handler.setFormatter(
            logging.Formatter(
                "%(asctime)s %(levelname)s %(name)s %(message)s",
                datefmt="%Y-%m-%dT%H:%M:%S%z",
            )
        )
    if handler.formatter:
        handler.setFormatter(SecretFilter(handler.formatter, settings))
    root = logging.getLogger()
    root.handlers.clear()
    root.addHandler(handler)
    root.setLevel(getattr(logging, settings.log_level.upper(), logging.INFO))


@contextlib.contextmanager
def log_context(correlation_id: str | int | None = None, **fields: Any) -> Iterator[None]:
    correlation_token = correlation_id_var.set(
        str(correlation_id) if correlation_id is not None else correlation_id_var.get()
    )
    merged = {
        **(log_fields_var.get() or {}),
        **{key: value for key, value in fields.items() if value is not None},
    }
    fields_token = log_fields_var.set(merged)
    try:
        yield
    finally:
        log_fields_var.reset(fields_token)
        correlation_id_var.reset(correlation_token)


class HealthState:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.discord_connected = False
        self.database_ready = False
        self.permissions_valid = False
        self.scheduler_started = False
        self.shutting_down = False

    @property
    def ready(self) -> bool:
        with self._lock:
            return (
                self.discord_connected
                and self.database_ready
                and self.permissions_valid
                and self.scheduler_started
                and not self.shutting_down
            )

    def update(self, **values: bool) -> None:
        with self._lock:
            for key, value in values.items():
                setattr(self, key, value)

    def snapshot(self) -> dict[str, bool]:
        with self._lock:
            values = {
                "discord_connected": self.discord_connected,
                "database_ready": self.database_ready,
                "permissions_valid": self.permissions_valid,
                "scheduler_started": self.scheduler_started,
                "shutting_down": self.shutting_down,
            }
        values["ready"] = (
            values["discord_connected"]
            and values["database_ready"]
            and values["permissions_valid"]
            and values["scheduler_started"]
            and not values["shutting_down"]
        )
        return values


class Metrics:
    """All labels are bounded to prevent cardinality growth."""

    def __init__(self) -> None:
        self.registry = CollectorRegistry(auto_describe=True)
        ProcessCollector(registry=self.registry)
        PlatformCollector(registry=self.registry)
        GCCollector(registry=self.registry)
        self.info = Info("mensa_bot", "Build and runtime information", registry=self.registry)
        self.ready = Gauge("mensa_bot_ready", "Whether the bot is ready", registry=self.registry)
        self.discord_connected = Gauge(
            "mensa_discord_connected",
            "Whether Discord is connected",
            registry=self.registry,
        )
        self.discord_latency = Gauge(
            "mensa_discord_latency_seconds",
            "Discord gateway latency",
            registry=self.registry,
        )
        self.permissions_valid = Gauge(
            "mensa_public_channel_permissions_valid",
            "Whether public channel configuration is valid",
            registry=self.registry,
        )
        self.api_requests = Counter(
            "mensa_api_requests_total",
            "Mensa API calls",
            ("operation", "outcome"),
            registry=self.registry,
        )
        self.api_duration = Histogram(
            "mensa_api_request_duration_seconds",
            "Mensa API request duration",
            ("operation",),
            registry=self.registry,
        )
        self.api_retries = Counter(
            "mensa_api_retries_total",
            "Mensa API retries",
            ("operation", "reason"),
            registry=self.registry,
        )
        self.api_last_success = Gauge(
            "mensa_api_last_success_timestamp_seconds",
            "Unix time of the last successful API operation",
            registry=self.registry,
        )
        self.cache_fallbacks = Counter(
            "mensa_cache_fallbacks_total",
            "Uses of a cached snapshot after an API failure",
            registry=self.registry,
        )
        self.db_operations = Counter(
            "mensa_db_operations_total",
            "Database operations",
            ("operation", "outcome"),
            registry=self.registry,
        )
        self.db_duration = Histogram(
            "mensa_db_operation_duration_seconds",
            "Database operation duration",
            ("operation",),
            registry=self.registry,
        )
        self.db_pool_checked_out = Gauge(
            "mensa_db_pool_checked_out_connections",
            "Currently checked out database connections",
            registry=self.registry,
        )
        self.db_pool_size = Gauge(
            "mensa_db_pool_size_connections",
            "Configured SQLAlchemy pool size",
            registry=self.registry,
        )
        self.interactions = Counter(
            "mensa_discord_interactions_total",
            "Discord interactions",
            ("action", "outcome"),
            registry=self.registry,
        )
        self.interaction_duration = Histogram(
            "mensa_discord_interaction_duration_seconds",
            "Discord interaction duration",
            ("action",),
            registry=self.registry,
        )
        self.message_updates = Counter(
            "mensa_message_updates_total",
            "Tracked Discord message updates",
            ("kind", "outcome"),
            registry=self.registry,
        )
        self.tracked_messages = Gauge(
            "mensa_tracked_messages",
            "Currently tracked messages",
            ("kind",),
            registry=self.registry,
        )
        self.embed_size = Histogram(
            "mensa_embed_characters",
            "Characters in rendered embed messages",
            buckets=(500, 1000, 2000, 3000, 4000, 5000, 6000),
            registry=self.registry,
        )
        self.embed_fields = Histogram(
            "mensa_embed_fields",
            "Fields in rendered embed messages",
            buckets=(1, 3, 5, 8, 12, 18, 25),
            registry=self.registry,
        )
        self.scheduler_runs = Counter(
            "mensa_scheduler_runs_total",
            "Scheduler runs",
            ("task", "outcome"),
            registry=self.registry,
        )
        self.scheduler_last_success = Gauge(
            "mensa_scheduler_last_success_timestamp_seconds",
            "Unix time of the last successful scheduler run",
            ("task",),
            registry=self.registry,
        )
        self.scheduler_next_run = Gauge(
            "mensa_scheduler_next_run_timestamp_seconds",
            "Unix time of the next scheduled run",
            ("task",),
            registry=self.registry,
        )
        # Expose zero before the first failure so increase() sees the first event.
        self.scheduler_last_success.labels("refresh")
        for kind in ("public", "requested"):
            for outcome in ("forbidden", "inaccessible"):
                self.message_updates.labels(kind, outcome)
        self.public_posts = Counter(
            "mensa_public_posts_total",
            "Public post attempts",
            ("outcome",),
            registry=self.registry,
        )
        self.public_post_last_success = Gauge(
            "mensa_public_post_last_success_timestamp_seconds",
            "Unix time of the last successful public post",
            registry=self.registry,
        )
        self.public_posts.labels("blocked")
        self.public_post_due = Gauge(
            "mensa_public_post_due",
            "One when today's public post should exist but does not",
            registry=self.registry,
        )
        self.expired_messages = Counter(
            "mensa_expired_messages_total",
            "Expired interactive messages",
            registry=self.registry,
        )
        self.exceptions = Counter(
            "mensa_exceptions_total",
            "Caught exceptions by component and class",
            ("component", "exception_type"),
            registry=self.registry,
        )

    @contextlib.contextmanager
    def observe(self, histogram: Histogram, *labels: str) -> Iterator[None]:
        started = time.perf_counter()
        try:
            yield
        finally:
            histogram.labels(*labels).observe(time.perf_counter() - started)

    def api_event(self, event: str, values: dict[str, Any]) -> None:
        operation = str(values.get("operation", "unknown"))
        if event == "retry":
            logging.getLogger(__name__).warning(
                "Retrying Mensa API request",
                extra={
                    "event": "api.retry",
                    "operation": operation,
                    "reason": values.get("reason"),
                    "attempt": values.get("attempt"),
                },
            )
            self.api_retries.labels(operation, str(values.get("reason", "unknown"))).inc()

    def mark_health(self, state: HealthState) -> None:
        snapshot = state.snapshot()
        self.ready.set(int(snapshot["ready"]))
        self.discord_connected.set(int(snapshot["discord_connected"]))
        self.permissions_valid.set(int(snapshot["permissions_valid"]))


class ObservabilityServer:
    def __init__(
        self,
        host: str,
        port: int,
        metrics: Metrics,
        health: HealthState,
    ) -> None:
        self.host = host
        self.port = port
        self.metrics = metrics
        self.health = health
        self._server: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        metrics = self.metrics
        health = self.health

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:  # noqa: N802
                if self.path == "/metrics":
                    body = generate_latest(metrics.registry)
                    self.send_response(HTTPStatus.OK)
                    self.send_header("Content-Type", CONTENT_TYPE_LATEST)
                elif self.path == "/health/live":
                    body = b'{"status":"alive"}'
                    self.send_response(HTTPStatus.OK)
                    self.send_header("Content-Type", "application/json")
                elif self.path == "/health/ready":
                    snapshot = health.snapshot()
                    body = json.dumps(snapshot, separators=(",", ":")).encode()
                    self.send_response(
                        HTTPStatus.OK if snapshot["ready"] else HTTPStatus.SERVICE_UNAVAILABLE
                    )
                    self.send_header("Content-Type", "application/json")
                else:
                    body = b'{"error":"not found"}'
                    self.send_response(HTTPStatus.NOT_FOUND)
                    self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, format: str, *args: object) -> None:
                return

        self._server = ThreadingHTTPServer((self.host, self.port), Handler)
        self._thread = threading.Thread(
            target=self._server.serve_forever,
            name="observability-http",
            daemon=True,
        )
        self._thread.start()

    @property
    def bound_port(self) -> int:
        if self._server is None:
            return self.port
        return int(self._server.server_address[1])

    def close(self) -> None:
        if self._server:
            self._server.shutdown()
            self._server.server_close()
        if self._thread:
            self._thread.join(timeout=5)


def _json_value(value: Any) -> Any:
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    if isinstance(value, datetime):
        return value.isoformat()
    return str(value)
