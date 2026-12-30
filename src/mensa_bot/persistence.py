"""PostgreSQL schema and asynchronous repositories."""

from __future__ import annotations

import hashlib
import json
import time
from collections.abc import AsyncIterator, Iterable
from contextlib import asynccontextmanager
from dataclasses import asdict
from datetime import date, datetime
from functools import wraps
from typing import Any
from uuid import UUID

from sqlalchemy import (
    ARRAY,
    BigInteger,
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Text,
    delete,
    func,
    select,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from mensa_ka.models import DailySnapshot

from .domain import FilterKind, MessageKind, TrackedMessage


def observed_db(operation: str):
    def decorator(function):
        @wraps(function)
        async def wrapper(self, *args, **kwargs):
            started = time.perf_counter()
            try:
                result = await function(self, *args, **kwargs)
            except Exception as error:
                if self.metrics:
                    self.metrics.db_operations.labels(operation, "error").inc()
                    self.metrics.exceptions.labels("database", type(error).__name__).inc()
                if self.health:
                    self.health.update(database_ready=False)
                raise
            else:
                if self.metrics:
                    self.metrics.db_operations.labels(operation, "success").inc()
                if self.health:
                    self.health.update(database_ready=True)
                return result
            finally:
                if self.metrics:
                    self.metrics.db_duration.labels(operation).observe(
                        time.perf_counter() - started
                    )
                    self._update_pool_metrics()
                    if self.health:
                        self.metrics.mark_health(self.health)

        return wrapper

    return decorator


class Base(DeclarativeBase):
    pass


class SnapshotRow(Base):
    __tablename__ = "snapshots"
    service_date: Mapped[date] = mapped_column(Date, primary_key=True)
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    api_version: Mapped[str] = mapped_column(String(32), nullable=False)
    client_id: Mapped[UUID | None] = mapped_column(PG_UUID(as_uuid=True))
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    raw_payload: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)


class CanteenRow(Base):
    __tablename__ = "canteens"
    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True)
    name: Mapped[str] = mapped_column(Text, nullable=False)


class LineRow(Base):
    __tablename__ = "lines"
    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True)
    canteen_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("canteens.id"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(Text, nullable=False)


class MealRow(Base):
    __tablename__ = "meals"
    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    meal_type: Mapped[str] = mapped_column(String(64), nullable=False)


class OfferingRow(Base):
    __tablename__ = "offerings"
    service_date: Mapped[date] = mapped_column(
        Date, ForeignKey("snapshots.service_date", ondelete="CASCADE"), primary_key=True
    )
    line_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("lines.id"), primary_key=True
    )
    meal_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("meals.id"), primary_key=True
    )
    prices: Mapped[dict[str, int]] = mapped_column(JSONB, nullable=False)
    ratings: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    statistics: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    environment_info: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    nutrition_data: Mapped[dict[str, Any] | None] = mapped_column(JSONB)


class OfferingAllergenRow(Base):
    __tablename__ = "offering_allergens"
    service_date: Mapped[date] = mapped_column(Date, primary_key=True)
    line_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True)
    meal_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True)
    allergen: Mapped[str] = mapped_column(String(64), primary_key=True)
    __table_args__ = (
        ForeignKeyConstraint(
            ["service_date", "line_id", "meal_id"],
            ["offerings.service_date", "offerings.line_id", "offerings.meal_id"],
            ondelete="CASCADE",
        ),
    )


class OfferingAdditiveRow(Base):
    __tablename__ = "offering_additives"
    service_date: Mapped[date] = mapped_column(Date, primary_key=True)
    line_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True)
    meal_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True)
    additive: Mapped[str] = mapped_column(String(64), primary_key=True)
    __table_args__ = (
        ForeignKeyConstraint(
            ["service_date", "line_id", "meal_id"],
            ["offerings.service_date", "offerings.line_id", "offerings.meal_id"],
            ondelete="CASCADE",
        ),
    )


class OfferingImageRow(Base):
    __tablename__ = "offering_images"
    service_date: Mapped[date] = mapped_column(Date, primary_key=True)
    line_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True)
    meal_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True)
    image_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True)
    url: Mapped[str] = mapped_column(Text, nullable=False)
    rank: Mapped[float] = mapped_column(Float, nullable=False)
    upvotes: Mapped[int] = mapped_column(Integer, nullable=False)
    downvotes: Mapped[int] = mapped_column(Integer, nullable=False)
    personal_upvote: Mapped[bool] = mapped_column(Boolean, nullable=False)
    personal_downvote: Mapped[bool] = mapped_column(Boolean, nullable=False)
    __table_args__ = (
        ForeignKeyConstraint(
            ["service_date", "line_id", "meal_id"],
            ["offerings.service_date", "offerings.line_id", "offerings.meal_id"],
            ondelete="CASCADE",
        ),
    )


