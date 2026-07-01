from __future__ import annotations

from datetime import date

from mensa_bot.domain import FilterKind, meal_matches, shift_weekday
from tests.test_models import make_snapshot


def test_weekday_navigation_skips_weekend() -> None:
    assert shift_weekday(date(2026, 7, 3), 1) == date(2026, 7, 6)
    assert shift_weekday(date(2026, 7, 6), -1) == date(2026, 7, 3)


def test_filters_are_combined_with_and_and_include_sides() -> None:
    meal = make_snapshot().meals[0]
    assert meal_matches(meal, (FilterKind.VEGAN, FilterKind.NO_MILK))
    assert not meal_matches(meal, (FilterKind.VEGAN, FilterKind.NO_GLUTEN))
    assert not meal_matches(meal, (FilterKind.NO_PORK, FilterKind.NO_GLUTEN))
