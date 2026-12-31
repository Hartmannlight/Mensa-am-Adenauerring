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
    assert "github.com/kronos-et-al/MensaApp" not in payload
    assert "⭐" in payload and "https://" in payload
    assert "Vegan" in payload
    assert any(isinstance(i, discord.ui.DynamicItem) for i in view.walk_children())
    detail = LineDetails(list(snapshot.canteens[0].lines), config)
    assert "⭐" in str(detail.to_components())
    assert "github.com/kronos-et-al/MensaApp" in str(detail.to_components())
    assert any(isinstance(i, discord.ui.Thumbnail) for i in detail.walk_children())


def test_dish_details_group_sides_and_show_macro_shares():
    from mensa_bot.layout import dish
    from tests.test_models import make_snapshot

    meal = make_snapshot().meals[0]
    details = dish(meal, settings(), details=True)
    assert "**Beilagen**\n-# Inklusive · Salat" in details
    assert "**Pro Portion** · 500 kcal · 1 g Salz" in details
    assert "**Makros nach Gewicht**" in details
    assert "Eiweiß · 20 g (22 %)" in details
    assert "Kohlenhydrate · 60 g (67 %)" in details
    assert "Fett · 10 g (11 %)" in details
    assert "Makros" not in dish(meal, settings())


def test_zero_macros_keep_grams_without_percentages():
    from dataclasses import replace

    from mensa_bot.layout import dish
    from tests.test_models import make_snapshot

    meal = make_snapshot().meals[0]
    data = replace(meal.nutrition_data, protein_grams=0, carbohydrates_grams=0, fat_grams=0)
    details = dish(replace(meal, nutrition_data=data, sides=()), settings(), details=True)
    assert "Eiweiß · 0 g" in details
    assert "%" not in details
    assert "**Beilagen**" not in details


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
    assert "github.com/kronos-et-al/MensaApp" not in str(pizza.to_components())
    assert not any(isinstance(i, discord.ui.Select) for i in pizza.walk_children())
    assert all(m.name in str(pizza.to_components()) for m in (vegan, pork))
    extra = LineDetails(lines, settings(), group="extra")
    assert not any(isinstance(i, discord.ui.Select) for i in extra.walk_children())
    assert all(m.name in str(extra.to_components()) for m in (vegan, pork))
    assert "github.com/kronos-et-al/MensaApp" in str(extra.to_components())
    diet = LineDetails(lines, settings(), group="diet")
    assert "github.com/kronos-et-al/MensaApp" not in str(diet.to_components())
    assert "Salat" in str(diet.to_components())
    assert "Pizza Schinken" not in str(diet.to_components())
    assert "Ohne Schwein" in str(diet.to_components())
    assert "Eiweiß" in str(LineDetails(lines, settings()).to_components())


async def test_shared_card_groups_prices_and_only_adds_navigation_for_requests():
    from dataclasses import replace
    from datetime import UTC, datetime
    from unittest.mock import Mock

    import discord

    from mensa_bot.domain import MessageKind, TrackedMessage
    from mensa_bot.layout import menu_layout
    from tests.test_models import make_snapshot

    snapshot = make_snapshot()
    canteen = snapshot.canteens[0]
    line = canteen.lines[0]
    line = replace(line, name="Linie 1 Gut & Günstig", meals=line.meals * 2)
    pizza = replace(line, name="[pizza]werk Pizza")
    extra = replace(line, name="Schnitzelbar")
    snapshot = replace(snapshot, canteens=(replace(canteen, lines=(line, pizza, extra)),))
    config = settings()
    state = TrackedMessage(
        message_id=1,
        guild_id=1,
        channel_id=2,
        kind=MessageKind.PUBLIC,
        service_date=snapshot.service_date,
    )
    view = menu_layout(config, snapshot, state, datetime.now(UTC))
    text = "\n".join(
        i.content for i in view.walk_children() if isinstance(i, discord.ui.TextDisplay)
    )
    assert text.count(line.name) == 1
    assert text.count("**3,00 €** · Testgericht") == 2
    buttons = view.to_components()[0]["components"][-1]["components"]
    assert [b["label"] for b in buttons] == ["Details", "[pizza]werk", "Mehr", "Vegan"]
    assert all(b["style"] == 2 for b in buttons)
    MenuView(Mock(settings=config)).add_controls(view)
    assert [b["label"] for b in view.to_components()[-1]["components"]] == [
        "Zurück",
        "Heute",
        "Weiter",
    ]


async def test_late_service_notice_does_not_show_an_unrelated_photo():
    from dataclasses import replace

    from mensa_bot.layout import LineDetails
    from tests.test_models import make_snapshot

    line = make_snapshot().canteens[0].lines[0]
    meal = replace(line.meals[0], name="Spätausgabe 14:00 bis 14:30 Info direkt an der Ausgabe")
    panel = LineDetails([replace(line, name="Buffet", meals=(meal,))], settings())
    payload = str(panel.to_components())
    assert "14:30" in payload
    assert meal.images[0].url not in payload
    assert "github.com/kronos-et-al/MensaApp" not in payload


async def test_shared_sides_keep_their_own_prices_and_are_listed_once_per_line():
    from dataclasses import replace
    from datetime import UTC, datetime

    from mensa_bot.domain import MessageKind, TrackedMessage
    from mensa_bot.layout import LineDetails, menu_layout
    from tests.test_models import make_snapshot

    snapshot = make_snapshot()
    canteen = snapshot.canteens[0]
    line = canteen.lines[0]
    meal = line.meals[0]
    salad = meal.sides[0]
    soup = replace(salad, name="Tagessuppe", price=replace(salad.price, student=55, guest=105))
    meal = replace(meal, sides=(salad, soup))
    line = replace(line, meals=(meal, replace(meal, name="Zweites Gericht")))
    snapshot = replace(snapshot, canteens=(replace(canteen, lines=(line,)),))
    state = TrackedMessage(
        message_id=1,
        guild_id=1,
        channel_id=2,
        kind=MessageKind.PUBLIC,
        service_date=snapshot.service_date,
    )
    config = settings()
    view = menu_layout(config, snapshot, state, datetime.now(UTC))
    text = str(view.to_components())
    assert text.count("0,55 € · Tagessuppe") == 1
    assert text.count("Inklusive · Salat") == 1
    config.price_group = "guest"
    assert "1,05 € · Tagessuppe" in str(LineDetails([line], config).to_components())
