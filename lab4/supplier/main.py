"""Заглушка авиапоставщика FastAPI."""
import asyncio
from datetime import date
import os
import random

from fastapi import FastAPI, HTTPException, Query

from app.flights import generate_flights

SUPPLIER_ID = int(os.getenv("SUPPLIER_ID", "1"))
MEAN_DELAY_MS = int(os.getenv("MEAN_DELAY_MS", "300"))
ERROR_500_PCT = float(os.getenv("ERROR_500_PCT", "5"))
SLOW_3S_PCT = float(os.getenv("SLOW_3S_PCT", "0"))
FLIGHTS_PER_DAY = 500

# Генерация содержимого рейсов использует отдельный детерминированный seed.
# Генератор случайных задержек и ошибок не привязан к нему.
_fault_rng = random.Random()

app = FastAPI(title=f"Supplier {SUPPLIER_ID}")


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/flights")
async def get_flights(flight_date: date = Query(alias="date")) -> dict:
    # Случай задержки и случай HTTP 500 выбираются независимо от данных рейсов.
    if _fault_rng.random() * 100 < SLOW_3S_PCT:
        delay_ms = 3000
    else:
        delay_ms = _fault_rng.uniform(
            MEAN_DELAY_MS * 0.7,
            MEAN_DELAY_MS * 1.3,
        )
    await asyncio.sleep(delay_ms / 1000)

    if _fault_rng.random() * 100 < ERROR_500_PCT:
        raise HTTPException(status_code=500, detail="Ошибка поставщика")

    flights = generate_flights(
        day=flight_date,
        carrier=f"SUPPLIER{SUPPLIER_ID}",
        count=FLIGHTS_PER_DAY,
    )
    return {"supplier": f"Поставщик {SUPPLIER_ID}", "date": flight_date.isoformat(), "flights": flights}
