import os

from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from .models import Base

DATABASE_URL = os.getenv(
    "DATABASE_URL",
    "postgresql+asyncpg://loyalty:loyalty_secret@localhost:5432/loyalty",
)

engine = create_async_engine(DATABASE_URL, pool_pre_ping=True)
SessionLocal = async_sessionmaker(engine, expire_on_commit=False)


async def create_tables() -> None:
    """Создаёт таблицы автоматически при запуске worker."""
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
