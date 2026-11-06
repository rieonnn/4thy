"""Общая синхронная логика поиска, используемая задачами 3.3 и 4.1."""
from datetime import date
from time import monotonic, sleep

import requests
from fastapi import HTTPException
from sqlalchemy import create_engine

from app.db import metadata, select_flights_for_day
from app.flights import build_routes
from app.settings import (
    DATABASE_URL,
    RETRY_DELAY_SECONDS,
    SUPPLIER_NAMES,
    SUPPLIER_TIMEOUT_SECONDS,
    SUPPLIER_URLS,
)

_engine = None


def _get_engine():
    """Создаёт синхронный движок при первом обращении к БД."""
    global _engine
    if _engine is None:
        _engine = create_engine(DATABASE_URL, pool_pre_ping=True)
    return _engine


def _fetch_supplier_sync(
    session: requests.Session,
    base_url: str,
    flight_date: date,
) -> tuple[list[dict], bool]:
    """Один поставщик: не более двух секунд и максимум один повтор."""
    deadline = monotonic() + SUPPLIER_TIMEOUT_SECONDS
    params = {"date": flight_date.isoformat()}

    for attempt in range(2):
        remaining = deadline - monotonic()
        if remaining <= 0:
            return [], False
        try:
            response = session.get(
                f"{base_url}/flights",
                params=params,
                timeout=remaining,
            )
            response.raise_for_status()
            payload = response.json()
            if monotonic() > deadline:
                return [], False
            return payload.get("flights", []), True
        except requests.Timeout:
            # Неуспевший ответ исключается; повтор не помещается за пределы 2 с.
            return [], False
        except (requests.RequestException, ValueError):
            if attempt == 1:
                return [], False
            remaining = deadline - monotonic()
            if remaining <= RETRY_DELAY_SECONDS:
                return [], False
            sleep(RETRY_DELAY_SECONDS)

    return [], False


def search_sync(origin: str, destination: str, flight_date: date) -> dict:
    """Выполняет синхронное чтение БД, затем последовательный опрос поставщиков."""
    started = monotonic()
    try:
        with _get_engine().connect() as connection:
            own_flights = select_flights_for_day(connection, flight_date)
    except Exception as error:
        raise HTTPException(
            status_code=503,
            detail="Не удалось прочитать собственную базу расписания",
        ) from error

    all_flights = list(own_flights)
    unavailable: list[str] = []
    with requests.Session() as session:
        for name, url in zip(SUPPLIER_NAMES, SUPPLIER_URLS):
            supplier_flights, succeeded = _fetch_supplier_sync(
                session,
                url,
                flight_date,
            )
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
