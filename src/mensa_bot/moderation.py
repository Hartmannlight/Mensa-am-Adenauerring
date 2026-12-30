"""Optional, non-blocking-for-users burst reports after the menu was sent."""

import logging
import re
import time
from collections import deque

import aiohttp
from pydantic import SecretStr

logger = logging.getLogger(__name__)


class ModerationAlerts:
    def __init__(self, webhook: SecretStr | None) -> None:
        self.url = webhook.get_secret_value() if webhook else ""
        if self.url and not re.fullmatch(
            r"https://discord\.com/api/(?:v10/)?webhooks/[0-9]+/[\w.-]+", self.url
        ):
            raise ValueError("Invalid MODERATION_WEBHOOK_URL")
        self.recent: deque[tuple[float, int]] = deque()
        self.reported: dict[int, float] = {}
        self.pause_until = 0.0
        self.session: aiohttp.ClientSession | None = None

    async def record(self, user_id: int, jump_url: str) -> None:
        if not self.url:
            return
        now = time.monotonic()
        while self.recent and self.recent[0][0] <= now - 60:
            self.recent.popleft()
        self.recent.append((now, user_id))
        self.reported = {uid: end for uid, end in self.reported.items() if end > now}
        if now < self.pause_until or user_id in self.reported:
            return
        if sum(uid == user_id for _, uid in self.recent) < 10:
            return
        self.reported[user_id] = now + 600
        self.pause_until = now + 2
        if self.session is None:
            self.session = aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=5))
        try:
            async with self.session.post(
                self.url,
                allow_redirects=False,
                json={
                    "content": f"<@{user_id}> hat ≥10× /mensa in 60 Sekunden genutzt. "
                    f"[Letzte Nachricht]({jump_url})",
                    "allowed_mentions": {"parse": []},
                    "flags": 4096,
                },
            ) as response:
                if 200 <= response.status < 300:
                    return
                if 400 <= response.status < 500 and response.status != 429:
                    self.url = ""
                retry = response.headers.get("Retry-After", "60")
                self.pause_until = now + max(60, float(retry))
                logger.warning(
                    "Moderation webhook rejected report",
                    extra={"event": "moderation.rejected", "status": response.status},
                )
        except (aiohttp.ClientError, TimeoutError, ValueError):
            self.pause_until = now + 60
            logger.warning("Moderation webhook unavailable", extra={"event": "moderation.failed"})

    async def close(self) -> None:
        if self.session:
            await self.session.close()
