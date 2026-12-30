"""Mobile menu overview and private, on-demand line details."""

from __future__ import annotations

import logging
import re
from datetime import date, datetime
from typing import TYPE_CHECKING, cast

import discord
from discord import ui

from mensa_ka.models import DailySnapshot, Line, Meal

from .config import Settings
from .domain import TrackedMessage, closed_for_day, filtered_canteen

if TYPE_CHECKING:
    from .bot import MensaBot

logger = logging.getLogger(__name__)
DAYS = ("Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag")
GROUPS = {
    "student": "Studierendenpreise",
    "guest": "Gästepreise",
    "employee": "Bedienstetenpreise",
    "pupil": "Schülerpreise",
}
CATEGORIES = {"lines": "Details", "pizza": "Pizza & Salat", "extra": "Mehr"}


def heading(name: str) -> str:
    return (
        name.replace("[pizza]werk Pizza 11-14 Uhr", "Pizza · 11–14 Uhr")
        .replace("[pizza]werk Salate / Vorspeisen", "Salate")
        .removeprefix("[pizza]werk ")
    )


def category(line: Line) -> str:
    if line.name.startswith("Linie "):
        return "lines"
    return "pizza" if "[pizza]werk" in line.name else "extra"


def price(meal: Meal, settings: Settings) -> str:
    return f"{meal.price.euros_for(settings.price_group):.2f} €".replace(".", ",")


def label(meal: Meal, short: bool = False) -> str:
    name = " ".join(meal.name.split())
    if short:
        name = name.removeprefix("Hausgemachte ")
        if " in " not in name:
            name = name.split(" mit ")[0]
        name = name.replace("Geflügel - ", "Geflügel-").replace(" - ", "-")
        if len(name) > 48:
            name = name[:45].rsplit(" ", 1)[0] + "…"
    return discord.utils.escape_markdown(name)


def active_lines(lines: tuple[Line, ...]) -> list[Line]:
    return [
        line
        for line in lines
        if line.meals and not all(m.name.casefold().startswith("geschlossen") for m in line.meals)
    ]


def menu_layout(
    settings: Settings,
    snapshot: DailySnapshot,
    state: TrackedMessage,
    now: datetime,
    *,
    design: str = "D",
    preview: bool = False,
) -> ui.LayoutView:
    view = ui.LayoutView(timeout=None)
    day = snapshot.service_date
    delta = (day - now.date()).days
    prefix = {-1: "Gestern · ", 0: "Heute · ", 1: "Morgen · "}.get(delta, "")
    if preview:
        title = "Nach Linie" if design == "D" else "Nach Preis"
        view.add_item(
            ui.TextDisplay(
                f"**{design}  ·  {title}**\n-# Mobilvorschau · Archiv vom {day:%d.%m.%Y}"
            )
        )
    if state.owner_user_id:
        view.add_item(ui.TextDisplay(f"Angefragt von <@{state.owner_user_id}>"))
    canteen = snapshot.find_canteen(settings.mensa_canteen_id)
    closed = canteen is not None and closed_for_day(canteen)
    ended = delta == 0 and now.time() >= settings.close_time
    color = settings.embed_color_today
    if delta:
        color = settings.embed_color_future if delta > 0 else settings.embed_color_past
    if ended or closed or not canteen:
        color = settings.embed_color_closed
    box = ui.Container(accent_color=settings.parse_color(color) if design == "D" else 0x6379C7)
    view.add_item(box)
    box.add_item(ui.TextDisplay(f"## {prefix}{DAYS[day.weekday()]}, {day:%d.%m.}"))
    if not canteen or closed:
        box.add_item(
            ui.TextDisplay(
                "Die Mensa ist an diesem Tag geschlossen."
                if closed
                else "Kein Speiseplan verfügbar."
            )
        )
        return view
    if ended:
        box.add_item(ui.TextDisplay("**Die Ausgabe für heute ist beendet.**"))
    if state.filters:
        box.add_item(
            ui.TextDisplay(
                "**Filter** · "
                + " · ".join(f.label for f in state.filters)
                + "\n-# Allergenangaben laut API, ohne Gewähr."
            )
        )
    lines = active_lines(filtered_canteen(canteen, state.filters).lines)
    main = [line for line in lines if category(line) == "lines"]
    box.add_item(ui.Separator())
    blocks = []
    if design == "D":
        for line in main:
            rows = [f"**{price(m, settings)}**  ·  {label(m)}" for m in line.meals]
            blocks.append(f"**{heading(line.name)}**\n" + "\n".join(rows))
    else:
        entries = sorted(
            ((m, line) for line in main for m in line.meals),
            key=lambda pair: pair[0].price.euros_for(settings.price_group),
        )
        for meal, line in entries:
            vegan = "  🌱" if meal.meal_type.value == "VEGAN" else ""
            number = line.name.removeprefix("Linie ").split(" ")[0]
            blocks.append(
                f"**{price(meal, settings)}**  ·  {label(meal, True)}{vegan}  ·  L{number}"
            )
    if state.show_extra:
        for line in lines:
            if category(line) != "lines":
                blocks.append(
                    f"**{heading(line.name)}**\n"
                    + "\n".join(f"**{price(m, settings)}** · {label(m)}" for m in line.meals)
                )
    if not blocks:
        blocks.append(
            "Keine passenden Gerichte auf den Hauptlinien."
            if lines
            else "Keine passenden Gerichte."
        )
    body = ""
    for block in blocks:
        if len(body) + len(block) > 2800:
            body += "\n\nWeitere Angebote über die Auswahl unten."
            break
        body += ("\n\n" if design == "D" else "\n") + block
    box.add_item(ui.TextDisplay(body.strip()))
    if not state.filters:
        shut = [
            entry.name.removeprefix("Linie ").split(" ")[0]
            for entry in canteen.lines
            if entry.name.startswith("Linie ") and entry.meals and entry not in lines
        ]
        if shut:
            box.add_item(ui.TextDisplay("-# Geschlossen · Linie " + " und ".join(shut)))
    box.add_item(ui.Separator())
    box.add_item(ui.TextDisplay(f"-# {GROUPS[settings.price_group]} · Stand {now:%H:%M} Uhr"))
    buttons = [
        Explore(day, key) for key in CATEGORIES if any(category(entry) == key for entry in lines)
    ]
    if buttons:
        box.add_item(ui.ActionRow(*(cast(ui.Item[ui.LayoutView], button) for button in buttons)))
    return view


