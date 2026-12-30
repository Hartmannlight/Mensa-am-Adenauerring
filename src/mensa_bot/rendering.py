"""Discord embed rendering with strict size budgets."""

from __future__ import annotations

import hashlib
import json
from datetime import date, datetime, timedelta

import discord

from mensa_ka.models import Canteen, DailySnapshot, Line, Meal

from .config import Settings
from .domain import TrackedMessage, closed_for_day, filtered_canteen, split_lines

WEEKDAYS = ("Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag")
MAX_MESSAGE_EMBED_CHARS = 5_800
MAX_FIELD_VALUE = 1_024


class MenuRenderer:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def render(
        self,
        snapshot: DailySnapshot,
        state: TrackedMessage,
        now: datetime,
    ) -> list[discord.Embed]:
        canteen = snapshot.find_canteen(self.settings.mensa_canteen_id)
        if canteen is None:
            return [self._missing_canteen(snapshot.service_date, state, now)]
        if closed_for_day(canteen):
            embed = self._base_embed(canteen.name, snapshot.service_date, state, now)
            embed.description = "**Die Mensa ist an diesem Tag geschlossen.**"
            embed.color = self.settings.parse_color(self.settings.embed_color_closed)
            return [embed]
        canteen = filtered_canteen(canteen, state.filters)
        standard, extra = split_lines(canteen, self.settings.standard_line_ids)
        main = self._base_embed(canteen.name, snapshot.service_date, state, now)
        self._add_lines(main, standard, budget=3_900)
        embeds = [main]
        if state.show_extra:
            expanded = discord.Embed(
                title="Weitere Linien",
                color=main.color,
                description="Spezialtheken und zusätzliche Ausgaben.",
            )
            self._add_lines(expanded, extra, budget=1_500)
            embeds.append(expanded)
        self._enforce_total_budget(embeds)
        return embeds

    def render_hash(self, embeds: list[discord.Embed]) -> str:
        encoded = json.dumps(
            [embed.to_dict() for embed in embeds],
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )
        return hashlib.sha256(encoded.encode()).hexdigest()

    def nutrition_overview(self, canteen: Canteen, service_date: date) -> discord.Embed:
        embed = discord.Embed(
            title=f"Nährwerte & Umwelt · {service_date:%d.%m.%Y}",
            description=(
                "Kurzfassung je Linie. Wähle unten eine Linie für alle Details.\n"
                "*Angaben laut API; fehlende Werte werden ausgelassen.*"
            ),
            color=self.settings.parse_color(self.settings.embed_color_future),
        )
        for line in canteen.lines[:25]:
            rows = [self._nutrition_summary(meal) for meal in line.meals if meal.nutrition_data]
            if rows:
                embed.add_field(
                    name=line.name[:256], value=_truncate("\n".join(rows)), inline=False
                )
        if not embed.fields:
            embed.description = (
                f"{embed.description or ''}\n\nFür diesen Tag liegen keine Nährwerte vor."
            )
        return embed

    def nutrition_detail(self, line: Line, service_date: date) -> discord.Embed:
        embed = discord.Embed(
            title=f"{line.name} · {service_date:%d.%m.%Y}",
            description="Nährwerte pro Portion sowie Umweltangaben laut API.",
            color=self.settings.parse_color(self.settings.embed_color_future),
        )
        for meal in line.meals[:25]:
            nutrition = meal.nutrition_data
            environment = meal.environment_info
            rows: list[str] = []
            if nutrition:
                rows.extend(
                    (
                        f"{nutrition.energy_kcal} kcal · Protein {nutrition.protein_grams} g",
                        f"Kohlenhydrate {nutrition.carbohydrates_grams} g · "
                        f"Zucker {nutrition.sugar_grams} g",
                        f"Fett {nutrition.fat_grams} g · "
                        f"gesättigt {nutrition.saturated_fat_grams} g",
                        f"Salz {nutrition.salt_grams} g",
                    )
                )
            if environment:
                rows.extend(
                    (
                        f"CO₂ {environment.co2_value_grams} g · Wasser "
                        f"{environment.water_value_millilitres / 1000:.1f} l",
                        f"Umwelt {environment.average_rating}/{environment.max_rating} · "
                        f"Tierwohl {environment.animal_welfare_rating}/{environment.max_rating} · "
                        f"Regenwald {environment.rainforest_rating}/{environment.max_rating}",
                    )
                )
            if rows:
                embed.add_field(
                    name=meal.name[:256], value=_truncate("\n".join(rows)), inline=False
                )
        if not embed.fields:
            embed.description = (
                f"{embed.description or ''}\n\nFür diese Linie liegen keine Detaildaten vor."
            )
        return embed

    def image_embed(self, meal: Meal, image_index: int) -> discord.Embed:
        image = meal.images[image_index]
        embed = discord.Embed(
            title=meal.name[:256],
            description=(
                f"Bild {image_index + 1}/{len(meal.images)} · "
                f"{image.upvotes} positiv · {image.downvotes} negativ"
            ),
            color=self.settings.parse_color(self.settings.embed_color_future),
        )
        embed.set_image(url=image.url)
        return embed

    def _base_embed(
        self,
        canteen_name: str,
        service_date: date,
        state: TrackedMessage,
        now: datetime,
    ) -> discord.Embed:
        today = now.date()
        relative = _relative_label(service_date, today)
        closed = (
            service_date == today and now.timetz().replace(tzinfo=None) >= self.settings.close_time
        )
        if service_date < today:
            description = "**Vergangenes Angebot.** Diese Gerichte werden nicht mehr ausgegeben."
            color = self.settings.embed_color_past
        elif closed:
            description = (
                "**Die Ausgabe für heute ist beendet.** "
                "Mit dem rechten Pfeil kannst du den nächsten Werktag ansehen."
            )
            color = self.settings.embed_color_closed
        elif service_date == today:
            description = f"**Heute · Ausgabe bis {self.settings.close_time:%H:%M} Uhr.**"
            color = self.settings.embed_color_today
        else:
            description = "Zukünftiger Speiseplan. Änderungen durch die Mensa sind möglich."
            color = self.settings.embed_color_future
        if state.filters:
            labels = ", ".join(value.label for value in state.filters)
            description += f"\nFilter: **{labels}**"
            description += (
                "\n*Allergenfilter gelten laut API-Kennzeichnung, nicht als medizinische Garantie.*"
            )
        embed = discord.Embed(
            title=f"{canteen_name} · {relative}",
            description=description,
            color=self.settings.parse_color(color),
        )
        embed.set_footer(text=f"Stand {now:%d.%m. %H:%M}")
        return embed

    def _add_lines(self, embed: discord.Embed, lines: tuple[Line, ...], *, budget: int) -> None:
        used = len(embed)
        found = False
        for line in lines:
            if not line.meals:
                continue
            value = "\n".join(self._meal_row(meal) for meal in line.meals)
            value = _truncate(value)
            cost = len(line.name) + len(value)
            if len(embed.fields) >= 25 or used + cost > budget:
                embed.add_field(
                    name="Weitere Gerichte",
                    value="Die Anzeige wurde wegen des Discord-Zeichenlimits gekürzt.",
                    inline=False,
                )
                break
            embed.add_field(name=line.name[:256], value=value, inline=False)
            used += cost
            found = True
        if not found:
            embed.add_field(
                name="Kein Angebot veröffentlicht",
                value="Für diese Ansicht sind keine passenden Gerichte vorhanden.",
                inline=False,
            )

    def _meal_row(self, meal: Meal) -> str:
        if meal.name.strip().casefold() == "geschlossen":
            return "Geschlossen"
        price = meal.price.euros_for(self.settings.price_group)
        rating = (
            f"{self.settings.emoji_rating} {meal.ratings.average_rating:.1f} "
            f"({meal.ratings.ratings_count})"
            if meal.ratings.ratings_count
            else f"{self.settings.emoji_rating} –"
        )
        price_text = f"{price:.2f}".replace(".", ",")
        return f"**{meal.name}** — {price_text} € · {rating}"

    @staticmethod
    def _nutrition_summary(meal: Meal) -> str:
        value = meal.nutrition_data
        assert value is not None
        return (
            f"**{meal.name}** — {value.energy_kcal} kcal · KH {value.carbohydrates_grams} g · "
            f"P {value.protein_grams} g · F {value.fat_grams} g"
        )

    def _missing_canteen(
        self, service_date: date, state: TrackedMessage, now: datetime
    ) -> discord.Embed:
        embed = discord.Embed(
            title=f"Mensa am Adenauerring · {_relative_label(service_date, now.date())}",
            description="Die konfigurierte Mensa ist in der API-Antwort nicht enthalten.",
            color=self.settings.parse_color(self.settings.embed_color_closed),
        )
        return embed

    @staticmethod
    def _enforce_total_budget(embeds: list[discord.Embed]) -> None:
        while sum(len(embed) for embed in embeds) > MAX_MESSAGE_EMBED_CHARS and len(embeds) > 1:
            embeds.pop()


def _relative_label(value: date, today: date) -> str:
    if value == today:
        return f"HEUTE · {WEEKDAYS[value.weekday()]}, {value:%d.%m.%Y}"
    if value == today - timedelta(days=1):
        return f"GESTERN · {WEEKDAYS[value.weekday()]}, {value:%d.%m.%Y}"
    if value == today + timedelta(days=1):
        return f"MORGEN · {WEEKDAYS[value.weekday()]}, {value:%d.%m.%Y}"
    return f"{WEEKDAYS[value.weekday()]}, {value:%d.%m.%Y}"


def _truncate(value: str, limit: int = MAX_FIELD_VALUE) -> str:
    if len(value) <= limit:
        return value
    return value[: limit - 2].rstrip() + " …"