class OfferingSideRow(Base):
    __tablename__ = "offering_sides"
    service_date: Mapped[date] = mapped_column(Date, primary_key=True)
    line_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True)
    meal_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True)
    side_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    meal_type: Mapped[str] = mapped_column(String(64), nullable=False)
    prices: Mapped[dict[str, int]] = mapped_column(JSONB, nullable=False)
    environment_info: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    nutrition_data: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    __table_args__ = (
        ForeignKeyConstraint(
            ["service_date", "line_id", "meal_id"],
            ["offerings.service_date", "offerings.line_id", "offerings.meal_id"],
            ondelete="CASCADE",
        ),
    )


class SideAllergenRow(Base):
    __tablename__ = "side_allergens"
    service_date: Mapped[date] = mapped_column(Date, primary_key=True)
    line_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True)
    meal_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True)
    side_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True)
    allergen: Mapped[str] = mapped_column(String(64), primary_key=True)
    __table_args__ = (
        ForeignKeyConstraint(
            ["service_date", "line_id", "meal_id", "side_id"],
            [
                "offering_sides.service_date",
                "offering_sides.line_id",
                "offering_sides.meal_id",
                "offering_sides.side_id",
            ],
            ondelete="CASCADE",
        ),
    )


class SideAdditiveRow(Base):
    __tablename__ = "side_additives"
    service_date: Mapped[date] = mapped_column(Date, primary_key=True)
    line_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True)
    meal_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True)
    side_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True)
    additive: Mapped[str] = mapped_column(String(64), primary_key=True)
    __table_args__ = (
        ForeignKeyConstraint(
            ["service_date", "line_id", "meal_id", "side_id"],
            [
                "offering_sides.service_date",
                "offering_sides.line_id",
                "offering_sides.meal_id",
                "offering_sides.side_id",
            ],
            ondelete="CASCADE",
        ),
    )


class TrackedMessageRow(Base):
    __tablename__ = "tracked_messages"
    message_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    channel_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    guild_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    service_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    owner_user_id: Mapped[int | None] = mapped_column(BigInteger)
    owner_display_name: Mapped[str | None] = mapped_column(Text)
    filters: Mapped[list[str]] = mapped_column(ARRAY(String(32)), nullable=False, default=list)
    show_extra: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    render_hash: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, index=True)
    __table_args__ = (
        Index(
            "uq_public_post_per_day",
            "guild_id",
            "channel_id",
            "service_date",
            "kind",
            unique=True,
            postgresql_where=text("kind = 'public'"),
        ),
    )


