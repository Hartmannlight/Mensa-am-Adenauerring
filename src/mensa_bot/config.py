"""Validated environment configuration."""

from __future__ import annotations

from datetime import time
from uuid import UUID

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

KIT_GREEN = "009682"
DEFAULT_CANTEEN_ID = UUID("5fe2cd62-52f7-4686-bd3a-88c0588d9874")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
        hide_input_in_errors=True,
    )

    discord_token: SecretStr = Field(alias="DISCORD_TOKEN", min_length=1)
    discord_guild_id: int = Field(alias="DISCORD_GUILD_ID", gt=0)
    public_posts_enabled: bool = Field(True, alias="PUBLIC_POSTS_ENABLED")
    moderation_webhook: SecretStr | None = Field(None, alias="MODERATION_WEBHOOK_URL")
    public_channel_id: int = Field(alias="PUBLIC_CHANNEL_ID", gt=0)
    database_url: str = Field(alias="DATABASE_URL", repr=False)
    mensa_api_url: str = Field("https://api.mensa-ka.de/", alias="MENSA_API_URL")
    mensa_client_id: UUID | None = Field(None, alias="MENSA_CLIENT_ID")
    mensa_canteen_id: UUID = Field(DEFAULT_CANTEEN_ID, alias="MENSA_CANTEEN_ID")
    timezone: str = Field("Europe/Berlin", alias="TIMEZONE")
    daily_post_time: time = Field(time(9, 30), alias="DAILY_POST_TIME")
    close_time: time = Field(time(15, 0), alias="CLOSE_TIME")
    refresh_interval_seconds: int = Field(900, ge=60, alias="REFRESH_INTERVAL_SECONDS")
    refresh_future_weekdays: int = Field(5, ge=0, le=20, alias="REFRESH_FUTURE_WEEKDAYS")
    tracked_message_ttl_days: int = Field(30, ge=1, le=365, alias="TRACKED_MESSAGE_TTL_DAYS")
    request_timeout_seconds: float = Field(20.0, gt=0, alias="REQUEST_TIMEOUT_SECONDS")
    price_group: str = Field("student", alias="PRICE_GROUP")
    embed_color_today: str = Field(KIT_GREEN, alias="EMBED_COLOR_TODAY")
    embed_color_future: str = Field(KIT_GREEN, alias="EMBED_COLOR_FUTURE")
    embed_color_past: str = Field(KIT_GREEN, alias="EMBED_COLOR_PAST")
    embed_color_closed: str = Field(KIT_GREEN, alias="EMBED_COLOR_CLOSED")
    emoji_rating: str = Field("⭐", alias="EMOJI_RATING")
    emoji_previous: str = Field("◀️", alias="EMOJI_PREVIOUS")
    emoji_next: str = Field("▶️", alias="EMOJI_NEXT")
    emoji_today: str = Field("📅", alias="EMOJI_TODAY")
    log_level: str = Field("INFO", alias="LOG_LEVEL")
    log_format: str = Field("json", alias="LOG_FORMAT")
    log_include_source: bool = Field(False, alias="LOG_INCLUDE_SOURCE")
    metrics_enabled: bool = Field(True, alias="METRICS_ENABLED")
    metrics_bind_address: str = Field("0.0.0.0", alias="METRICS_BIND_ADDRESS")
    metrics_port: int = Field(9091, ge=1, le=65535, alias="METRICS_PORT")

    @field_validator("database_url")
    @classmethod
    def require_postgres(cls, value: str) -> str:
        if not value.startswith(("postgresql://", "postgresql+asyncpg://")):
            raise ValueError("DATABASE_URL must be a PostgreSQL URL")
        return value.replace("postgresql://", "postgresql+asyncpg://", 1)

    @field_validator("price_group")
    @classmethod
    def validate_price_group(cls, value: str) -> str:
        if value not in {"student", "employee", "guest", "pupil"}:
            raise ValueError("PRICE_GROUP must be student, employee, guest, or pupil")
        return value

    @field_validator("log_format")
    @classmethod
    def validate_log_format(cls, value: str) -> str:
        if value not in {"json", "text"}:
            raise ValueError("LOG_FORMAT must be json or text")
        return value

    @staticmethod
    def parse_color(value: str) -> int:
        return int(value.removeprefix("#"), 16)
