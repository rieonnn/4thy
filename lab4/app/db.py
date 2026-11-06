"""Схема PostgreSQL и функции чтения собственной базы рейсов."""
from datetime import date, datetime, time, timedelta
from decimal import Decimal
import os

from sqlalchemy import (
    Column,
    DateTime,
    Index,
    Integer,
    MetaData,
    Numeric,
    String,
    Table,
    UniqueConstraint,
    create_engine,
    select,
)
from sqlalchemy.engine import Engine

from app.settings import DATABASE_URL

metadata = MetaData()

flights = Table(
    "flights",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("carrier", String(40), nullable=False),
    Column("flight_number", String(20), nullable=False),
    Column("origin", String(3), nullable=False),
    Column("destination", String(3), nullable=False),
    Column("departure", DateTime(timezone=False), nullable=False),
    Column("arrival", DateTime(timezone=False), nullable=False),
    Column("price", Numeric(10, 2), nullable=False),
    UniqueConstraint(
        "carrier", "flight_number", "departure", name="uq_flight_identity"
    ),
)
Index("ix_flights_departure", flights.c.departure)


def make_sync_engine(url: str | None = None) -> Engine:
    """Создаёт синхронный движок SQLAlchemy для psycopg."""
    return create_engine(url or DATABASE_URL, pool_pre_ping=True)


def select_flights_for_day(connection, flight_date: date) -> list[dict]:
    """Читает рейсы, вылетающие в указанную дату."""
    start = datetime.combine(flight_date, time.min)
    end = start + timedelta(days=1)
    statement = (
        select(
            flights.c.carrier,
            flights.c.flight_number,
            flights.c.origin,
            flights.c.destination,
            flights.c.departure,
            flights.c.arrival,
            flights.c.price,
        )
        .where(flights.c.departure >= start, flights.c.departure < end)
        .order_by(flights.c.departure)
    )
    return [dict(row._mapping) for row in connection.execute(statement).all()]
