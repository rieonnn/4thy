"""Настройки сервиса поиска."""
import os

DATABASE_URL = os.getenv(
    "DATABASE_URL",
    "postgresql+psycopg://postgres:postgres@db:5432/flights",
)
ASYNC_DATABASE_URL = os.getenv(
    "ASYNC_DATABASE_URL",
    "postgresql+asyncpg://postgres:postgres@db:5432/flights",
)
SUPPLIER_URLS = [
    os.getenv("SUPPLIER_1_URL", "http://supplier1:8001"),
    os.getenv("SUPPLIER_2_URL", "http://supplier2:8002"),
    os.getenv("SUPPLIER_3_URL", "http://supplier3:8003"),
]
SUPPLIER_NAMES = ["Поставщик 1", "Поставщик 2", "Поставщик 3"]
SUPPLIER_TIMEOUT_SECONDS = 2.0
RETRY_DELAY_SECONDS = 0.2
