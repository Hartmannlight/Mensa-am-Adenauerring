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
