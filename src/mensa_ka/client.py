"""Synchronous and asynchronous clients for the public Mensa KA GraphQL API."""

from __future__ import annotations

import asyncio
import base64
import json
import random
import time
from collections.abc import Callable, Iterable
from datetime import UTC, date, datetime
from typing import Any, Self
from uuid import NAMESPACE_URL, UUID, uuid5

import httpx

from .models import AuthInfo, Canteen, DailySnapshot, Meal

DEFAULT_ENDPOINT = "https://api.mensa-ka.de/"
DEFAULT_CLIENT_ID = uuid5(NAMESPACE_URL, "https://mensa-ka.de/python-read-only-client")
EventHook = Callable[[str, dict[str, Any]], None]

MEAL_FIELDS = """
id name mealType
ratings { averageRating ratingsCount personalRating }
price { student employee guest pupil }
statistics { lastServed nextServed frequency new }
allergens additives
images { id url rank upvotes downvotes personalUpvote personalDownvote }
sides {
  id name mealType price { student employee guest pupil } allergens additives
  environmentInfo {
    averageRating co2Rating co2Value waterRating waterValue
    animalWelfareRating rainforestRating maxRating
  }
  nutritionData { energy protein carbohydrates sugar fat saturatedFat salt }
}
line { id name canteen { id name } }
environmentInfo {
  averageRating co2Rating co2Value waterRating waterValue
  animalWelfareRating rainforestRating maxRating
}
nutritionData { energy protein carbohydrates sugar fat saturatedFat salt }
""".strip()

DAILY_QUERY = f"""
query DailySnapshot($date: NaiveDate!) {{
  apiVersion
  getMyAuth {{ clientId authenticated apiIdent hash authError }}
  getCanteens {{
    id name
    lines {{ id name meals(date: $date) {{ {MEAL_FIELDS} }} }}
  }}
}}
""".strip()
CANTEENS_QUERY = "query Canteens { getCanteens { id name lines { id name } } }"
CANTEEN_QUERY = f"""
query Canteen($canteenId: UUID!, $date: NaiveDate!) {{
  getCanteen(canteenId: $canteenId) {{
    id name lines {{ id name meals(date: $date) {{ {MEAL_FIELDS} }} }}
  }}
}}
""".strip()
MEAL_QUERY = f"""
query Meal($mealId: UUID!, $lineId: UUID!, $date: NaiveDate!) {{
  getMeal(mealId: $mealId, lineId: $lineId, date: $date) {{ {MEAL_FIELDS} }}
}}
""".strip()
VERSION_QUERY = "query Version { apiVersion }"
AUTH_QUERY = "query Auth { getMyAuth { clientId authenticated apiIdent hash authError } }"


class MensaApiError(RuntimeError):
    """Base class for transport and response failures."""


class MensaTransportError(MensaApiError):
    """The endpoint could not be reached after retries."""


class MensaHTTPError(MensaApiError):
    def __init__(self, status_code: int, detail: str) -> None:
        self.status_code = status_code
        super().__init__(f"Mensa API returned HTTP {status_code}: {detail}")


class GraphQLError(MensaApiError):
    def __init__(self, errors: list[dict[str, Any]], data: Any = None) -> None:
        self.errors = errors
        self.data = data
        messages = "; ".join(str(error.get("message", error)) for error in errors)
        super().__init__(messages)


class _ClientConfig:
    def __init__(
        self,
        endpoint: str,
        client_id: UUID,
        timeout: float,
        max_retries: int,
        backoff_base: float,
    ) -> None:
        self.endpoint = endpoint
        self.client_id = client_id
        self.timeout = timeout
        self.max_retries = max_retries
        self.backoff_base = backoff_base

    @property
    def headers(self) -> dict[str, str]:
        encoded = base64.b64encode(f"{self.client_id}::".encode()).decode("ascii")
        return {
            "Accept": "application/json",
            "Authorization": f"Mensa {encoded}",
            "Content-Type": "application/json",
            "User-Agent": "mensa-adenauerring/0.2",
        }

    def delay(self, attempt: int, response: httpx.Response | None = None) -> float:
        if response is not None and (retry_after := response.headers.get("Retry-After")):
            try:
                return min(float(retry_after), 60.0)
            except ValueError:
                pass
        return self.backoff_base * (2**attempt) + random.uniform(0, self.backoff_base)


