"""Application service joining API, database, rendering, and Discord."""

from __future__ import annotations

import logging
import time
from dataclasses import replace
from datetime import UTC, date, datetime
from typing import TYPE_CHECKING
from zoneinfo import ZoneInfo

import discord

from mensa_ka import AsyncMensaApiClient, DailySnapshot, MensaApiError

from .config import Settings
from .domain import MessageKind, TrackedMessage, closed_for_day, next_weekdays
from .observability import HealthState, Metrics
from .persistence import Repository
from .rendering import MenuRenderer

if TYPE_CHECKING:
    from .bot import MensaBot
    from .views import MenuView

logger = logging.getLogger(__name__)


def can_update(channel: object, guild_id: int) -> bool:
    if not isinstance(channel, (discord.TextChannel, discord.Thread)):
        return False
    if channel.guild.id != guild_id or channel.guild.me is None:
        return False
    permissions = channel.permissions_for(channel.guild.me)
    if isinstance(channel, discord.Thread):
        if channel.archived or channel.locked or not permissions.send_messages_in_threads:
            return False
    elif not permissions.send_messages:
        return False
    return permissions.view_channel and permissions.embed_links and permissions.read_message_history


class BotService:
    def __init__(
        self,
        settings: Settings,
        api: AsyncMensaApiClient,
        repository: Repository,
        renderer: MenuRenderer,
        metrics: Metrics | None = None,
        health: HealthState | None = None,
    ) -> None:
        self.settings = settings
        self.api = api
        self.repository = repository
        self.renderer = renderer
        self.metrics = metrics or Metrics()
        self.health = health or HealthState()
        self.bot: MensaBot | None = None
        self.menu_view: MenuView | None = None
        self.zone = ZoneInfo(settings.timezone)

    def bind(self, bot: MensaBot, menu_view: MenuView) -> None:
        self.bot = bot
        self.menu_view = menu_view

    def now(self) -> datetime:
        return datetime.now(self.zone)

    async def snapshot(self, service_date: date, *, force: bool = False) -> DailySnapshot:
        if not force and (cached := await self.repository.get_snapshot(service_date)):
            return cached
        try:
            started = time.perf_counter()
            try:
                value = await self.api.fetch_day(service_date)
            except Exception as error:
                self.metrics.api_requests.labels("fetch_day", "error").inc()
                self.metrics.exceptions.labels("mensa_api", type(error).__name__).inc()
                raise
            else:
                self.metrics.api_requests.labels("fetch_day", "success").inc()
                self.metrics.api_last_success.set_to_current_time()
            finally:
                self.metrics.api_duration.labels("fetch_day").observe(time.perf_counter() - started)
            await self.repository.save_snapshot(value)
            return value
        except MensaApiError:
            logger.exception(
                "API request failed",
                extra={"event": "api.fetch.failed", "service_date": service_date},
            )
            if cached := await self.repository.get_snapshot(service_date):
                self.metrics.cache_fallbacks.inc()
                logger.warning(
                    "Serving last known good snapshot",
                    extra={"event": "cache.fallback", "service_date": service_date},
                )
                return cached
            raise

    async def render(
        self, state: TrackedMessage, *, force: bool = False
    ) -> tuple[discord.ui.LayoutView, TrackedMessage]:
        snapshot = await self.snapshot(state.service_date, force=force)
        layout = self.renderer.render(snapshot, state, self.now())
        if state.kind is MessageKind.REQUESTED and self.menu_view:
            self.menu_view.add_controls(layout, state)
        self.metrics.embed_size.observe(layout.content_length())
        self.metrics.embed_fields.observe(layout.total_children_count)
        return layout, replace(state, render_hash=self.renderer.render_hash(layout))

    async def update_discord_message(self, state: TrackedMessage, *, force: bool = False) -> None:
        if self.bot is None:
            raise RuntimeError("Service is not bound to a Discord client")
        try:
            channel = self.bot.get_channel(state.channel_id)
            if not isinstance(channel, (discord.TextChannel, discord.Thread)) or not can_update(
                channel, self.settings.discord_guild_id
            ):
                logger.warning(
                    "Skipping inaccessible menu",
                    extra={
                        "event": "message.inaccessible",
                        "channel_id": state.channel_id,
                        "message_id": state.message_id,
                    },
                )
                self.metrics.message_updates.labels(state.kind.value, "inaccessible").inc()
                return
            message = channel.get_partial_message(state.message_id)
            layout, updated = await self.render(state, force=force)
            await message.edit(
                content=None,
                embeds=[],
                view=layout,
                allowed_mentions=discord.AllowedMentions.none(),
            )
            await self.repository.save_message(updated)
            self.metrics.message_updates.labels(state.kind.value, "success").inc()
        except discord.NotFound:
            logger.info("Tracked message %s no longer exists", state.message_id)
            await self.repository.deactivate_message(state.message_id)
            self.metrics.message_updates.labels(state.kind.value, "not_found").inc()
            self.metrics.tracked_messages.labels(state.kind.value).dec()
        except discord.Forbidden:
            logger.warning(
                "Discord refused update, disabling tracking",
                extra={
                    "event": "message.forbidden",
                    "message_id": state.message_id,
                    "channel_id": state.channel_id,
                },
            )
            await self.repository.deactivate_message(state.message_id)
            self.metrics.tracked_messages.labels(state.kind.value).dec()
            self.metrics.message_updates.labels(state.kind.value, "forbidden").inc()

    async def refresh_active_dates(self) -> None:
        today = self.now().date()
        dates = next_weekdays(today, self.settings.refresh_future_weekdays)
        started = time.perf_counter()
        try:
            snapshots = await self.api.fetch_days(dates)
        except Exception as error:
            self.metrics.api_requests.labels("fetch_days", "error").inc()
            self.metrics.exceptions.labels("mensa_api", type(error).__name__).inc()
            raise
        else:
            self.metrics.api_requests.labels("fetch_days", "success").inc()
            self.metrics.api_last_success.set_to_current_time()
        finally:
            self.metrics.api_duration.labels("fetch_days").observe(time.perf_counter() - started)
        changed: list[date] = []
        for snapshot in snapshots:
            if await self.repository.save_snapshot(snapshot):
                changed.append(snapshot.service_date)
        if not changed:
            return
        states = await self.repository.active_messages_for_dates(changed)
        for state in states:
            await self.update_discord_message(state)

    async def refresh_today_status(self) -> None:
        today = self.now().date()
        states = await self.repository.active_messages_for_dates((today,))
        for state in states:
            await self.update_discord_message(state)

    async def create_public_post(self) -> None:
        if self.bot is None:
            raise RuntimeError("Service is not bound to a Discord client")
        today = self.now().date()
        if today.weekday() >= 5:
            self.metrics.public_posts.labels("skipped_weekend").inc()
            return
        snapshot = await self.snapshot(today, force=True)
        canteen = snapshot.find_canteen(self.settings.mensa_canteen_id)
        if (
            canteen is None
            or closed_for_day(canteen)
            or not any(line.meals for line in canteen.lines)
        ):
            logger.info("No public post created: no menu for %s", today)
            self.metrics.public_posts.labels("skipped_no_menu").inc()
            return
        async with self.repository.public_post_lock(
            self.settings.discord_guild_id, self.settings.public_channel_id, today
        ):
            if state := await self.repository.public_message(
                self.settings.discord_guild_id, self.settings.public_channel_id, today
            ):
                await self.update_discord_message(state)
                self.metrics.public_posts.labels("updated_existing").inc()
                self.metrics.public_post_due.set(0)
                return
            channel = self.bot.get_channel(self.settings.public_channel_id)
            if not isinstance(channel, discord.TextChannel):
                raise RuntimeError("PUBLIC_CHANNEL_ID is not a guild text channel")
            provisional = TrackedMessage(
                message_id=0,
                channel_id=channel.id,
                guild_id=channel.guild.id,
                kind=MessageKind.PUBLIC,
                service_date=today,
                created_at=datetime.now(UTC),
            )
            layout, provisional = await self.render(provisional)
            if not self.bot.check_public_channel():
                return
            try:
                message = await channel.send(
                    view=layout, allowed_mentions=discord.AllowedMentions.none()
                )
            except discord.Forbidden:
                self.bot.public_forbidden = True
                self.bot.check_public_channel()
                logger.error(
                    "Discord denied posting. Waiting for permission changes.",
                    extra={"event": "publication.forbidden", "channel_id": channel.id},
                )
                self.metrics.public_posts.labels("blocked").inc()
                return
            state = replace(provisional, message_id=message.id)
            await self.repository.save_message(state)
            self.metrics.tracked_messages.labels(MessageKind.PUBLIC.value).inc()
            if not self.bot.check_public_channel():
                logger.warning(
                    "Post sent but publication blocked",
                    extra={"event": "publication.blocked", "message_id": message.id},
                )
                self.metrics.public_posts.labels("blocked").inc()
                return
            try:
                await message.publish()
            except discord.HTTPException as error:
                self.metrics.public_posts.labels("blocked").inc()
                logger.error(
                    "Discord did not publish the saved post",
                    extra={
                        "event": "publication.failed",
                        "message_id": message.id,
                        "status": error.status,
                        "discord_code": error.code,
                    },
                )
                if isinstance(error, discord.Forbidden):
                    self.bot.public_forbidden = True
                    self.bot.check_public_channel()
                return
            logger.info(
                "Published daily menu",
                extra={
                    "event": "publication.completed",
                    "message_id": message.id,
                    "channel_id": channel.id,
                    "service_date": today,
                },
            )
            self.metrics.public_posts.labels("created").inc()
            self.metrics.public_post_last_success.set_to_current_time()
            self.metrics.public_post_due.set(0)

    async def cleanup_expired(self) -> None:
        states = await self.repository.expire_messages(datetime.now(UTC))
        self.metrics.expired_messages.inc(len(states))
        for state in states:
            self.metrics.tracked_messages.labels(state.kind.value).dec()
        if self.bot is None:
            return
        for state in states:
            try:
                channel = self.bot.get_channel(state.channel_id)
                if not isinstance(channel, (discord.TextChannel, discord.Thread)) or not can_update(
                    channel, self.settings.discord_guild_id
                ):
                    continue
                message = await channel.fetch_message(state.message_id)
                if message.flags.components_v2:
                    layout = discord.ui.LayoutView.from_message(message)
                    for item in list(layout.walk_children()):
                        if isinstance(item, discord.ui.ActionRow):
                            if isinstance(item.parent, discord.ui.Container):
                                item.parent.remove_item(item)
                            else:
                                layout.remove_item(item)
                    await message.edit(view=layout, allowed_mentions=discord.AllowedMentions.none())
                else:
                    await message.edit(view=None)
            except (discord.NotFound, discord.Forbidden):
                logger.info("Could not remove expired view from message %s", state.message_id)

    async def update_public_post_due(self) -> bool:
        now = self.now()
        due = False
        if (
            now.weekday() < 5
            and self.settings.daily_post_time
            <= now.timetz().replace(tzinfo=None)
            < self.settings.close_time
        ):
            state = await self.repository.public_message(
                self.settings.discord_guild_id,
                self.settings.public_channel_id,
                now.date(),
            )
            due = state is None
            if due and (snapshot := await self.repository.get_snapshot(now.date())):
                canteen = snapshot.find_canteen(self.settings.mensa_canteen_id)
                if canteen and closed_for_day(canteen):
                    due = False
        self.metrics.public_post_due.set(int(due))
        if due:
            logger.warning(
                "Today's public post is overdue",
                extra={"event": "public_post.overdue", "service_date": now.date()},
            )
        return due