class Repository:
    def __init__(self, database_url: str, *, echo: bool = False, metrics=None, health=None) -> None:
        self.metrics = metrics
        self.health = health
        self.engine: AsyncEngine = create_async_engine(database_url, echo=echo, pool_pre_ping=True)
        self.sessions = async_sessionmaker(self.engine, expire_on_commit=False)

    def _update_pool_metrics(self) -> None:
        if not self.metrics:
            return
        pool = self.engine.sync_engine.pool
        checkedout = getattr(pool, "checkedout", None)
        size = getattr(pool, "size", None)
        if callable(checkedout):
            self.metrics.db_pool_checked_out.set(checkedout())
        if callable(size):
            self.metrics.db_pool_size.set(size())

    async def close(self) -> None:
        await self.engine.dispose()

    @observed_db("ping")
    async def ping(self) -> None:
        async with self.engine.connect() as connection:
            await connection.execute(text("SELECT 1"))

    @observed_db("save_snapshot")
    async def save_snapshot(self, snapshot: DailySnapshot) -> bool:
        raw = json.loads(snapshot.raw_payload)
        async with self.sessions.begin() as session:
            previous = await session.scalar(
                select(SnapshotRow.content_hash).where(
                    SnapshotRow.service_date == snapshot.service_date
                )
            )
            await session.execute(
                pg_insert(SnapshotRow)
                .values(
                    service_date=snapshot.service_date,
                    fetched_at=snapshot.fetched_at,
                    api_version=snapshot.api_version,
                    client_id=snapshot.auth.client_id,
                    content_hash=snapshot.content_hash,
                    raw_payload=raw,
                )
                .on_conflict_do_update(
                    index_elements=[SnapshotRow.service_date],
                    set_={
                        "fetched_at": snapshot.fetched_at,
                        "api_version": snapshot.api_version,
                        "client_id": snapshot.auth.client_id,
                        "content_hash": snapshot.content_hash,
                        "raw_payload": raw,
                    },
                )
            )
            await session.execute(
                delete(OfferingRow).where(OfferingRow.service_date == snapshot.service_date)
            )
            await self._insert_snapshot_content(session, snapshot)
        return previous != snapshot.content_hash

    async def _insert_snapshot_content(
        self, session: AsyncSession, snapshot: DailySnapshot
    ) -> None:
        for canteen in snapshot.canteens:
            await session.execute(
                pg_insert(CanteenRow)
                .values(id=canteen.id, name=canteen.name)
                .on_conflict_do_update(index_elements=[CanteenRow.id], set_={"name": canteen.name})
            )
            for line in canteen.lines:
                await session.execute(
                    pg_insert(LineRow)
                    .values(id=line.id, canteen_id=canteen.id, name=line.name)
                    .on_conflict_do_update(
                        index_elements=[LineRow.id],
                        set_={"canteen_id": canteen.id, "name": line.name},
                    )
                )
                for meal in line.meals:
                    await session.execute(
                        pg_insert(MealRow)
                        .values(id=meal.id, name=meal.name, meal_type=meal.meal_type.value)
                        .on_conflict_do_update(
                            index_elements=[MealRow.id],
                            set_={"name": meal.name, "meal_type": meal.meal_type.value},
                        )
                    )
                    key = {
                        "service_date": snapshot.service_date,
                        "line_id": line.id,
                        "meal_id": meal.id,
                    }
                    session.add(
                        OfferingRow(
                            **key,
                            prices=asdict(meal.price),
                            ratings=asdict(meal.ratings),
                            statistics=_jsonable(asdict(meal.statistics)),
                            environment_info=_jsonable(asdict(meal.environment_info))
                            if meal.environment_info
                            else None,
                            nutrition_data=asdict(meal.nutrition_data)
                            if meal.nutrition_data
                            else None,
                        )
                    )
                    await session.flush()
                    session.add_all(
                        [OfferingAllergenRow(**key, allergen=item.value) for item in meal.allergens]
                    )
                    session.add_all(
                        [OfferingAdditiveRow(**key, additive=item.value) for item in meal.additives]
                    )
                    session.add_all(
                        [
                            OfferingImageRow(
                                **key,
                                image_id=image.id,
                                url=image.url,
                                rank=image.rank,
                                upvotes=image.upvotes,
                                downvotes=image.downvotes,
                                personal_upvote=image.personal_upvote,
                                personal_downvote=image.personal_downvote,
                            )
                            for image in meal.images
                        ]
                    )
                    session.add_all(
                        [
                            OfferingSideRow(
                                **key,
                                side_id=side.id,
                                name=side.name,
                                meal_type=side.meal_type.value,
                                prices=asdict(side.price),
                                environment_info=asdict(side.environment_info)
                                if side.environment_info
                                else None,
                                nutrition_data=asdict(side.nutrition_data)
                                if side.nutrition_data
                                else None,
                            )
                            for side in meal.sides
                        ]
                    )
                    if meal.sides:
                        await session.flush()
                    for side in meal.sides:
                        side_key = {**key, "side_id": side.id}
                        session.add_all(
                            [
                                SideAllergenRow(**side_key, allergen=item.value)
                                for item in side.allergens
                            ]
                        )
                        session.add_all(
                            [
                                SideAdditiveRow(**side_key, additive=item.value)
                                for item in side.additives
                            ]
                        )

    @observed_db("get_snapshot")
    async def get_snapshot(self, service_date: date) -> DailySnapshot | None:
        async with self.sessions() as session:
            row = await session.get(SnapshotRow, service_date)
        if row is None:
            return None
        raw_payload = json.dumps(row.raw_payload, ensure_ascii=False, separators=(",", ":"))
        return DailySnapshot.from_api_data(
            service_date=row.service_date,
            fetched_at=row.fetched_at,
            data=row.raw_payload["data"],
            raw_payload=raw_payload,
        )

    @observed_db("save_message")
    async def save_message(self, state: TrackedMessage) -> None:
        values = _state_values(state)
        async with self.sessions.begin() as session:
            await session.execute(
                pg_insert(TrackedMessageRow)
                .values(**values)
                .on_conflict_do_update(
                    index_elements=[TrackedMessageRow.message_id],
                    set_={key: value for key, value in values.items() if key != "message_id"},
                )
            )

    @observed_db("get_message")
    async def get_message(self, message_id: int) -> TrackedMessage | None:
        async with self.sessions() as session:
            row = await session.get(TrackedMessageRow, message_id)
        return _to_state(row) if row else None

    @observed_db("count_active_messages")
    async def count_active_messages(self) -> dict[MessageKind, int]:
        async with self.sessions() as session:
            rows = (
                await session.execute(
                    select(TrackedMessageRow.kind, func.count())
                    .where(TrackedMessageRow.active.is_(True))
                    .group_by(TrackedMessageRow.kind)
                )
            ).all()
        counts = {kind: 0 for kind in MessageKind}
        for kind, count in rows:
            counts[MessageKind(kind)] = int(count)
        return counts

    @observed_db("list_active_messages")
    async def active_messages_for_dates(self, dates: Iterable[date]) -> tuple[TrackedMessage, ...]:
        async with self.sessions() as session:
            rows = (
                await session.scalars(
                    select(TrackedMessageRow).where(
                        TrackedMessageRow.active.is_(True),
                        TrackedMessageRow.service_date.in_(tuple(dates)),
                    )
                )
            ).all()
        return tuple(_to_state(row) for row in rows)

    @observed_db("get_public_message")
    async def public_message(
        self, guild_id: int, channel_id: int, day: date
    ) -> TrackedMessage | None:
        async with self.sessions() as session:
            row = await session.scalar(
                select(TrackedMessageRow).where(
                    TrackedMessageRow.guild_id == guild_id,
                    TrackedMessageRow.channel_id == channel_id,
                    TrackedMessageRow.service_date == day,
                    TrackedMessageRow.kind == MessageKind.PUBLIC.value,
                )
            )
        return _to_state(row) if row else None

    @observed_db("expire_messages")
    async def expire_messages(self, now: datetime) -> tuple[TrackedMessage, ...]:
        async with self.sessions.begin() as session:
            rows = (
                await session.scalars(
                    select(TrackedMessageRow).where(
                        TrackedMessageRow.active.is_(True),
                        TrackedMessageRow.expires_at.is_not(None),
                        TrackedMessageRow.expires_at <= now,
                    )
                )
            ).all()
            await session.execute(
                delete(TrackedMessageRow).where(
                    TrackedMessageRow.kind == MessageKind.REQUESTED.value,
                    (TrackedMessageRow.expires_at <= now) | TrackedMessageRow.active.is_(False),
                )
            )
            for row in rows:
                row.active = False
        return tuple(_to_state(row) for row in rows)

    @observed_db("deactivate_message")
    async def deactivate_message(self, message_id: int) -> None:
        async with self.sessions.begin() as session:
            row = await session.get(TrackedMessageRow, message_id)
            if row and row.kind == MessageKind.REQUESTED.value:
                await session.delete(row)
            elif row:
                row.active = False

    @asynccontextmanager
    async def public_post_lock(
        self, guild_id: int, channel_id: int, service_date: date
    ) -> AsyncIterator[None]:
        digest = hashlib.sha256(
            f"{guild_id}:{channel_id}:{service_date.isoformat()}".encode()
        ).digest()
        lock_id = int.from_bytes(digest[:8], signed=True)
        async with self.engine.connect() as connection:
            await connection.execute(text("SELECT pg_advisory_lock(:id)"), {"id": lock_id})
            try:
                yield
            finally:
                await connection.execute(text("SELECT pg_advisory_unlock(:id)"), {"id": lock_id})


