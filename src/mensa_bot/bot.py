"""Discord client and the single public slash command."""

from __future__ import annotations

import logging
import platform
import time
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from uuid import NAMESPACE_URL, uuid5

import discord
from discord import app_commands

from mensa_ka import AsyncMensaApiClient

from .config import Settings
from .domain import MessageKind, TrackedMessage
from .layout import Explore
from .moderation import ModerationAlerts
from .observability import HealthState, Metrics, ObservabilityServer
from .persistence import Repository
from .rendering import MenuRenderer
from .scheduler import Scheduler
from .service import BotService, can_update
from .views import MenuView

logger = logging.getLogger(__name__)


class MensaBot(discord.Client):
    def __init__(self, settings: Settings) -> None:
        super().__init__(
            intents=discord.Intents(guilds=True), allowed_mentions=discord.AllowedMentions.none()
        )
        self.settings = settings
        self.public_forbidden = False
        self.moderation = ModerationAlerts(settings.moderation_webhook)
        self.metrics = Metrics()
        self.health = HealthState()
        self.metrics.info.info(
            {"python": platform.python_version(), "discord_py": discord.__version__}
        )
        self.observability_server = (
            ObservabilityServer(
                settings.metrics_bind_address,
                settings.metrics_port,
                self.metrics,
                self.health,
            )
            if settings.metrics_enabled
            else None
        )
        client_id = settings.mensa_client_id or uuid5(
            NAMESPACE_URL, "https://mensa-ka.de/discord-bot"
        )
        self.api = AsyncMensaApiClient(
            settings.mensa_api_url,
            client_id=client_id,
            timeout=settings.request_timeout_seconds,
            event_hook=self.metrics.api_event,
        )
        self.repository = Repository(
            settings.database_url, metrics=self.metrics, health=self.health
        )
        self.renderer = MenuRenderer(settings)
        self.service = BotService(
            settings, self.api, self.repository, self.renderer, self.metrics, self.health
        )
        self.menu_view = MenuView(self.service)
        self.service.bind(self, self.menu_view)
        self.scheduler = Scheduler(self.service)
        self.tree = app_commands.CommandTree(self)

    async def setup_hook(self) -> None:
        if self.observability_server:
            self.observability_server.start()
            logger.info(
                "Observability HTTP server started",
                extra={
                    "event": "observability.started",
                    "bind_address": self.settings.metrics_bind_address,
                    "port": self.observability_server.bound_port,
                },
            )
        self.add_view(self.menu_view)
        self.add_dynamic_items(Explore)

        guild = discord.Object(id=self.settings.discord_guild_id)

        @self.tree.command(
            name="mensa", description="Zeigt den Speiseplan der Mensa am Adenauerring.", guild=guild
        )
        async def mensa(interaction: discord.Interaction) -> None:
            await self._send_menu(interaction, 0)

        # The previous deployment registered /mensa embed globally. Handle existing
        # clients locally without changing global commands on other servers.
        legacy = app_commands.Group(name="mensa", description="Früherer Mensa-Befehl")

        @legacy.command(name="embed")
        async def embed(interaction: discord.Interaction, days_ahead: int = 0) -> None:
            if not 0 <= days_ahead <= 30:
                await interaction.response.send_message(
                    "Bitte wähle zwischen 0 und 30 Tagen im Voraus.", ephemeral=True
                )
                return
            await self._send_menu(interaction, days_ahead)

        self.tree.add_command(legacy)

        @self.tree.error
        async def command_error(
            interaction: discord.Interaction, error: app_commands.AppCommandError
        ) -> None:
            self.metrics.exceptions.labels("discord_command", type(error).__name__).inc()
            logger.error(
                "Discord command failed",
                exc_info=error,
                extra={
                    "event": "interaction.failed",
                    "interaction_id": interaction.id,
                    "channel_id": interaction.channel_id,
                },
            )

            if not interaction.response.is_done() and not interaction.is_expired():
                try:
                    await interaction.response.send_message(
                        "Der Befehl konnte nicht ausgeführt werden. Bitte nutze /mensa.",
                        ephemeral=True,
                    )
                except discord.HTTPException as failure:
                    logger.warning(
                        "Cannot acknowledge command",
                        extra={"event": "interaction.ack_failed", "discord_code": failure.code},
                    )

        synced = await self.tree.sync(guild=guild)
        logger.info(
            "Server commands synchronized",
            extra={
                "event": "discord.commands_synced",
                "guild_id": guild.id,
                "commands": {cmd.name: cmd.id for cmd in synced},
            },
        )

    async def _send_menu(self, interaction: discord.Interaction, days_ahead: int) -> None:
        logger.info(
            "Menu requested",
            extra={
                "event": "interaction.received",
                "interaction_id": interaction.id,
                "channel_id": interaction.channel_id,
            },
        )
        started = time.perf_counter()
        if not can_update(interaction.channel, self.settings.discord_guild_id):
            logger.warning(
                "Cannot maintain menu in this channel",
                extra={
                    "event": "interaction.channel_unavailable",
                    "channel_id": interaction.channel_id,
                },
            )
            await interaction.response.send_message(
                "Bitte nutze einen Textkanal, in dem ich Nachrichten und Embeds senden "
                "und den Verlauf lesen kann.",
                ephemeral=True,
            )
            return
        await interaction.response.defer(thinking=True)
        now = self.service.now()
        state = TrackedMessage(
            message_id=0,
            channel_id=interaction.channel_id or 0,
            guild_id=interaction.guild_id or 0,
            kind=MessageKind.REQUESTED,
            service_date=now.date() + timedelta(days=days_ahead),
            owner_user_id=interaction.user.id,
            created_at=datetime.now(UTC),
            expires_at=datetime.now(UTC) + timedelta(days=self.settings.tracked_message_ttl_days),
        )
        try:
            layout, state = await self.service.render(state, force=True)
        except Exception as error:
            self.metrics.interactions.labels("slash_mensa", "error").inc()
            self.metrics.exceptions.labels("discord_interaction", type(error).__name__).inc()
            self.metrics.interaction_duration.labels("slash_mensa").observe(
                time.perf_counter() - started
            )
            logger.exception("Slash command failed while loading menu")
            await interaction.followup.send(
                "Der Speiseplan ist gerade nicht erreichbar. Bitte versuche es später erneut.",
                ephemeral=True,
            )
            return
        message = await interaction.edit_original_response(
            view=layout, allowed_mentions=discord.AllowedMentions.none()
        )
        state = replace(
            state,
            message_id=message.id,
            channel_id=message.channel.id,
            guild_id=message.guild.id if message.guild else 0,
        )
        await self.repository.save_message(state)
        self.metrics.tracked_messages.labels(MessageKind.REQUESTED.value).inc()
        self.metrics.interactions.labels("slash_mensa", "success").inc()
        self.metrics.interaction_duration.labels("slash_mensa").observe(
            time.perf_counter() - started
        )
        logger.info(
            "Slash command completed",
            extra={
                "event": "interaction.completed",
                "interaction_id": interaction.id,
                "guild_id": interaction.guild_id,
                "channel_id": interaction.channel_id,
                "message_id": message.id,
            },
        )
        await self.moderation.record(interaction.user.id, message.jump_url)

    async def on_ready(self) -> None:
        await self.repository.ping()
        for kind, count in (await self.repository.count_active_messages()).items():
            self.metrics.tracked_messages.labels(kind.value).set(count)
        self.health.update(discord_connected=True)
        self.check_public_channel()
        channel = self.get_channel(self.settings.public_channel_id)
        if isinstance(channel, discord.TextChannel) and channel.guild.me:
            permissions = channel.permissions_for(channel.guild.me)
            logger.info(
                "Effective channel permissions",
                extra={
                    "event": "discord.channel_permissions",
                    "channel_id": channel.id,
                    "guild_id": channel.guild.id,
                    "announcement": channel.is_news(),
                    "everyone_send": channel.permissions_for(
                        channel.guild.default_role
                    ).send_messages,
                    "permissions": {
                        key: getattr(permissions, key)
                        for key in (
                            "view_channel",
                            "send_messages",
                            "embed_links",
                            "read_message_history",
                            "external_emojis",
                            "administrator",
                        )
                    },
                },
            )
        else:
            logger.warning(
                "Configured text channel unavailable",
                extra={
                    "event": "discord.channel_unavailable",
                    "channel_id": self.settings.public_channel_id,
                },
            )
        self.scheduler.start()
        self.metrics.mark_health(self.health)
        logger.info(
            "Discord client ready",
            extra={
                "event": "discord.ready",
                "user": str(self.user),
                "public_posting_enabled": self.scheduler.public_enabled,
            },
        )

    async def on_disconnect(self) -> None:
        self.health.update(discord_connected=False)
        self.metrics.mark_health(self.health)
        logger.warning("Discord disconnected", extra={"event": "discord.disconnected"})

    async def on_resumed(self) -> None:
        self.health.update(discord_connected=True)
        self.metrics.mark_health(self.health)
        logger.info("Discord session resumed", extra={"event": "discord.resumed"})

    def check_public_channel(self) -> bool:
        enabled = self.settings.public_posts_enabled
        valid = not enabled or (not self.public_forbidden and self._validate_public_channel())
        self.scheduler.public_enabled = enabled and valid
        self.health.update(permissions_valid=valid)
        self.metrics.mark_health(self.health)
        return self.scheduler.public_enabled

    async def on_guild_channel_update(self, before, after) -> None:
        if after.id == self.settings.public_channel_id:
            self.public_forbidden = False
            self.check_public_channel()

    async def on_guild_channel_delete(self, channel) -> None:
        if channel.id == self.settings.public_channel_id:
            self.public_forbidden = False
            self.check_public_channel()

    async def on_guild_role_update(self, before, after) -> None:
        if after.guild.id == self.settings.discord_guild_id:
            self.public_forbidden = False
            self.check_public_channel()

    def _validate_public_channel(self) -> bool:
        channel = self.get_channel(self.settings.public_channel_id)
        if not isinstance(channel, discord.TextChannel):
            logger.error("PUBLIC_CHANNEL_ID is not a guild text/announcement channel")
            return False
        if channel.guild.id != self.settings.discord_guild_id:
            logger.error("PUBLIC_CHANNEL_ID belongs to another guild")
            return False
        if not channel.is_news():
            logger.error("Configured public channel is not an announcement channel")
            return False
        member = channel.guild.me
        if member is None:
            logger.error("Could not resolve the bot guild member")
            return False
        permissions = channel.permissions_for(member)
        required = {
            "view_channel": permissions.view_channel,
            "send_messages": permissions.send_messages,
            "embed_links": permissions.embed_links,
            "read_message_history": permissions.read_message_history,
        }
        missing = [name for name, available in required.items() if not available]
        configured_emojis = (
            self.settings.emoji_rating,
            self.settings.emoji_previous,
            self.settings.emoji_next,
            self.settings.emoji_today,
        )
        uses_external_emojis = any(value.startswith("<") for value in configured_emojis)
        if uses_external_emojis and not permissions.external_emojis:
            missing.append("external_emojis")
        if missing:
            logger.error("Missing public channel permissions: %s", ", ".join(missing))
            return False
        if channel.permissions_for(channel.guild.default_role).send_messages:
            logger.error("Public channel is not read-only for @everyone")
            return False
        return True

    async def close(self) -> None:
        self.health.update(shutting_down=True)
        self.metrics.mark_health(self.health)
        await self.scheduler.close()
        await self.moderation.close()
        await self.api.close()
        await self.repository.close()
        await super().close()
        if self.observability_server:
            self.observability_server.close()
