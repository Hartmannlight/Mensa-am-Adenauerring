from __future__ import annotations

from datetime import UTC, date, datetime

from mensa_bot.domain import FilterKind, MessageKind, TrackedMessage
from mensa_bot.persistence import Base, _state_values


def test_schema_contains_snapshots_normalized_data_and_messages() -> None:
    assert {
        "snapshots",
        "canteens",
        "lines",
        "meals",
        "offerings",
        "offering_allergens",
        "offering_additives",
        "offering_images",
        "offering_sides",
        "side_allergens",
        "side_additives",
        "tracked_messages",
    }.issubset(Base.metadata.tables)


def test_message_state_serialization() -> None:
    state = TrackedMessage(
        message_id=1,
        channel_id=2,
        guild_id=3,
        kind=MessageKind.REQUESTED,
        service_date=date(2026, 6, 30),
        owner_user_id=4,
        filters=(FilterKind.VEGAN, FilterKind.NO_MILK),
        created_at=datetime(2026, 6, 30, tzinfo=UTC),
    )
    values = _state_values(state)
    assert values["kind"] == "requested"
    assert values["filters"] == ["vegan", "no_milk"]