def _state_values(state: TrackedMessage) -> dict[str, Any]:
    return {
        "message_id": state.message_id,
        "channel_id": state.channel_id,
        "guild_id": state.guild_id,
        "kind": state.kind.value,
        "service_date": state.service_date,
        "owner_user_id": state.owner_user_id,
        "owner_display_name": state.owner_display_name,
        "filters": [value.value for value in state.filters],
        "show_extra": state.show_extra,
        "render_hash": state.render_hash,
        "created_at": state.created_at,
        "expires_at": state.expires_at,
        "active": state.active,
    }


def _to_state(row: TrackedMessageRow) -> TrackedMessage:
    return TrackedMessage(
        message_id=row.message_id,
        channel_id=row.channel_id,
        guild_id=row.guild_id,
        kind=MessageKind(row.kind),
        service_date=row.service_date,
        owner_user_id=row.owner_user_id,
        owner_display_name=row.owner_display_name,
        filters=tuple(FilterKind(value) for value in row.filters),
        show_extra=row.show_extra,
        render_hash=row.render_hash,
        created_at=row.created_at,
        expires_at=row.expires_at,
        active=row.active,
    )


def _jsonable(value: dict[str, Any]) -> dict[str, Any]:
    return json.loads(json.dumps(value, default=lambda item: item.isoformat()))
