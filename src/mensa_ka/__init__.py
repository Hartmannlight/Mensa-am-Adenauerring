"""Typed clients for the Mensa KA GraphQL API."""

from .client import (
    AsyncMensaApiClient,
    GraphQLError,
    MensaApiClient,
    MensaApiError,
    MensaHTTPError,
    MensaTransportError,
)
from .models import Canteen, DailySnapshot, Line, Meal

__all__ = [
    "AsyncMensaApiClient",
    "Canteen",
    "DailySnapshot",
    "GraphQLError",
    "Line",
    "Meal",
    "MensaApiClient",
    "MensaApiError",
    "MensaHTTPError",
    "MensaTransportError",
]
