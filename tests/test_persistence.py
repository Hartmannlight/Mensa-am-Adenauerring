from __future__ import annotations

import json
from copy import deepcopy
from datetime import UTC, date, datetime

from mensa_bot.domain import FilterKind, MessageKind, TrackedMessage
from mensa_bot.persistence import (
    Base,
    OfferingAllergenRow,
    OfferingRow,
    OfferingSideRow,
    Repository,
    SideAllergenRow,
    _state_values,
)
from mensa_ka.models import DailySnapshot
from tests.fixtures import SAMPLE_DATA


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


class RecordingSession:
    def __init__(self) -> None:
        self.operations: list[tuple[str, object]] = []

    async def execute(self, statement: object) -> None:
        self.operations.append(("execute", statement))

    def add(self, instance: object) -> None:
        self.operations.append(("add", instance))

    def add_all(self, instances: list[object]) -> None:
        self.operations.append(("add_all", instances))

    async def flush(self) -> None:
        self.operations.append(("flush", None))


async def test_snapshot_content_flushes_offerings_before_dependent_rows() -> None:
    data = deepcopy(SAMPLE_DATA)
    data["getCanteens"][0]["lines"][0]["meals"][0]["sides"][0]["allergens"] = ["WE"]
    snapshot = DailySnapshot.from_api_data(
        service_date=date(2026, 6, 30),
        fetched_at=datetime(2026, 6, 30, 10, tzinfo=UTC),
        data=data,
        raw_payload=json.dumps({"data": data}),
    )
    session = RecordingSession()
    repository = Repository.__new__(Repository)

    await repository._insert_snapshot_content(session, snapshot)

    offering_index = next(
        index
        for index, (operation, value) in enumerate(session.operations)
        if operation == "add" and isinstance(value, OfferingRow)
    )
    allergen_index = next(
        index
        for index, (operation, values) in enumerate(session.operations)
        if operation == "add_all"
        and any(isinstance(value, OfferingAllergenRow) for value in values)
    )
    flushes_between = [
        index
        for index, (operation, _) in enumerate(session.operations)
        if operation == "flush" and offering_index < index < allergen_index
    ]
    assert flushes_between

    side_index = next(
        index
        for index, (operation, values) in enumerate(session.operations)
        if operation == "add_all" and any(isinstance(value, OfferingSideRow) for value in values)
    )
    side_allergen_index = next(
        index
        for index, (operation, values) in enumerate(session.operations)
        if operation == "add_all" and any(isinstance(value, SideAllergenRow) for value in values)
    )
    side_flushes_between = [
        index
        for index, (operation, _) in enumerate(session.operations)
        if operation == "flush" and side_index < index < side_allergen_index
    ]
    assert side_flushes_between
