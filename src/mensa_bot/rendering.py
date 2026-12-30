"""Discord menu and private detail rendering."""

from __future__ import annotations

import hashlib
import json
from datetime import date, datetime

import discord

from mensa_ka.models import Canteen, DailySnapshot, Line, Meal

from .config import Settings
from .domain import TrackedMessage
from .layout import menu_layout

MAX_FIELD_VALUE = 1_024


class MenuRenderer:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def render(
        self, snapshot: DailySnapshot, state: TrackedMessage, now: datetime
    ) -> discord.ui.LayoutView:
        return menu_layout(self.settings, snapshot, state, now)

    def render_hash(self, layout: discord.ui.LayoutView) -> str:
        encoded = json.dumps(layout.to_components(), ensure_ascii=False, sort_keys=True)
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

    @staticmethod
    def _nutrition_summary(meal: Meal) -> str:
        value = meal.nutrition_data
        assert value is not None
        return (
            f"**{meal.name}** — {value.energy_kcal} kcal · KH {value.carbohydrates_grams} g · "
            f"P {value.protein_grams} g · F {value.fat_grams} g"
        )


def _truncate(value: str, limit: int = MAX_FIELD_VALUE) -> str:
    if len(value) <= limit:
        return value
    return value[: limit - 2].rstrip() + " …"
