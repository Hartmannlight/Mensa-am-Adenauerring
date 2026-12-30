from __future__ import annotations

import httpx
import pytest

from mensa_bot.persistence import Repository
from mensa_bot.rendering import MenuRenderer
from mensa_bot.service import BotService
from mensa_bot.views import MenuView
from mensa_ka import AsyncMensaApiClient
from tests.test_rendering import settings


@pytest.mark.asyncio
async def test_main_view_is_persistent_and_has_stable_actions() -> None:
    config = settings()
    api = AsyncMensaApiClient(transport=httpx.MockTransport(lambda request: httpx.Response(500)))
    repository = Repository(config.database_url)
    try:
        view = MenuView(BotService(config, api, repository, MenuRenderer(config)))
        assert view.is_persistent()
        assert {item.custom_id for item in view.children} == {
            "mensa:previous",
            "mensa:today",
            "mensa:next",
            "mensa:more",
            "mensa:filter",
            "mensa:nutrition",
            "mensa:images",
        }
    finally:
        await api.close()
        await repository.close()


async def test_mobile_menu_keeps_photos_and_ratings_in_private_details():
    from datetime import UTC, datetime

    import discord

    from mensa_bot.domain import MessageKind, TrackedMessage
    from mensa_bot.layout import LineDetails, menu_layout
    from tests.test_models import make_snapshot

    snapshot = make_snapshot()
    config = settings()
    state = TrackedMessage(
        message_id=1,
        guild_id=1,
        channel_id=2,
        kind=MessageKind.PUBLIC,
        service_date=snapshot.service_date,
    )
    for design in ("D", "E"):
        view = menu_layout(config, snapshot, state, datetime.now(UTC), design=design)
        payload = str(view.to_components())
        assert "3,00 €" in payload and "Testgericht" in payload
        assert "⭐" not in payload and "https://" not in payload
        assert any(isinstance(i, discord.ui.DynamicItem) for i in view.walk_children())
    detail = LineDetails(list(snapshot.canteens[0].lines), config)
    assert "⭐" in str(detail.to_components())
    assert any(isinstance(i, discord.ui.Thumbnail) for i in detail.walk_children())
