"""Persistent and ephemeral Discord component views."""

from __future__ import annotations

import logging
from dataclasses import replace
from datetime import date
from typing import cast

import discord

from mensa_ka.models import Canteen, Meal

from .domain import FilterKind, TrackedMessage, filtered_canteen, shift_weekday
from .service import BotService, can_update

logger = logging.getLogger(__name__)


def panel(data: discord.Embed, controls: discord.ui.View) -> discord.ui.LayoutView:
    """Render a private detail panel with its own interaction scope."""
    layout = discord.ui.LayoutView(timeout=900)
    layout.interaction_check = controls.interaction_check
    box = discord.ui.Container(accent_color=data.color)
    layout.add_item(box)
    box.add_item(discord.ui.TextDisplay(f"### {data.title}\n{data.description}"))
    for field in data.fields:
        text = f"**{field.name}**\n{field.value}"
        if layout.content_length() + len(text) > 3700:
            box.add_item(discord.ui.TextDisplay("-# Weitere Angaben über die Linienauswahl."))
            break
        box.add_item(discord.ui.TextDisplay(text))
    if data.image.url:
        box.add_item(discord.ui.MediaGallery(discord.MediaGalleryItem(data.image.url)))
    buttons = discord.ui.ActionRow()
    for item in controls.children:
        if isinstance(item, discord.ui.Select):
            layout.add_item(
                discord.ui.ActionRow(cast(discord.ui.Item[discord.ui.LayoutView], item))
            )
        elif isinstance(item, discord.ui.Button):
            buttons.add_item(item)
    if buttons.children:
        layout.add_item(buttons)
    return layout


def notice(text: str) -> discord.ui.LayoutView:
    layout = discord.ui.LayoutView()
    layout.add_item(discord.ui.TextDisplay(text))
    return layout


class MenuView(discord.ui.View):
    """Stateless persistent view; message-specific state is loaded from PostgreSQL."""

    def __init__(self, service: BotService) -> None:
        super().__init__(timeout=None)
        self.service = service
        emojis = {
            "mensa:previous": service.settings.emoji_previous,
            "mensa:today": service.settings.emoji_today,
            "mensa:next": service.settings.emoji_next,
            "mensa:more": service.settings.emoji_more,
            "mensa:filter": service.settings.emoji_filter,
            "mensa:nutrition": service.settings.emoji_nutrition,
            "mensa:images": service.settings.emoji_images,
        }
        for child in self.children:
            if isinstance(child, discord.ui.Button) and child.custom_id in emojis:
                child.emoji = emojis[child.custom_id]

    def add_controls(self, layout: discord.ui.LayoutView, state: TrackedMessage) -> None:
        rows = [discord.ui.ActionRow() for _ in range(2)]
        for item in self.children:
            if not isinstance(item, discord.ui.Button):
                continue
            label = item.label
            if item.custom_id == "mensa:more":
                label = "Weniger" if state.show_extra else "Alle"
            if item.custom_id == "mensa:nutrition":
                label = "Werte"
            button = discord.ui.Button(
                label=label, emoji=item.emoji, style=item.style, custom_id=item.custom_id
            )
            button.callback = item.callback
            rows[item.row or 0].add_item(button)
        for row in rows:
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

    @discord.ui.button(
        label="Weitere Linien",
        style=discord.ButtonStyle.secondary,
        custom_id="mensa:more",
        row=1,
    )
    async def more(self, interaction: discord.Interaction, _: discord.ui.Button[MenuView]) -> None:
        if (state := await self._state(interaction)) and await self._owned(interaction, state):
            await self._apply(interaction, replace(state, show_extra=not state.show_extra))

    @discord.ui.button(
        label="Filter",
        style=discord.ButtonStyle.secondary,
        custom_id="mensa:filter",
        row=1,
    )
    async def filters(
        self, interaction: discord.Interaction, _: discord.ui.Button[MenuView]
    ) -> None:
        if not (state := await self._state(interaction)) or not await self._owned(
            interaction, state
        ):
            return
        assert interaction.message is not None
        view = FilterView(self.service, state, interaction.message, interaction.user.id)
        await interaction.response.send_message(view=panel(view.embed(), view), ephemeral=True)

    @discord.ui.button(
        label="Nährwerte & Umwelt",
        style=discord.ButtonStyle.secondary,
        custom_id="mensa:nutrition",
        row=1,
    )
    async def nutrition(
        self, interaction: discord.Interaction, _: discord.ui.Button[MenuView]
    ) -> None:
        if not (state := await self._state(interaction)):
            return
        await interaction.response.defer(ephemeral=True, thinking=True)
        snapshot = await self.service.snapshot(state.service_date)
        canteen = snapshot.find_canteen(self.service.settings.mensa_canteen_id)
        if canteen is None:
            await interaction.followup.send("Keine Daten verfügbar.", ephemeral=True)
            return
        canteen = filtered_canteen(canteen, state.filters)
        view = NutritionView(self.service, canteen, state.service_date, interaction.user.id)
        await interaction.edit_original_response(
            view=panel(self.service.renderer.nutrition_overview(canteen, state.service_date), view)
        )

    @discord.ui.button(
        label="Bilder",
        style=discord.ButtonStyle.secondary,
        custom_id="mensa:images",
        row=1,
    )
    async def images(
        self, interaction: discord.Interaction, _: discord.ui.Button[MenuView]
    ) -> None:
        if not (state := await self._state(interaction)):
            return
        await interaction.response.defer(ephemeral=True, thinking=True)
        snapshot = await self.service.snapshot(state.service_date)
        canteen = snapshot.find_canteen(self.service.settings.mensa_canteen_id)
        meals = (
            [
                meal
                for line in filtered_canteen(canteen, state.filters).lines
                for meal in line.meals
                if meal.images
            ]
            if canteen
            else []
        )
        if not meals:
            await interaction.followup.send(
                "Für diese Ansicht sind keine Bilder vorhanden.", ephemeral=True
            )
            return
        view = ImageGalleryView(self.service, tuple(meals[:25]), interaction.user.id)
        await interaction.edit_original_response(view=panel(view.current_embed(), view))


