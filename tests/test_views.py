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


async def test_overview_shows_photo_and_private_details_include_nutrition():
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
    view = menu_layout(config, snapshot, state, datetime.now(UTC))
    payload = str(view.to_components())
    assert "3,00 €" in payload and "Testgericht" in payload
    assert "⭐" in payload and "https://" in payload
    assert "Vegan" in payload
    assert any(isinstance(i, discord.ui.DynamicItem) for i in view.walk_children())
    detail = LineDetails(list(snapshot.canteens[0].lines), config)
    assert "⭐" in str(detail.to_components())
    assert any(isinstance(i, discord.ui.Thumbnail) for i in detail.walk_children())


async def test_combined_pizza_and_salad_and_private_diet():
    from dataclasses import replace

    import discord

    from mensa_bot.layout import LineDetails, category
    from mensa_ka.models import FoodType, Line
    from tests.test_models import make_snapshot

    meal = make_snapshot().canteens[0].lines[0].meals[0]
    vegan = replace(meal, name="Salat", meal_type=FoodType.VEGAN, sides=())
    pork = replace(meal, name="Pizza Schinken", meal_type=FoodType.PORK)
    lines = [
        Line(meal.id, "[pizza]werk Pizza", (pork,)),
        Line(meal.id, "[pizza]werk Salate / Vorspeisen", (vegan,)),
    ]
    assert category(Line(meal.id, "Cafeteria 11-14 Uhr", (vegan,))) == "lines"
    pizza = LineDetails(lines, settings(), group="pizza")
    assert not any(isinstance(i, discord.ui.Select) for i in pizza.walk_children())
    assert all(m.name in str(pizza.to_components()) for m in (vegan, pork))
    diet = LineDetails(lines, settings(), group="diet")
    assert "Salat" in str(diet.to_components())
    assert "Pizza Schinken" not in str(diet.to_components())
    assert "Ohne Schwein" in str(diet.to_components())
    assert "Eiweiß" in str(LineDetails(lines, settings()).to_components())
