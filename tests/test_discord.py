import logging
from unittest.mock import AsyncMock, MagicMock, Mock

import discord
import pytest
from pydantic import SecretStr

from mensa_bot.bot import MensaBot
from mensa_bot.moderation import ModerationAlerts
from mensa_bot.observability import JsonFormatter, SecretFilter
from mensa_bot.service import can_update
from tests.test_rendering import settings


def channel():
    target = Mock(spec=discord.TextChannel)
    target.guild.id = 1
    target.guild.me = Mock()
    target.is_news.return_value = True
    permissions = discord.Permissions(84992)
    target.permissions_for.side_effect = lambda member: (
        permissions if member is target.guild.me else discord.Permissions.none()
    )
    return target


def test_normal_channel_supports_slash_but_never_publication():
    target = channel()
    bot = Mock(settings=settings())
    bot.get_channel.return_value = target
    assert MensaBot._validate_public_channel(bot)
    target.is_news.return_value = False
    assert can_update(target, 1)
    assert not MensaBot._validate_public_channel(bot)


@pytest.mark.parametrize(
    "permission", ["send_messages", "view_channel", "read_message_history", "embed_links"]
)
def test_revoking_permissions_stops_discord_writes(permission):
    target = channel()
    bot = Mock(settings=settings())
    bot.get_channel.return_value = target
    assert can_update(target, 1)
    setattr(target.permissions_for(target.guild.me), permission, False)
    assert not can_update(target, 1)
    assert not MensaBot._validate_public_channel(bot)


async def test_moderation_reports_only_bursts_without_pings():
    alerts = ModerationAlerts(SecretStr("https://discord.com/api/webhooks/123/private"))
    session = MagicMock()
    session.post.return_value.__aenter__ = AsyncMock(return_value=Mock(status=204))
    alerts.session = session
    for _ in range(9):
        await alerts.record(42, "https://discord.com/channels/1/2/3")
        await alerts.record(43, "https://discord.com/channels/1/2/4")
    session.post.assert_not_called()
    for _ in range(20):
        await alerts.record(42, "https://discord.com/channels/1/2/3")
    session.post.assert_called_once()
    payload = session.post.call_args.kwargs["json"]
    assert "<@42>" in payload["content"]
    assert "<@43>" not in payload["content"]
    assert payload["allowed_mentions"] == {"parse": []}


def test_sharing_json_does_not_expose_webhook_or_database():
    config = settings()
    formatter = SecretFilter(JsonFormatter(), config)
    record = logging.makeLogRecord({"msg": "failed /webhooks/123/hidden " + config.database_url})
    output = formatter.format(record)
    assert "hidden" not in output and "user:pass" not in output


@pytest.mark.parametrize("legacy", [False, True])
async def test_slash_response_links_requester_without_notification(monkeypatch, legacy):
    from tests.test_models import make_snapshot

    config = settings()
    config.metrics_enabled = False
    async with MensaBot(config) as bot:
        monkeypatch.setattr(bot.tree, "sync", AsyncMock())
        monkeypatch.setattr(bot.service, "snapshot", AsyncMock(return_value=make_snapshot()))
        monkeypatch.setattr(bot.repository, "save_message", AsyncMock())
        await bot.setup_hook()
        command = bot.tree.get_command("mensa", guild=discord.Object(id=1))
        if legacy:
            command = bot.tree.get_command("mensa").get_command("embed")
        interaction = Mock(channel=channel(), guild_id=1, channel_id=2, id=3)
        interaction.user.id = 42
        interaction.response.defer = AsyncMock()
        interaction.edit_original_response = AsyncMock(
            return_value=Mock(id=4, channel=interaction.channel)
        )
        await command.callback(interaction)
        payload = interaction.edit_original_response.call_args.kwargs
        assert "<@42>" in str(payload["view"].to_components())
        assert payload["allowed_mentions"].to_dict()["parse"] == []
        assert isinstance(payload["view"], discord.ui.LayoutView)
        assert bot.repository.save_message.call_args.args[0].owner_user_id == 42