class FilterSelect(discord.ui.Select["FilterView"]):
    def __init__(self, parent: FilterView, slot: int, options: list[discord.SelectOption]) -> None:
        super().__init__(
            placeholder=f"Filter {slot + 1} auswählen",
            min_values=1,
            max_values=1,
            options=options,
            row=slot,
        )
        self.parent_view = parent
        self.slot = slot

    async def callback(self, interaction: discord.Interaction) -> None:
        await self.parent_view.select_filter(interaction, self.slot, FilterKind(self.values[0]))


class FilterView(discord.ui.View):
    def __init__(
        self,
        service: BotService,
        state: TrackedMessage,
        source_message: discord.Message,
        user_id: int,
    ) -> None:
        super().__init__(timeout=900)
        self.service = service
        self.state = state
        self.source_message = source_message
        self.user_id = user_id
        self._build()

    def _build(self) -> None:
        self.clear_items()
        slot_count = min(3, len(self.state.filters) + 1)
        for slot in range(slot_count):
            options = self._options(slot)
            if options:
                self.add_item(FilterSelect(self, slot, options))
        clear = discord.ui.Button(
            label="Alle Filter entfernen", style=discord.ButtonStyle.danger, row=3
        )
        clear.callback = self.clear_filters
        self.add_item(clear)

    def _options(self, slot: int) -> list[discord.SelectOption]:
        selected_elsewhere = {
            value for index, value in enumerate(self.state.filters) if index != slot
        }
        options: list[discord.SelectOption] = []
        for value in FilterKind:
            if value in selected_elsewhere:
                continue
            if value in {
                FilterKind.VEGAN,
                FilterKind.VEGETARIAN,
            } and selected_elsewhere.intersection({FilterKind.VEGAN, FilterKind.VEGETARIAN}):
                continue
            options.append(
                discord.SelectOption(
                    label=value.label,
                    value=value.value,
                    description=value.description,
                    default=slot < len(self.state.filters) and self.state.filters[slot] is value,
                )
            )
        return options

    def embed(self) -> discord.Embed:
        selected = (
            "\n".join(
                f"{index + 1}. {value.label}" for index, value in enumerate(self.state.filters)
            )
            or "Noch kein Filter gewählt."
        )
        return discord.Embed(
            title="Speiseplan filtern",
            description=(
                f"{selected}\n\nBis zu drei Filter werden mit **UND** verknüpft.\n"
                "*Allergenangaben stammen aus der API und sind keine medizinische Garantie.*"
            ),
            color=self.service.settings.parse_color(self.service.settings.embed_color_future),
        )

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        return interaction.user.id == self.user_id

    async def select_filter(
        self, interaction: discord.Interaction, slot: int, value: FilterKind
    ) -> None:
        filters = list(self.state.filters)
        if slot < len(filters):
            filters[slot] = value
            filters = filters[: slot + 1]
        else:
            filters.append(value)
        await self._set_filters(interaction, tuple(filters))

    async def clear_filters(self, interaction: discord.Interaction) -> None:
        await self._set_filters(interaction, ())

    async def _set_filters(
        self, interaction: discord.Interaction, filters: tuple[FilterKind, ...]
    ) -> None:
        await interaction.response.defer()
        if not can_update(interaction.channel, self.service.settings.discord_guild_id):
            await interaction.edit_original_response(view=notice("Kanalrechte fehlen."))
            return
        current = await self.service.repository.get_message(self.state.message_id)
        if not current or not current.active or current.owner_user_id != interaction.user.id:
            await interaction.edit_original_response(view=notice("Ansicht abgelaufen."))
            return
        layout, self.state = await self.service.render(replace(current, filters=filters))
        await self.source_message.edit(
            content=None, embeds=[], view=layout, allowed_mentions=discord.AllowedMentions.none()
        )
        await self.service.repository.save_message(self.state)
        self._build()
        await interaction.edit_original_response(view=panel(self.embed(), self))