class MensaApiClient:
    """Reusable synchronous API client."""

    def __init__(
        self,
        endpoint: str = DEFAULT_ENDPOINT,
        *,
        client_id: UUID = DEFAULT_CLIENT_ID,
        timeout: float = 20.0,
        max_retries: int = 3,
        backoff_base: float = 0.25,
        transport: httpx.BaseTransport | None = None,
        event_hook: EventHook | None = None,
    ) -> None:
        self.config = _ClientConfig(endpoint, client_id, timeout, max_retries, backoff_base)
        self._client = httpx.Client(transport=transport, timeout=timeout)
        self._event_hook = event_hook

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def close(self) -> None:
        self._client.close()

    def fetch_day(self, service_date: date) -> DailySnapshot:
        return _snapshot(
            service_date, self._execute(DAILY_QUERY, {"date": service_date.isoformat()})
        )

    def fetch_days(self, dates: Iterable[date]) -> tuple[DailySnapshot, ...]:
        return tuple(self.fetch_day(value) for value in dict.fromkeys(dates))

    def get_canteens(self) -> tuple[Canteen, ...]:
        data = self._execute(CANTEENS_QUERY)["data"]["getCanteens"]
        return tuple(Canteen.from_dict(item) for item in data)

    def get_canteen(self, canteen_id: UUID, service_date: date) -> Canteen | None:
        data = self._execute(
            CANTEEN_QUERY,
            {"canteenId": str(canteen_id), "date": service_date.isoformat()},
        )["data"]["getCanteen"]
        return Canteen.from_dict(data) if data else None

    def get_meal(self, meal_id: UUID, line_id: UUID, service_date: date) -> Meal | None:
        data = self._execute(
            MEAL_QUERY,
            {"mealId": str(meal_id), "lineId": str(line_id), "date": service_date.isoformat()},
        )["data"]["getMeal"]
        return Meal.from_dict(data) if data else None

    def api_version(self) -> str:
        return str(self._execute(VERSION_QUERY)["data"]["apiVersion"])

    def auth_info(self) -> AuthInfo:
        return AuthInfo.from_dict(self._execute(AUTH_QUERY)["data"]["getMyAuth"])

    def _execute(self, query: str, variables: dict[str, Any] | None = None) -> dict[str, Any]:
        body = {"query": query, "variables": variables or {}}
        for attempt in range(self.config.max_retries + 1):
            response: httpx.Response | None = None
            try:
                response = self._client.post(
                    self.config.endpoint, headers=self.config.headers, json=body
                )
                if (response.status_code == 429 or response.status_code >= 500) and (
                    attempt < self.config.max_retries
                ):
                    self._emit(
                        "retry",
                        operation=_operation_name(query),
                        reason=f"http_{response.status_code}",
                        attempt=attempt + 1,
                    )
                    time.sleep(self.config.delay(attempt, response))
                    continue
                response.raise_for_status()
                return _validate_payload(response.json())
            except httpx.HTTPStatusError as error:
                raise MensaHTTPError(error.response.status_code, error.response.text) from error
            except (httpx.TransportError, json.JSONDecodeError) as error:
                if attempt >= self.config.max_retries:
                    raise MensaTransportError(str(error)) from error
                self._emit(
                    "retry",
                    operation=_operation_name(query),
                    reason=type(error).__name__,
                    attempt=attempt + 1,
                )
                time.sleep(self.config.delay(attempt, response))
        raise AssertionError("retry loop exhausted")

    def _emit(self, event: str, **values: Any) -> None:
        if self._event_hook:
            self._event_hook(event, values)