class LineDetails(ui.LayoutView):
    def __init__(self, lines: list[Line], settings: Settings, index: int = 0):
        super().__init__(timeout=600)
        self.lines = lines
        self.settings = settings
        line = lines[index]
        box = ui.Container(accent_color=settings.parse_color(settings.embed_color_today))
        self.add_item(box)
        if len(lines) > 1:
            select = ui.Select(
                placeholder="Ausgabe auswählen",
                options=[
                    discord.SelectOption(
                        label=heading(entry.name)[:100], value=str(i), default=i == index
                    )
                    for i, entry in enumerate(lines[:25])
                ],
            )

            async def change(interaction: discord.Interaction):
                await interaction.response.edit_message(
                    view=LineDetails(lines, settings, int(select.values[0]))
                )

            select.callback = change
            box.add_item(ui.ActionRow(select))
        box.add_item(ui.TextDisplay(f"### {heading(line.name)}"))
        for meal in line.meals:
            if self.total_children_count > 32 or self.content_length() > 3200:
                box.add_item(ui.TextDisplay("-# Anzeige gekürzt."))
                break
            info = [price(meal, settings)]
            if meal.ratings.ratings_count:
                score = f"{meal.ratings.average_rating:.1f}".replace(".", ",")
                info.append(f"⭐ {score} ({meal.ratings.ratings_count})")
            if meal.nutrition_data:
                info.append(f"{meal.nutrition_data.energy_kcal} kcal")
            text = f"{label(meal)[:400]}\n**{'  ·  '.join(info)}**"
            box.add_item(ui.Separator())
            if meal.images:
                box.add_item(
                    ui.Section(
                        text,
                        accessory=ui.Thumbnail(meal.images[0].url, description=meal.name[:256]),
                    )
                )
            else:
                box.add_item(ui.TextDisplay(text))


class Explore(
    ui.DynamicItem[ui.Button],
    template=r"menu:(?P<day>\d{4}-\d{2}-\d{2}):(?P<group>lines|pizza|extra)",
):
    def __init__(self, day: date, group: str):
        self.day = day
        self.group = group
        super().__init__(
            ui.Button(
                label=CATEGORIES[group],
                custom_id=f"menu:{day}:{group}",
                style=discord.ButtonStyle.primary
                if group == "lines"
                else discord.ButtonStyle.secondary,
            )
        )

    @classmethod
    async def from_custom_id(
        cls, interaction: discord.Interaction, item: ui.Item, match: re.Match[str]
    ):
        return cls(date.fromisoformat(match["day"]), match["group"])

    async def callback(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer(ephemeral=True, thinking=True)
        service = cast("MensaBot", interaction.client).service
        logger.info(
            "Loading menu details", extra={"event": "details.requested", "group": self.group}
        )
        try:
            snapshot = await service.snapshot(self.day)
            canteen = snapshot.find_canteen(service.settings.mensa_canteen_id)
            if canteen and interaction.message:
                state = await service.repository.get_message(interaction.message.id)
                if state:
                    canteen = filtered_canteen(canteen, state.filters)
            lines = (
                [entry for entry in active_lines(canteen.lines) if category(entry) == self.group]
                if canteen
                else []
            )
            if lines:
                await interaction.edit_original_response(
                    view=LineDetails(lines, service.settings),
                    allowed_mentions=discord.AllowedMentions.none(),
                )
                return
        except Exception as error:
            logger.exception("Could not load line details", extra={"event": "details.failed"})
            service.metrics.exceptions.labels("discord_details", type(error).__name__).inc()
        await interaction.edit_original_response(
            content="Für diese Auswahl sind keine Details verfügbar."
        )
