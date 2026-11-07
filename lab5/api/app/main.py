import logging
import os
from contextlib import asynccontextmanager
from typing import Any

import aio_pika
from fastapi import FastAPI, HTTPException, Query, status
from sqlalchemy import select, text

from .database import SessionLocal, engine
from .models import Account, Operation
from .schemas import OperationIn

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("loyalty.api")

RABBITMQ_URL = os.getenv("RABBITMQ_URL", "amqp://loyalty:loyalty_secret@localhost:5672/")
OPERATIONS_EXCHANGE = "loyalty"
OPERATIONS_QUEUE = "operations"
OPERATIONS_ROUTING_KEY = "operation"


@asynccontextmanager
async def lifespan(app: FastAPI):
    connection = await aio_pika.connect_robust(RABBITMQ_URL)
    channel = await connection.channel(
        publisher_confirms=True,
        on_return_raises=True,
    )
    exchange = await channel.declare_exchange(
        OPERATIONS_EXCHANGE,
        aio_pika.ExchangeType.DIRECT,
        durable=True,
    )
    queue = await channel.declare_queue(
        OPERATIONS_QUEUE,
        durable=True,
        arguments={"x-queue-type": "quorum"},
    )
    await queue.bind(exchange, routing_key=OPERATIONS_ROUTING_KEY)

    app.state.rabbit_connection = connection
    app.state.rabbit_channel = channel
    app.state.operations_exchange = exchange
    try:
        yield
    finally:
        await connection.close()
        await engine.dispose()


app = FastAPI(
    title="Loyalty API",
    description="Приём операций касс и выдача результатов бонусной программы.",
    version="1.0.0",
    lifespan=lifespan,
)


def operation_result(row: Operation) -> dict[str, Any]:
    return {
        "operation_id": row.operation_id,
        "status": row.status,
        "points_delta": row.points_delta,
        "balance_after": row.balance_after,
        "reject_reason": row.reject_reason,
    }


def operation_history_item(row: Operation) -> dict[str, Any]:
    return {
        "operation_id": row.operation_id,
        "type": row.type,
        "store_id": row.store_id,
        "check_number": row.check_number,
        "amount": str(row.amount) if row.amount is not None else None,
        "points_delta": row.points_delta,
        "balance_after": row.balance_after,
        "status": row.status,
        "reject_reason": row.reject_reason,
        "occurred_at": row.occurred_at.isoformat(),
        "processed_at": row.processed_at.isoformat(),
    }


@app.post("/operations", status_code=status.HTTP_202_ACCEPTED)
async def create_operation(payload: OperationIn):
    message = aio_pika.Message(
        body=payload.model_dump_json(exclude_unset=True).encode("utf-8"),
        content_type="application/json",
        message_id=payload.operation_id,
        delivery_mode=aio_pika.DeliveryMode.PERSISTENT,
    )
    try:
        # При publisher_confirms=True await завершается после подтверждения брокера.
        await app.state.operations_exchange.publish(
            message,
            routing_key=OPERATIONS_ROUTING_KEY,
            mandatory=True,
        )
    except Exception as exc:
        logger.exception("Не удалось опубликовать операцию %s", payload.operation_id)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Брокер сообщений не подтвердил публикацию операции",
        ) from exc

    return {"operation_id": payload.operation_id}


@app.get("/operations/{operation_id}")
async def get_operation(operation_id: str):
    async with SessionLocal() as session:
        row = await session.get(Operation, operation_id)
        if row is None:
            raise HTTPException(status_code=404, detail="Операция ещё не обработана")
        return operation_result(row)


@app.get("/accounts/{customer_id}")
async def get_account(customer_id: str):
    async with SessionLocal() as session:
        account = await session.get(Account, customer_id)
        if account is None:
            raise HTTPException(status_code=404, detail="Счёт покупателя не найден")

        result = await session.execute(
            select(Operation)
            .where(Operation.customer_id == customer_id)
            .order_by(Operation.processed_at.desc(), Operation.operation_id.desc())
            .limit(20)
        )
        operations = result.scalars().all()

        return {
            "customer_id": account.customer_id,
            "balance": account.balance,
            "operations": [operation_history_item(row) for row in operations],
        }


@app.get("/health")
async def health():
    try:
        async with engine.connect() as connection:
            await connection.execute(text("SELECT 1"))

        # Обращение к брокеру проверяет не только наличие объекта соединения,
        # но и возможность выполнить AMQP-команду.
        await app.state.rabbit_channel.declare_exchange(
            OPERATIONS_EXCHANGE,
            aio_pika.ExchangeType.DIRECT,
            durable=True,
        )
        return {"status": "ok", "database": "ok", "rabbitmq": "ok"}
    except Exception as exc:
        logger.exception("Проверка health завершилась ошибкой")
        raise HTTPException(
            status_code=503,
            detail={"status": "unavailable", "reason": str(exc)},
        ) from exc
