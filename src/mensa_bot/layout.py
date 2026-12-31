"""Mobile menu overview and private, on-demand line details."""

from __future__ import annotations

import logging
import re
from datetime import date, datetime
from typing import TYPE_CHECKING, cast

import discord
from discord import ui

from mensa_ka.models import DailySnapshot, Line, Meal, NutritionData, Side

from .config import Settings
from .domain import FilterKind, TrackedMessage, closed_for_day, meal_matches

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
CATEGORIES = {"lines": "Details", "pizza": "[pizza]werk", "extra": "Mehr", "diet": "Vegan"}


def heading(name: str) -> str:
    return (
        name.replace("[pizza]werk Pizza 11-14 Uhr", "Pizza · 11–14 Uhr")
        .replace("[pizza]werk Salate / Vorspeisen", "Salate")
        .removeprefix("[pizza]werk ")
    )


def category(line: Line) -> str:
    if line.name.startswith(("Linie ", "Cafeteria")):
        return "lines"
    return "pizza" if "[pizza]werk" in line.name else "extra"


def price(meal: Meal | Side, settings: Settings) -> str:
    return f"{meal.price.euros_for(settings.price_group):.2f} €".replace(".", ",")


def label(meal: Meal | Side) -> str:
    return discord.utils.escape_markdown(" ".join(meal.name.split()).replace(" - ", " – "))


def nutrition_rows(data: NutritionData) -> list[str]:
    macros = (
        ("Eiweiß", data.protein_grams),
        ("Kohlenhydrate", data.carbohydrates_grams),
        ("Fett", data.fat_grams),
    )
    total = sum(grams for _, grams in macros)
    rows = [f"**Pro Portion** · {data.energy_kcal} kcal · {data.salt_grams} g Salz"]
    if total:
        rows.append("**Makros nach Gewicht**")
    for name, grams in macros:
        share = f" ({100 * grams / total:.0f} %)" if total else ""
        rows.append(f"{name} · {grams} g{share}")
    return rows


def dish(meal: Meal, settings: Settings, *, details: bool = False) -> str:
    name = label(meal)
    title, _, sides = name.partition(" mit ")
    if sides:
        sides = "mit " + sides
    elif name.startswith(("Pizza ", "Insalata")):
        title, _, sides = name.partition(" – ")
    rows = [f"**{price(meal, settings)}** · {title[:220]}"]
    if sides:
        rows.append(sides[:220])
    info = []
    if meal.ratings.ratings_count:
        score = f"{meal.ratings.average_rating:.1f}".replace(".", ",")
        info.append(f"{settings.emoji_rating} {score} ({meal.ratings.ratings_count})")
    if meal_matches(meal, (FilterKind.VEGAN,)):
        info.append("🌱 Vegan")
    elif meal_matches(meal, (FilterKind.VEGETARIAN,)):
        info.append("Vegetarisch")
    if info:
        rows.append("-# " + "  ·  ".join(info))
    if details:
        if meal.sides:
            rows.append("**Beilagen**")
            rows.extend(side_rows(meal, settings))
        n = meal.nutrition_data
        if n:
            rows.extend(nutrition_rows(n))
        env = meal.environment_info
        if env:
            rows.append(
                f"**Umwelt** · {env.co2_value_grams} g CO₂"
                f" · {env.water_value_millilitres / 1000:.1f} l Wasser"
            )
        codes = sorted({str(a) for item in (meal, *meal.sides) for a in item.allergens})
        if codes:
            rows.append("**Allergencodes inkl. Beilagen** · " + ", ".join(codes))
        if not n and not env and not codes:
            rows.append("-# Keine weiteren Angaben für dieses Gericht hinterlegt.")
    return "\n".join(rows)


def side_rows(meal: Meal, settings: Settings) -> list[str]:
    rows = []
    for side in sorted(meal.sides, key=lambda s: s.name.casefold()):
        cost = side.price.cents_for(settings.price_group)
        prefix = price(side, settings) if cost else "Inklusive"
        name = label(side)
        if not cost:
            name = name.removeprefix("zu jedem Gericht reichen wir ")
        rows.append(f"-# {prefix} · {name}")
    return rows