class LineSelect(discord.ui.Select["NutritionView"]):
    def __init__(self, parent: NutritionView) -> None:
        options = [
            discord.SelectOption(label=line.name[:100], value=str(line.id))
            for line in parent.canteen.lines
            if any(meal.nutrition_data or meal.environment_info for meal in line.meals)
        ][:25]
        super().__init__(
            placeholder="Linie für Details auswählen",
            min_values=1,
            max_values=1,
            options=options,
        )
        self.parent_view = parent

    async def callback(self, interaction: discord.Interaction) -> None:
        line = next(
            line for line in self.parent_view.canteen.lines if str(line.id) == self.values[0]
        )
        self.parent_view.detail = True
        self.parent_view._build()
        await interaction.response.edit_message(
            view=panel(
                self.parent_view.service.renderer.nutrition_detail(
                    line, self.parent_view.service_date
                ),
                self.parent_view,
            ),
        )


class NutritionView(discord.ui.View):
    def __init__(
        self, service: BotService, canteen: Canteen, service_date: date, user_id: int
    ) -> None:
        super().__init__(timeout=900)
        self.service = service
        self.canteen = canteen
        self.service_date = service_date
        self.user_id = user_id
        self.detail = False
        self._build()

    def _build(self) -> None:
        self.clear_items()
        selectable = any(
            meal.nutrition_data or meal.environment_info
            for line in self.canteen.lines
            for meal in line.meals
        )
        if selectable:
            self.add_item(LineSelect(self))
        if self.detail:
            back = discord.ui.Button(label="Zur Übersicht", style=discord.ButtonStyle.secondary)
            back.callback = self.back
            self.add_item(back)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        return interaction.user.id == self.user_id

    async def back(self, interaction: discord.Interaction) -> None:
        self.detail = False
        self._build()
        await interaction.response.edit_message(
            view=panel(
                self.service.renderer.nutrition_overview(self.canteen, self.service_date), self
            ),
        )


class MealSelect(discord.ui.Select["ImageGalleryView"]):
    def __init__(self, parent: ImageGalleryView) -> None:
        super().__init__(
            placeholder="Gericht auswählen",
            options=[
                discord.SelectOption(
                    label=meal.name[:100],
                    value=str(index),
                    description=f"{len(meal.images)} Bild(er)",
                    default=index == parent.meal_index,
                )
                for index, meal in enumerate(parent.meals)
            ],
        )
        self.parent_view = parent

    async def callback(self, interaction: discord.Interaction) -> None:
        self.parent_view.meal_index = int(self.values[0])
        self.parent_view.image_index = 0
        self.parent_view._build()
        await interaction.response.edit_message(
            view=panel(self.parent_view.current_embed(), self.parent_view)
        )


class ImageGalleryView(discord.ui.View):
    def __init__(self, service: BotService, meals: tuple[Meal, ...], user_id: int) -> None:
        super().__init__(timeout=900)
        self.service = service
        self.meals = meals
        self.user_id = user_id
        self.meal_index = 0
        self.image_index = 0
        self._build()

    @property
    def meal(self) -> Meal:
        return self.meals[self.meal_index]

    def current_embed(self) -> discord.Embed:
        return self.service.renderer.image_embed(self.meal, self.image_index)

    def _build(self) -> None:
        self.clear_items()
        self.add_item(MealSelect(self))
        previous = discord.ui.Button(label="Vorheriges Bild", style=discord.ButtonStyle.secondary)
        previous.disabled = len(self.meal.images) < 2
        previous.callback = self.previous
        next_image = discord.ui.Button(label="Nächstes Bild", style=discord.ButtonStyle.secondary)
        next_image.disabled = len(self.meal.images) < 2
        next_image.callback = self.next_image
        self.add_item(previous)
        self.add_item(next_image)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        return interaction.user.id == self.user_id

    async def previous(self, interaction: discord.Interaction) -> None:
        self.image_index = (self.image_index - 1) % len(self.meal.images)
        await interaction.response.edit_message(view=panel(self.current_embed(), self))

    async def next_image(self, interaction: discord.Interaction) -> None:
        self.image_index = (self.image_index + 1) % len(self.meal.images)
        await interaction.response.edit_message(view=panel(self.current_embed(), self))
