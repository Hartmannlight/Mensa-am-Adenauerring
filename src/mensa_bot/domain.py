"""Framework-independent menu state, filtering, and date rules."""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime, timedelta
from enum import StrEnum

from mensa_ka.models import Allergen, Canteen, FoodType, Meal


class MessageKind(StrEnum):
    REQUESTED = "requested"
    PUBLIC = "public"


class FilterKind(StrEnum):
    VEGAN = "vegan"
    VEGETARIAN = "vegetarian"
    NO_MILK = "no_milk"
    NO_PORK = "no_pork"
    NO_BEEF = "no_beef"
    NO_FISH = "no_fish"
    NO_EGG = "no_egg"
    NO_GLUTEN = "no_gluten"

    @property
    def label(self) -> str:
        return {
            self.VEGAN: "Nur vegan",
            self.VEGETARIAN: "Vegetarisch (inkl. vegan)",
            self.NO_MILK: "Ohne Milchkennzeichnung",
            self.NO_PORK: "Ohne Schwein",
            self.NO_BEEF: "Ohne Rind",
            self.NO_FISH: "Ohne Fisch",
            self.NO_EGG: "Ohne Ei",
            self.NO_GLUTEN: "Ohne Glutenkennzeichnung",
        }[self]


@dataclass(frozen=True, slots=True)
class TrackedMessage:
    message_id: int
    channel_id: int
    guild_id: int
    kind: MessageKind
    service_date: date
    owner_user_id: int | None = None
    owner_display_name: str | None = None
    render_hash: str | None = None
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    expires_at: datetime | None = None
    active: bool = True

    def with_date(self, value: date) -> TrackedMessage:
        return replace(self, service_date=value)


def shift_weekday(value: date, offset: int) -> date:
    if offset == 0:
        return value
    direction = 1 if offset > 0 else -1
    result = value
    remaining = abs(offset)
    while remaining:
        result += timedelta(days=direction)
        if result.weekday() < 5:
            remaining -= 1
    return result


def next_weekdays(start: date, count: int) -> tuple[date, ...]:
    values = [start]
    cursor = start
    while len(values) <= count:
        cursor = shift_weekday(cursor, 1)
        values.append(cursor)
    return tuple(values)


def closed_for_day(canteen: Canteen) -> bool:
    meals = [meal for line in canteen.lines for meal in line.meals]
    return bool(meals) and all(meal.name.strip().casefold() == "geschlossen" for meal in meals)


def meal_matches(meal: Meal, filters: tuple[FilterKind, ...]) -> bool:
    types = meal.food_types
    for selected in filters:
        if selected is FilterKind.VEGAN and types != {FoodType.VEGAN}:
            return False
        if selected is FilterKind.VEGETARIAN and not types.issubset(
            {FoodType.VEGAN, FoodType.VEGETARIAN}
        ):
            return False
        if selected is FilterKind.NO_MILK and meal.has_allergen(Allergen.ML):
            return False
        if selected is FilterKind.NO_EGG and meal.has_allergen(Allergen.EI):
            return False
        if selected is FilterKind.NO_GLUTEN and meal.has_allergen(
            Allergen.DI, Allergen.GE, Allergen.HF, Allergen.KA, Allergen.RO, Allergen.WE
        ):
            return False
        if selected is FilterKind.NO_PORK and types.intersection({FoodType.PORK, FoodType.PORK_AW}):
            return False
        if selected is FilterKind.NO_BEEF and types.intersection({FoodType.BEEF, FoodType.BEEF_AW}):
            return False
        if selected is FilterKind.NO_FISH and (
            FoodType.FISH in types or meal.has_allergen(Allergen.FI)
        ):
            return False
    return True
