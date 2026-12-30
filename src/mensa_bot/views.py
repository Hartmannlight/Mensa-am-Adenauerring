"""Persistent and ephemeral Discord component views."""

from __future__ import annotations

import logging

import discord

from .domain import TrackedMessage, shift_weekday
from .service import BotService, can_update

logger = logging.getLogger(__name__)


class MenuView(discord.ui.View):
    """Stateless persistent view; message-specific state is loaded from PostgreSQL."""

    def __init__(self, service: BotService) -> None:
        super().__init__(timeout=None)
        self.service = service
        emojis = {
            "mensa:previous": service.settings.emoji_previous,
            "mensa:today": service.settings.emoji_today,
            "mensa:next": service.settings.emoji_next,
        }
        for child in self.children:
            if isinstance(child, discord.ui.Button) and child.custom_id in emojis:
                child.emoji = emojis[child.custom_id]

    def add_controls(self, layout: discord.ui.LayoutView) -> None:
        row = discord.ui.ActionRow()
        for item in self.children:
            if not isinstance(item, discord.ui.Button):
                continue
            button = discord.ui.Button(
                label=item.label, emoji=item.emoji, style=item.style, custom_id=item.custom_id
            )
            button.callback = item.callback
            row.add_item(button)
        layout.add_item(row)
        layout.interaction_check = self.interaction_check
        layout.on_error = self.on_error

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if not can_update(interaction.channel, self.service.settings.discord_guild_id):
            await interaction.response.send_message(
                "Mir fehlen die Kanalrechte für diese Ansicht.", ephemeral=True
            )
            return False
        custom_id = interaction.data.get("custom_id", "unknown") if interaction.data else "unknown"
        action = str(custom_id).removeprefix("mensa:")
        self.service.metrics.interactions.labels(action, "received").inc()
        logger.info(
            "Menu interaction",
            extra={
                "event": "component.received",
                "action": action,
                "interaction_id": interaction.id,
                "message_id": interaction.message.id if interaction.message else None,
            },
        )
        return True

    async def on_error(
        self,
        interaction: discord.Interaction,
        error: Exception,
        item: discord.ui.Item[MenuView],
    ) -> None:
        action = str(getattr(item, "custom_id", "unknown")).removeprefix("mensa:")
        self.service.metrics.interactions.labels(action, "error").inc()
        self.service.metrics.exceptions.labels("discord_interaction", type(error).__name__).inc()
        logger.error(
            "Component failed",
            exc_info=error,
            extra={
                "event": "component.failed",
                "action": action,
                "interaction_id": interaction.id,
                "channel_id": interaction.channel_id,
            },
        )

    async def _state(self, interaction: discord.Interaction) -> TrackedMessage | None:
        if interaction.message is None:
            return None
        state = await self.service.repository.get_message(interaction.message.id)
        if state is None or not state.active:
            self.service.metrics.interactions.labels("load_state", "inactive").inc()
            await interaction.response.send_message(
                "Diese Ansicht ist nicht mehr aktiv. Nutze `/mensa` für eine neue Ansicht.",
                ephemeral=True,
            )
            return None
        return state

    async def _owned(self, interaction: discord.Interaction, state: TrackedMessage) -> bool:
        if interaction.user.id == state.owner_user_id:
            self.service.metrics.interactions.labels("owner_check", "allowed").inc()
            return True
        self.service.metrics.interactions.labels("owner_check", "denied").inc()
        await interaction.response.send_message(
            (
                "Das ist nicht deine Speiseplan-Ansicht. "
                "Nutze `/mensa`, um eine eigene bedienbare Ansicht zu erstellen."
            ),
            ephemeral=True,
        )
        return False

    async def _apply(
        self,
        interaction: discord.Interaction,
        state: TrackedMessage,
        *,
        force: bool = False,
    ) -> None:
        await interaction.response.defer()
        layout, state = await self.service.render(state, force=force)
        assert interaction.message is not None
        await interaction.message.edit(
            content=None, embeds=[], view=layout, allowed_mentions=discord.AllowedMentions.none()
        )
        await self.service.repository.save_message(state)

    @discord.ui.button(
        label="Zurück", style=discord.ButtonStyle.secondary, custom_id="mensa:previous"
    )
    async def previous(
        self, interaction: discord.Interaction, _: discord.ui.Button[MenuView]
    ) -> None:
        if (state := await self._state(interaction)) and await self._owned(interaction, state):
            await self._apply(
                interaction, state.with_date(shift_weekday(state.service_date, -1)), force=True
            )

    @discord.ui.button(label="Heute", style=discord.ButtonStyle.primary, custom_id="mensa:today")
    async def today(self, interaction: discord.Interaction, _: discord.ui.Button[MenuView]) -> None:
        if (state := await self._state(interaction)) and await self._owned(interaction, state):
            await self._apply(interaction, state.with_date(self.service.now().date()), force=True)

    @discord.ui.button(label="Weiter", style=discord.ButtonStyle.secondary, custom_id="mensa:next")
    async def next_day(
        self, interaction: discord.Interaction, _: discord.ui.Button[MenuView]
    ) -> None:
        if (state := await self._state(interaction)) and await self._owned(interaction, state):
            await self._apply(
                interaction, state.with_date(shift_weekday(state.service_date, 1)), force=True
            )
