from __future__ import annotations

import json
from datetime import UTC, date, datetime

from mensa_ka.models import Allergen, DailySnapshot, FoodType
from tests.fixtures import SAMPLE_DATA


def make_snapshot() -> DailySnapshot:
    payload = {"data": SAMPLE_DATA}
    return DailySnapshot.from_api_data(
        service_date=date(2026, 6, 30),
        fetched_at=datetime(2026, 6, 30, 10, tzinfo=UTC),
        data=SAMPLE_DATA,
        raw_payload=json.dumps(payload),
    )


def test_parses_complete_nested_response() -> None:
    snapshot = make_snapshot()
    meal = snapshot.meals[0]
    assert snapshot.api_version == "1.5.0"
    assert meal.meal_type is FoodType.VEGAN
    assert meal.price.student == 300
    assert meal.price.euros_for() == 3
    assert meal.environment_info is not None
    assert meal.environment_info.co2_value_grams == 100
    assert meal.has_allergen(Allergen.WE)


def test_open_enums_preserve_future_values() -> None:
    assert FoodType("LAB_GROWN").value == "LAB_GROWN"
    assert Allergen("NEW_ALLERGEN").value == "NEW_ALLERGEN"


def test_content_hash_ignores_auth_diagnostics() -> None:
    first = make_snapshot()
    changed = json.loads(first.raw_payload)
    changed["data"]["getMyAuth"]["authError"] = "different"
    second = DailySnapshot.from_api_data(
        service_date=first.service_date,
        fetched_at=first.fetched_at,
        data=changed["data"],
        raw_payload=json.dumps(changed),
    )
    assert first.content_hash == second.content_hash
