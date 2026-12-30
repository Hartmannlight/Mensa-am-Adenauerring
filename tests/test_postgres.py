"""Integration check for an isolated, migrated CI database."""

import os
from datetime import UTC, datetime, timedelta

import pytest

from mensa_bot.domain import MessageKind, TrackedMessage
from mensa_bot.persistence import Repository
from tests.test_models import make_snapshot


async def test_postgres_roundtrip_and_expiry():
    url = os.getenv("MENSA_TEST_DATABASE_URL")
    if not url:
        pytest.skip("Requires a disposable PostgreSQL test database")
    repository = Repository(url)
    try:
        snapshot = make_snapshot()
        await repository.save_snapshot(snapshot)
        assert not await repository.save_snapshot(snapshot)
        stored = await repository.get_snapshot(snapshot.service_date)
        assert stored and stored.content_hash == snapshot.content_hash

        now = datetime.now(UTC)
        for message_id, expiry in [(1, now), (2, now + timedelta(days=1))]:
            await repository.save_message(
                TrackedMessage(
                    message_id=message_id,
                    channel_id=2,
                    guild_id=3,
                    kind=MessageKind.REQUESTED,
                    service_date=snapshot.service_date,
                    owner_user_id=4,
                    expires_at=expiry,
                )
            )
        expired = await repository.expire_messages(now)
        assert [state.message_id for state in expired] == [1]
        assert await repository.get_message(1) is None
        assert await repository.get_message(2) is not None
        await repository.deactivate_message(2)
        assert await repository.get_message(2) is None
    finally:
        await repository.close()