class AsyncMensaApiClient:
    """Reusable asynchronous API client suitable for Discord applications."""

    def __init__(
        self,
        endpoint: str = DEFAULT_ENDPOINT,
        *,
        client_id: UUID = DEFAULT_CLIENT_ID,
        timeout: float = 20.0,
        max_retries: int = 3,
        backoff_base: float = 0.25,
        transport: httpx.AsyncBaseTransport | None = None,
        event_hook: EventHook | None = None,
    ) -> None:
        self.config = _ClientConfig(endpoint, client_id, timeout, max_retries, backoff_base)
        self._client = httpx.AsyncClient(transport=transport, timeout=timeout)
        self._event_hook = event_hook

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *_: object) -> None:
        await self.close()

    async def close(self) -> None:
        await self._client.aclose()

    async def fetch_day(self, service_date: date) -> DailySnapshot:
        payload = await self._execute(DAILY_QUERY, {"date": service_date.isoformat()})
        return _snapshot(service_date, payload)

    async def fetch_days(self, dates: Iterable[date]) -> tuple[DailySnapshot, ...]:
        unique = tuple(dict.fromkeys(dates))
        return tuple(await asyncio.gather(*(self.fetch_day(value) for value in unique)))

    async def get_canteens(self) -> tuple[Canteen, ...]:
        data = (await self._execute(CANTEENS_QUERY))["data"]["getCanteens"]
        return tuple(Canteen.from_dict(item) for item in data)

    async def get_canteen(self, canteen_id: UUID, service_date: date) -> Canteen | None:
        data = (
            await self._execute(
                CANTEEN_QUERY,
                {"canteenId": str(canteen_id), "date": service_date.isoformat()},
            )
        )["data"]["getCanteen"]
        return Canteen.from_dict(data) if data else None

    async def get_meal(self, meal_id: UUID, line_id: UUID, service_date: date) -> Meal | None:
        data = (
            await self._execute(
                MEAL_QUERY,
                {
                    "mealId": str(meal_id),
                    "lineId": str(line_id),
                    "date": service_date.isoformat(),
                },
            )
        )["data"]["getMeal"]
        return Meal.from_dict(data) if data else None

    async def api_version(self) -> str:
        return str((await self._execute(VERSION_QUERY))["data"]["apiVersion"])

    async def auth_info(self) -> AuthInfo:
        return AuthInfo.from_dict((await self._execute(AUTH_QUERY))["data"]["getMyAuth"])

    async def _execute(self, query: str, variables: dict[str, Any] | None = None) -> dict[str, Any]:
        body = {"query": query, "variables": variables or {}}
        for attempt in range(self.config.max_retries + 1):
            response: httpx.Response | None = None
            try:
                response = await self._client.post(
                    self.config.endpoint, headers=self.config.headers, json=body
                )
                if (response.status_code == 429 or response.status_code >= 500) and (
                    attempt < self.config.max_retries
                ):
                    self._emit(
                        "retry",
                        operation=_operation_name(query),
                        reason=f"http_{response.status_code}",
                        attempt=attempt + 1,
                    )
                    await asyncio.sleep(self.config.delay(attempt, response))
                    continue
                response.raise_for_status()
                return _validate_payload(response.json())
            except httpx.HTTPStatusError as error:
                raise MensaHTTPError(error.response.status_code, error.response.text) from error
            except (httpx.TransportError, json.JSONDecodeError) as error:
                if attempt >= self.config.max_retries:
                    raise MensaTransportError(str(error)) from error
                self._emit(
                    "retry",
                    operation=_operation_name(query),
                    reason=type(error).__name__,
                    attempt=attempt + 1,
                )
                await asyncio.sleep(self.config.delay(attempt, response))
        raise AssertionError("retry loop exhausted")

    def _emit(self, event: str, **values: Any) -> None:
        if self._event_hook:
            self._event_hook(event, values)


def _validate_payload(payload: dict[str, Any]) -> dict[str, Any]:
    if errors := payload.get("errors"):
        raise GraphQLError(errors, payload.get("data"))
    if "data" not in payload:
        raise MensaApiError("Mensa API response contains no data")
    return payload


def _snapshot(service_date: date, payload: dict[str, Any]) -> DailySnapshot:
    raw_payload = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    return DailySnapshot.from_api_data(
        service_date=service_date,
        fetched_at=datetime.now(UTC),
        data=payload["data"],
        raw_payload=raw_payload,
    )


def _operation_name(query: str) -> str:
    parts = query.lstrip().split(maxsplit=2)
    return parts[1].split("(", 1)[0] if len(parts) > 1 else "unknown"
