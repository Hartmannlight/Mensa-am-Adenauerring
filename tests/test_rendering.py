from __future__ import annotations

import json
from datetime import date, datetime
from zoneinfo import ZoneInfo

from mensa_bot.config import Settings
from mensa_bot.domain import MessageKind, TrackedMessage
from mensa_bot.rendering import MenuRenderer
from tests.test_models import make_snapshot


def settings() -> Settings:
    return Settings(
        DISCORD_TOKEN="test",
        DISCORD_GUILD_ID=1,
        PUBLIC_CHANNEL_ID=2,
        DATABASE_URL="postgresql+asyncpg://user:pass@localhost/test",
        MENSA_CANTEEN_ID="10000000-0000-4000-8000-000000000001",
    )


def test_rendering_marks_closed_today_and_stays_within_limits() -> None:
    renderer = MenuRenderer(settings())
    state = TrackedMessage(
        message_id=1,
        channel_id=2,
        guild_id=1,
        kind=MessageKind.REQUESTED,
        service_date=date(2026, 6, 30),
        owner_user_id=42,
        owner_display_name="Test User",
    )
    layout = renderer.render(
        make_snapshot(),
        state,
        datetime(2026, 6, 30, 16, 0, tzinfo=ZoneInfo("Europe/Berlin")),
    )
    assert "Ausgabe für heute ist beendet" in json.dumps(layout.to_components(), ensure_ascii=False)
    assert layout.content_length() <= 4000
    assert layout.total_children_count <= 40


def test_closed_day_is_not_an_offer_with_price_and_rating():
    from dataclasses import replace

    snapshot = make_snapshot()
    canteen = snapshot.canteens[0]
    line = canteen.lines[0]
    meal = replace(line.meals[0], name="Geschlossen")
    canteen = replace(canteen, lines=(replace(line, meals=(meal,)),))
    snapshot = replace(snapshot, canteens=(canteen,))
    state = TrackedMessage(
        message_id=1,
        channel_id=2,
        guild_id=1,
        kind=MessageKind.REQUESTED,
        service_date=snapshot.service_date,
    )
    embed = MenuRenderer(settings()).render(
        snapshot, state, datetime(2026, 6, 30, 10, tzinfo=ZoneInfo("Europe/Berlin"))
    )
    payload = json.dumps(embed.to_components(), ensure_ascii=False)
    assert "geschlossen" in payload
    assert "€" not in payload and "⭐" not in payload


def test_only_visible_changes_trigger_a_refresh():
    from dataclasses import replace
    from datetime import timedelta

    renderer = MenuRenderer(settings())
    snapshot = make_snapshot()
    state = TrackedMessage(
        message_id=1,
        channel_id=2,
        guild_id=1,
        kind=MessageKind.PUBLIC,
        service_date=snapshot.service_date,
    )
    now = datetime(2026, 6, 30, 10, tzinfo=ZoneInfo("Europe/Berlin"))
    first = renderer.render(snapshot, state, now)
    later = replace(snapshot, fetched_at=snapshot.fetched_at + timedelta(minutes=15))
    refreshed = renderer.render(later, state, now)
    assert first.to_components() != refreshed.to_components()
    assert renderer.render_hash(first) == renderer.render_hash(refreshed)
    closed = renderer.render(later, state, now + timedelta(hours=6))
    assert renderer.render_hash(closed) != renderer.render_hash(first)
