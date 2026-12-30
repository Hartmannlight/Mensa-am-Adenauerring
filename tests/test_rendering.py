from __future__ import annotations

import json
from datetime import date, datetime
from zoneinfo import ZoneInfo

from mensa_bot.config import Settings
from mensa_bot.domain import FilterKind, MessageKind, TrackedMessage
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


def test_filter_state_is_visible_and_extra_embed_is_optional() -> None:
    renderer = MenuRenderer(settings())
    state = TrackedMessage(
        message_id=1,
        channel_id=2,
        guild_id=1,
        kind=MessageKind.REQUESTED,
        service_date=date(2026, 6, 30),
        filters=(FilterKind.VEGAN,),
        show_extra=True,
    )
    layout = renderer.render(
        make_snapshot(),
        state,
        datetime(2026, 6, 30, 10, 0, tzinfo=ZoneInfo("Europe/Berlin")),
    )
    assert "Nur vegan" in json.dumps(layout.to_components(), ensure_ascii=False)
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
