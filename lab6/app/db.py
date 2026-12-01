"""Database models and data-access functions for laboratory work 6."""

from __future__ import annotations

import os
from datetime import datetime, timezone
from decimal import Decimal
from enum import Enum
from typing import Optional

from sqlalchemy import (
    DateTime,
    Enum as SAEnum,
    ForeignKey,
    Integer,
    Numeric,
    String,
    select,
)
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


DATABASE_URL = os.getenv(
    "DATABASE_URL",
    "postgresql+asyncpg://lr6:lr6pass@localhost:5432/lr6",
)
SQL_ECHO = os.getenv("SQL_ECHO", "true").strip().lower() in {"1", "true", "yes", "on"}

engine = create_async_engine(DATABASE_URL, echo=SQL_ECHO, pool_pre_ping=True)
SessionLocal = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


class OrderStatus(str, Enum):
    CREATED = "CREATED"
    ACCEPTED = "ACCEPTED"
    READY = "READY"
    DELIVERED = "DELIVERED"
    CANCELLED = "CANCELLED"


class Restaurant(Base):
    __tablename__ = "restaurants"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    address: Mapped[str] = mapped_column(String(500), nullable=False)


class Dish(Base):
    __tablename__ = "dishes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    restaurant_id: Mapped[int] = mapped_column(
        ForeignKey("restaurants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    price: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)


class Order(Base):
    __tablename__ = "orders"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    restaurant_id: Mapped[int] = mapped_column(
        ForeignKey("restaurants.id"), nullable=False, index=True
    )
    status: Mapped[OrderStatus] = mapped_column(
        SAEnum(OrderStatus, name="order_status", native_enum=False),
        nullable=False,
        default=OrderStatus.CREATED,
        index=True,
    )
    customer_name: Mapped[str] = mapped_column(String(200), nullable=False)
    delivery_address: Mapped[str] = mapped_column(String(500), nullable=False)
    cancel_reason: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    total: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
    )


class OrderItem(Base):
    __tablename__ = "order_items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    order_id: Mapped[int] = mapped_column(
        ForeignKey("orders.id", ondelete="CASCADE"), nullable=False, index=True
    )
    dish_id: Mapped[int] = mapped_column(ForeignKey("dishes.id"), nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    price: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)


async def create_tables() -> None:
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


async def get_restaurant(restaurant_id: int) -> Restaurant | None:
    async with SessionLocal() as session:
        return await session.get(Restaurant, restaurant_id)


async def get_dish(dish_id: int) -> Dish | None:
    async with SessionLocal() as session:
        return await session.get(Dish, dish_id)


async def get_order(order_id: int) -> Order | None:
    async with SessionLocal() as session:
        return await session.get(Order, order_id)


async def get_items(order_id: int) -> list[OrderItem]:
    async with SessionLocal() as session:
        result = await session.scalars(
            select(OrderItem).where(OrderItem.order_id == order_id).order_by(OrderItem.id)
        )
        return list(result.all())


async def list_dishes(restaurant_id: int) -> list[Dish]:
    async with SessionLocal() as session:
        result = await session.scalars(
            select(Dish).where(Dish.restaurant_id == restaurant_id).order_by(Dish.id)
        )
        return list(result.all())


async def get_restaurants(ids: list[int]) -> dict[int, Restaurant]:
    if not ids:
        return {}
    async with SessionLocal() as session:
        result = await session.scalars(select(Restaurant).where(Restaurant.id.in_(ids)))
        rows = result.all()
        return {row.id: row for row in rows}


async def get_dishes(ids: list[int]) -> dict[int, Dish]:
    if not ids:
        return {}
    async with SessionLocal() as session:
        result = await session.scalars(select(Dish).where(Dish.id.in_(ids)))
        rows = result.all()
        return {row.id: row for row in rows}


async def get_items_by_orders(order_ids: list[int]) -> dict[int, list[OrderItem]]:
    if not order_ids:
        return {}
    grouped: dict[int, list[OrderItem]] = {order_id: [] for order_id in order_ids}
    async with SessionLocal() as session:
        result = await session.scalars(
            select(OrderItem)
            .where(OrderItem.order_id.in_(order_ids))
            .order_by(OrderItem.order_id, OrderItem.id)
        )
        for row in result.all():
            grouped.setdefault(row.order_id, []).append(row)
    return grouped


async def list_orders(status: OrderStatus | None = None) -> list[Order]:
    statement = select(Order)
    if status is not None:
        statement = statement.where(Order.status == status)
    statement = statement.order_by(Order.created_at.desc())
    async with SessionLocal() as session:
        result = await session.scalars(statement)
        return list(result.all())


async def list_restaurants() -> list[Restaurant]:
    async with SessionLocal() as session:
        result = await session.scalars(select(Restaurant).order_by(Restaurant.id))
        return list(result.all())


async def dispose_engine() -> None:
    await engine.dispose()
