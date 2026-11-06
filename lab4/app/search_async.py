"""Задача 4.2: полностью асинхронный поиск."""
from contextlib import asynccontextmanager
from datetime import date, datetime, time, timedelta
from time import monotonic

import asyncio
import httpx
from fastapi import FastAPI, HTTPException, Query, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import create_async_engine

from app.db import flights
from app.flights import build_routes
from app.settings import (
    ASYNC_DATABASE_URL,
    RETRY_DELAY_SECONDS,
    SUPPLIER_NAMES,
    SUPPLIER_TIMEOUT_SECONDS,
    SUPPLIER_URLS,
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Создаёт HTTP-клиент и async-движок один раз при запуске приложения."""
    app.state.http_client = httpx.AsyncClient(
        timeout=None,
        limits=httpx.Limits(max_connections=100, max_keepalive_connections=20),
    )
    app.state.db_engine = create_async_engine(
        ASYNC_DATABASE_URL,
        pool_pre_ping=True,
    )
    try:
        yield
    finally:
        await app.state.http_client.aclose()
        await app.state.db_engine.dispose()


app = FastAPI(title="Flight search - asynchronous", lifespan=lifespan)


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


async def _load_own_flights(engine, flight_date: date) -> list[dict]:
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
    async with engine.connect() as connection:
        result = await connection.execute(statement)
        return [dict(row._mapping) for row in result]


async def _fetch_supplier(
    client: httpx.AsyncClient,
    base_url: str,
    flight_date: date,
) -> tuple[list[dict], bool]:
    """Один поставщик с общим двухсекундным лимитом и одной повторной попыткой."""
    try:
        async with asyncio.timeout(SUPPLIER_TIMEOUT_SECONDS):
            for attempt in range(2):
                try:
                    response = await client.get(
                        f"{base_url}/flights",
                        params={"date": flight_date.isoformat()},
                    )
                    response.raise_for_status()
                    return response.json().get("flights", []), True
                except (httpx.HTTPError, ValueError):
                    if attempt == 1:
                        return [], False
                    await asyncio.sleep(RETRY_DELAY_SECONDS)
    except TimeoutError:
        return [], False
    return [], False


@app.get("/search")
async def search(
    request: Request,
    origin: str,
    destination: str,
    flight_date: date = Query(alias="date"),
) -> dict:
    started = monotonic()
    client: httpx.AsyncClient = request.app.state.http_client
    engine = request.app.state.db_engine

    # Чтение БД и три обращения к поставщикам выполняются одновременно.
    operations = [
        _load_own_flights(engine, flight_date),
        *[
            _fetch_supplier(client, url, flight_date)
            for url in SUPPLIER_URLS
        ],
    ]
    results = await asyncio.gather(*operations, return_exceptions=True)

    own_result = results[0]
    if isinstance(own_result, Exception):
        raise HTTPException(
            status_code=503,
            detail="Не удалось прочитать собственную базу расписания",
        ) from own_result

    own_flights = own_result
    all_flights = list(own_flights)
    unavailable: list[str] = []

    for name, result in zip(SUPPLIER_NAMES, results[1:]):
        if isinstance(result, Exception):
            unavailable.append(name)
            continue
        supplier_flights, succeeded = result
        if succeeded:
            all_flights.extend(supplier_flights)
        else:
            unavailable.append(name)

    if len(unavailable) == len(SUPPLIER_NAMES) and not own_flights:
        raise HTTPException(
            status_code=503,
            detail="Поиск временно недоступен: нет рейсов в БД и не ответили поставщики",
        )

    routes = build_routes(all_flights, origin, destination, flight_date, limit=20)
    elapsed_ms = (monotonic() - started) * 1000
    return {
        "routes": routes,
        "unavailable_suppliers": unavailable,
        "processing_time_ms": round(elapsed_ms, 3),
    }
