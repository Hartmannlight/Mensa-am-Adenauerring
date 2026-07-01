from __future__ import annotations

from datetime import date

import httpx
import pytest

from mensa_ka import AsyncMensaApiClient, GraphQLError, MensaApiClient
from tests.fixtures import SAMPLE_DATA


def test_sync_client_retries_server_errors() -> None:
    calls = 0
    events: list[tuple[str, dict[str, object]]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if calls == 1:
            return httpx.Response(503, text="temporary")
        return httpx.Response(200, json={"data": SAMPLE_DATA})

    with MensaApiClient(
        transport=httpx.MockTransport(handler),
        backoff_base=0,
        max_retries=1,
        event_hook=lambda event, values: events.append((event, values)),
    ) as client:
        snapshot = client.fetch_day(date(2026, 6, 30))
    assert len(snapshot.meals) == 1
    assert calls == 2
    assert events == [
        (
            "retry",
            {"operation": "DailySnapshot", "reason": "http_503", "attempt": 1},
        )
    ]


@pytest.mark.asyncio
async def test_async_client_fetch_days_deduplicates_dates() -> None:
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(200, json={"data": SAMPLE_DATA})

    async with AsyncMensaApiClient(transport=httpx.MockTransport(handler)) as client:
        snapshots = await client.fetch_days(
            (date(2026, 6, 30), date(2026, 6, 30), date(2026, 7, 1))
        )
    assert len(snapshots) == 2
    assert calls == 2


def test_graphql_errors_are_structured() -> None:
    transport = httpx.MockTransport(
        lambda request: httpx.Response(200, json={"data": None, "errors": [{"message": "bad"}]})
    )
    with (
        MensaApiClient(transport=transport, max_retries=0) as client,
        pytest.raises(GraphQLError) as raised,
    ):
        client.api_version()
    assert raised.value.errors == [{"message": "bad"}]
