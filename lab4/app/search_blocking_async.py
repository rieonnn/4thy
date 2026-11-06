"""Задача 4.1: async def при сохранении блокирующей логики."""
from datetime import date

from fastapi import FastAPI, Query

from app.search_service import search_sync

app = FastAPI(title="Flight search - async handler with blocking I/O")


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/search")
async def search(
    origin: str,
    destination: str,
    flight_date: date = Query(alias="date"),
) -> dict:
    # search_sync содержит requests, синхронный SQLAlchemy и time.sleep.
    # Эти вызовы блокируют event loop, так как внутри нет await.
    return search_sync(origin, destination, flight_date)
