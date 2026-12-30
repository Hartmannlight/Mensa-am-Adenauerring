from unittest.mock import AsyncMock, Mock

import discord
import pytest
from pydantic import ValidationError

from mensa_bot.bot import MensaBot
from mensa_bot.config import Settings
from mensa_bot.scheduler import Scheduler
from tests.test_rendering import settings


def test_secrets_are_hidden_on_configuration_errors():
    assert "user:pass" not in repr(settings())
    with pytest.raises(ValidationError) as error:
        Settings(
            DISCORD_TOKEN="private-token",
            DATABASE_URL="invalid-secret-url",
            PUBLIC_CHANNEL_ID=2,
            DISCORD_GUILD_ID=1,
        )
    assert "invalid-secret-url" not in str(error.value)
    assert "private-token" not in str(error.value)


async def test_reject_announcement_channel_in_other_guild():
    bot = Mock(settings=settings())
    channel = Mock(spec=discord.TextChannel)
    channel.guild.id = 999
    channel.is_news.return_value = True
    bot.get_channel.return_value = channel
    assert not await MensaBot._validate_public_channel(bot)
    channel.permissions_for.assert_not_called()


@pytest.mark.parametrize("enabled,due", [(True, True), (False, True), (True, False)])
async def test_retry_only_when_due_and_authorized(enabled, due):
    service = Mock(
        settings=settings(),
        update_public_post_due=AsyncMock(return_value=due),
        create_public_post=AsyncMock(),
    )
    scheduler = Scheduler(service)
    scheduler.public_enabled = enabled
    await scheduler._watchdog()
    assert service.create_public_post.await_count == int(enabled and due)