def add_dishes(
    view: ui.LayoutView,
    box: ui.Container,
    lines: list[Line],
    settings: Settings,
    *,
    reserve: int = 0,
    details: bool = False,
    credit_photos: bool = False,
):
    entries = [
        (line, m)
        for line in lines
        for m in line.meals
        if not m.name.casefold().startswith("geschlossen")
    ]
    if credit_photos:
        reserve += 1
    has_photo = False
    dishes = []
    for i, (line, meal) in enumerate(entries):
        text = dish(meal, settings, details=details)
        first = i == 0 or entries[i - 1][0] is not line
        if first and not details:
            text = f"**{heading(line.name)}**\n{text}"
        dishes.append(text)

    # Keep room for every main dish before adding optional side information.
    budget = 3600 - view.content_length() - sum(map(len, dishes))
    sides = [side_rows(meal, settings) for _, meal in entries] if not details else []
    for i, (line, meal) in enumerate(entries):
        text = dishes[i]
        first = i == 0 or entries[i - 1][0] is not line
        shared = i + 1 < len(entries) and entries[i + 1][0] is line
        if not details and sides[i] and not (shared and sides[i] == sides[i + 1]):
            extra = "\n" + "\n".join(sides[i])
            if len(extra) > budget:
                extra = f"\n-# {len(sides[i])} Beilagen unter Details"
            if len(extra) <= budget:
                text += extra
                budget -= len(extra)
        remaining = len(entries) - i
        spare = 40 - view.total_children_count - reserve - remaining
        if view.total_children_count + reserve >= 39 or view.content_length() + len(text) > 3600:
            box.add_item(ui.TextDisplay(f"-# Angezeigte Gerichte: {i}/{len(entries)}"))
            break
        if i and first and spare >= 3:
            box.add_item(ui.Separator())
            spare -= 1
        # The API attaches a generic photo even when the late offering is unknown.
        late_notice = meal.name.lstrip().casefold().startswith("spätausgabe")
        if meal.images and not late_notice and spare >= 2:
            has_photo = True
            box.add_item(
                ui.Section(
                    text,
                    accessory=ui.Thumbnail(
                        meal.images[0].url, description=meal.name[:210] + " · Foto via Mensa-KA"
                    ),
                )
            )
        else:
            box.add_item(ui.TextDisplay(text))
    if credit_photos and has_photo:
        box.add_item(
            ui.TextDisplay(
                "-# Danke an [Mensa-KA](https://github.com/kronos-et-al/MensaApp) für die Fotos!"
            )
        )
    if not entries:
        box.add_item(ui.TextDisplay("Keine passenden Gerichte für diese Auswahl."))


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
) -> ui.LayoutView:
    view = ui.LayoutView(timeout=None)
    day = snapshot.service_date
    delta = (day - now.date()).days
    prefix = {-1: "Gestern · ", 0: "Heute · ", 1: "Morgen · "}.get(delta, "")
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
    box = ui.Container(accent_color=settings.parse_color(color))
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
    lines = active_lines(canteen.lines)
    main = [line for line in lines if category(line) == "lines"]
    box.add_item(ui.Separator())
    add_dishes(
        view,
        box,
        main,
        settings,
        reserve=8 + (4 if state.owner_user_id else 0),
    )
    shut = [
        entry.name.removeprefix("Linie ").split(" ")[0]
        for entry in canteen.lines
        if entry.name.startswith("Linie ") and entry.meals and entry not in lines
    ]
    if shut:
        box.add_item(ui.TextDisplay("-# Geschlossen · Linie " + " und ".join(shut)))
    box.add_item(ui.Separator())
    stamp = snapshot.fetched_at.astimezone(now.tzinfo)
    box.add_item(
        ui.TextDisplay(f"-# {GROUPS[settings.price_group]} · Stand {stamp:%d.%m. %H:%M} Uhr")
    )
    buttons = [
        Explore(day, key)
        for key in CATEGORIES
        if key in ("diet", "lines") or any(category(entry) == key for entry in lines)
    ]
    if buttons:
        box.add_item(ui.ActionRow(*(cast(ui.Item[ui.LayoutView], button) for button in buttons)))
    return view


class LineDetails(ui.LayoutView):
    def __init__(
        self,
        lines: list[Line],
        settings: Settings,
        index: int = 0,
        *,
        group: str = "lines",
        diet: FilterKind = FilterKind.VEGAN,
    ):
        super().__init__(timeout=600)
        self.lines = lines
        box = ui.Container(accent_color=settings.parse_color(settings.embed_color_today))
        self.add_item(box)
        if group in ("pizza", "extra"):
            title = "[pizza]werk" if group == "pizza" else "Weitere Ausgaben"
            box.add_item(ui.TextDisplay(f"### {title}"))
            add_dishes(self, box, lines, settings, credit_photos=group == "extra")
            return
        if group == "diet":
            select = ui.Select(
                placeholder="Ernährungsweise wählen",
                options=[
                    discord.SelectOption(label=f.label, value=f.value, default=f == diet)
                    for f in FilterKind
                ],
            )

            async def choose(interaction: discord.Interaction):
                await interaction.response.edit_message(
                    view=LineDetails(
                        lines, settings, group="diet", diet=FilterKind(select.values[0])
                    )
                )

            select.callback = choose
            box.add_item(ui.ActionRow(select))
            box.add_item(
                ui.TextDisplay(
                    f"### {diet.label}\n-# Laut API inklusive Beilagen · Angaben ohne Gewähr"
                )
            )
            matches = [
                Line(line.id, line.name, tuple(m for m in line.meals if meal_matches(m, (diet,))))
                for line in lines
            ]
            add_dishes(self, box, matches, settings)
            return
        line = lines[index]
        if len(lines) > 1:
            picker = ui.Select(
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
                    view=LineDetails(lines, settings, int(picker.values[0]), group=group)
                )

            picker.callback = change
            box.add_item(ui.ActionRow(picker))
        box.add_item(ui.TextDisplay(f"### {heading(line.name)}"))
        add_dishes(self, box, [line], settings, details=True, credit_photos=True)


class Explore(
    ui.DynamicItem[ui.Button],
    template=r"menu:(?P<day>\d{4}-\d{2}-\d{2}):(?P<group>lines|pizza|extra|diet)",
):
    def __init__(self, day: date, group: str):
        self.day = day
        self.group = group
        super().__init__(
            ui.Button(
                label=CATEGORIES[group],
                emoji="🌱" if group == "diet" else None,
                custom_id=f"menu:{day}:{group}",
                style=discord.ButtonStyle.secondary,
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
            lines = (
                [
                    entry
                    for entry in active_lines(canteen.lines)
                    if self.group in ("lines", "diet") or category(entry) == self.group
                ]
                if canteen
                else []
            )
            if lines:
                await interaction.edit_original_response(
                    view=LineDetails(lines, service.settings, group=self.group),
                    allowed_mentions=discord.AllowedMentions.none(),
                )
                return
        except Exception as error:
            logger.exception("Could not load line details", extra={"event": "details.failed"})
            service.metrics.exceptions.labels("discord_details", type(error).__name__).inc()
        await interaction.edit_original_response(
            content="Für diese Auswahl sind keine Details verfügbar."
        )
