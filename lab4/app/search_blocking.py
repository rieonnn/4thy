"""Задача 3.3: синхронные функции def и блокирующие requests/SQLAlchemy."""
from datetime import date

from fastapi import FastAPI, Query

from app.search_service import search_sync

app = FastAPI(title="Flight search - synchronous")


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/search")
def search(
    origin: str,
    destination: str,
    flight_date: date = Query(alias="date"),
) -> dict:
    return search_sync(origin, destination, flight_date)
