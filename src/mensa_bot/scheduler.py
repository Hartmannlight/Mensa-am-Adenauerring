"""Background scheduling without blocking the Discord event loop."""

from __future__ import annotations

import asyncio
import logging
import time as system_time
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from .service import BotService

logger = logging.getLogger(__name__)


class Scheduler:
    def __init__(self, service: BotService) -> None:
        self.service = service
        self.zone = ZoneInfo(service.settings.timezone)
        self.public_enabled = True
        self._tasks: list[asyncio.Task[None]] = []

    def start(self) -> None:
        if self._tasks:
            return
        self._tasks = [
            asyncio.create_task(self._refresh_loop(), name="menu-refresh"),
            asyncio.create_task(self._daily_post_loop(), name="daily-post"),
            asyncio.create_task(self._close_loop(), name="closing-status"),
            asyncio.create_task(self._cleanup_loop(), name="message-cleanup"),
        ]
        self.service.health.update(scheduler_started=True)
        self.service.metrics.mark_health(self.service.health)
        logger.info("Scheduler started", extra={"event": "scheduler.started"})

    async def reconcile(self) -> None:
        """Restore time-derived state and a missed post after a restart."""
        now = self.service.now()
        if now.timetz().replace(tzinfo=None) >= self.service.settings.close_time:
            await self.service.refresh_today_status()
            return
        if (
            self.public_enabled
            and now.weekday() < 5
            and now.timetz().replace(tzinfo=None) >= self.service.settings.daily_post_time
        ):
            await self.service.create_public_post()

    async def close(self) -> None:
        for task in self._tasks:
            task.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)
        self._tasks.clear()
        self.service.health.update(scheduler_started=False)
        self.service.metrics.mark_health(self.service.health)

    async def _run(self, job: str, function) -> None:
        started = system_time.perf_counter()
        try:
            await function()
        except Exception as error:
            self.service.metrics.scheduler_runs.labels(job, "error").inc()
            self.service.metrics.exceptions.labels("scheduler", type(error).__name__).inc()
            logger.exception(
                "Scheduled job failed",
                extra={"event": "scheduler.failed", "job": job},
            )
        else:
            self.service.metrics.scheduler_runs.labels(job, "success").inc()
            self.service.metrics.scheduler_last_success.labels(job).set_to_current_time()
            logger.info(
                "Scheduled job completed",
                extra={
                    "event": "scheduler.completed",
                    "job": job,
                    "duration_seconds": round(system_time.perf_counter() - started, 3),
                },
            )

    async def _refresh_loop(self) -> None:
        while True:
            await self._run("refresh", self.service.refresh_active_dates)
            await self._run("public_post_watchdog", self.service.update_public_post_due)
            if self.service.bot:
                self.service.metrics.discord_latency.set(self.service.bot.latency)
            self.service.metrics.scheduler_next_run.labels("refresh").set(
                system_time.time() + self.service.settings.refresh_interval_seconds
            )
            await asyncio.sleep(self.service.settings.refresh_interval_seconds)

    async def _daily_post_loop(self) -> None:
        while True:
            delay = _seconds_until(
                self.service.settings.daily_post_time, self.zone, weekdays_only=True
            )
            self.service.metrics.scheduler_next_run.labels("daily_post").set(
                system_time.time() + delay
            )
            await asyncio.sleep(delay)
            if self.public_enabled:
                await self._run("daily_post", self.service.create_public_post)

    async def _close_loop(self) -> None:
        while True:
            delay = _seconds_until(self.service.settings.close_time, self.zone)
            self.service.metrics.scheduler_next_run.labels("closing_status").set(
                system_time.time() + delay
            )
            await asyncio.sleep(delay)
            await self._run("closing_status", self.service.refresh_today_status)

    async def _cleanup_loop(self) -> None:
        while True:
            await self._run("cleanup", self.service.cleanup_expired)
            self.service.metrics.scheduler_next_run.labels("cleanup").set(system_time.time() + 3600)
            await asyncio.sleep(3600)


def _seconds_until(target: time, zone: ZoneInfo, *, weekdays_only: bool = False) -> float:
    now = datetime.now(zone)
    candidate = datetime.combine(now.date(), target, zone)
    if candidate <= now:
        candidate += timedelta(days=1)
    if weekdays_only:
        while candidate.weekday() >= 5:
            candidate += timedelta(days=1)
    return max((candidate - now).total_seconds(), 0.1)
