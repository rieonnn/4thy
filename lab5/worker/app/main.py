from __future__ import annotations

import asyncio
import json
import logging
import os
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any

import aio_pika
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert

from .database import SessionLocal, create_tables, engine
from .domain import calculate_operation
from .models import Account, Operation

logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO"),
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)
logger = logging.getLogger("loyalty.worker")

RABBITMQ_URL = os.getenv("RABBITMQ_URL", "amqp://loyalty:loyalty_secret@localhost:5672/")
OPERATIONS_EXCHANGE = "loyalty"
OPERATIONS_QUEUE = "operations"
OPERATIONS_ROUTING_KEY = "operation"
EVENTS_EXCHANGE = "loyalty.events"
NOTIFIER_QUEUE = "notifier.events"
ANALYTICS_QUEUE = "analytics.events"


def parse_datetime(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    # Для входного времени без часового пояса сохраняем указанное локальное
    # значение; aware datetime остаётся aware.
    return parsed


def event_from_row(row: Operation) -> dict[str, Any]:
    return {
        "operation_id": row.operation_id,
        "type": row.type,
        "customer_id": row.customer_id,
        "store_id": row.store_id,
        "status": row.status,
        "points_delta": row.points_delta,
        "balance_after": row.balance_after,
        "reject_reason": row.reject_reason,
        "processed_at": row.processed_at.isoformat(),
    }


async def process_operation(data: dict[str, Any]) -> dict[str, Any]:
    """Одна транзакция БД: счёт, доменный расчёт и запись результата.

    Повторная доставка того же operation_id не применяет баллы повторно:
    сохранённый результат используется повторно для публикации события.
    """
    operation_id = data["operation_id"]

    async with SessionLocal() as session:
        async with session.begin():
            existing = await session.get(Operation, operation_id)
            if existing is not None:
                return event_from_row(existing)

            # Создание счёта при первой обработанной операции. ON CONFLICT
            # делает этот шаг безопасным и при повторной попытке.
            await session.execute(
                pg_insert(Account)
                .values(customer_id=data["customer_id"], balance=0)
                .on_conflict_do_nothing(index_elements=[Account.customer_id])
            )
            account_result = await session.execute(
                select(Account)
                .where(Account.customer_id == data["customer_id"])
                .with_for_update()
            )
            account = account_result.scalar_one()
            current_balance = account.balance

            operation_type = data["type"]
            duplicate_purchase = False
            purchase_data = None
            already_returned = False

            if operation_type == "purchase":
                duplicate_purchase = (
                    await session.execute(
                        select(Operation.operation_id)
                        .where(
                            Operation.type == "purchase",
                            Operation.check_number == data["check_number"],
                            Operation.status == "applied",
                        )
                        .limit(1)
                    )
                ).first() is not None

            elif operation_type == "return":
                purchase_row = (
                    await session.execute(
                        select(Operation)
                        .where(
                            Operation.type == "purchase",
                            Operation.check_number == data["check_number"],
                            Operation.status == "applied",
                        )
                        .limit(1)
                    )
                ).scalar_one_or_none()

                if purchase_row is not None:
                    purchase_data = {
                        "customer_id": purchase_row.customer_id,
                        "points_delta": purchase_row.points_delta,
                    }

                already_returned = (
                    await session.execute(
                        select(Operation.operation_id)
                        .where(
                            Operation.type == "return",
                            Operation.check_number == data["check_number"],
                            Operation.status == "applied",
                        )
                        .limit(1)
                    )
                ).first() is not None

            decision = calculate_operation(
                data,
                current_balance,
                duplicate_purchase=duplicate_purchase,
                purchase=purchase_data,
                already_returned=already_returned,
            )

            if decision.status == "applied":
                account.balance = decision.balance_after

            occurred_at = parse_datetime(data["occurred_at"])
            processed_at = datetime.now(timezone.utc)
            row = Operation(
                operation_id=operation_id,
                type=operation_type,
                customer_id=data["customer_id"],
                store_id=data["store_id"],
                check_number=data["check_number"],
                amount=Decimal(str(data["amount"])) if data.get("amount") is not None else None,
                points_delta=decision.points_delta,
                balance_after=decision.balance_after,
                status=decision.status,
                reject_reason=decision.reject_reason,
                occurred_at=occurred_at,
                processed_at=processed_at,
            )
            session.add(row)
            await session.flush()
            event = event_from_row(row)

        # Выход из session.begin() означает, что транзакция уже зафиксирована.
        return event


async def declare_topology(channel: aio_pika.abc.AbstractChannel):
    operations_exchange = await channel.declare_exchange(
        OPERATIONS_EXCHANGE,
        aio_pika.ExchangeType.DIRECT,
        durable=True,
    )
    operations_queue = await channel.declare_queue(
        OPERATIONS_QUEUE,
        durable=True,
        arguments={"x-queue-type": "quorum"},
    )
    await operations_queue.bind(operations_exchange, routing_key=OPERATIONS_ROUTING_KEY)

    events_exchange = await channel.declare_exchange(
        EVENTS_EXCHANGE,
        aio_pika.ExchangeType.FANOUT,
        durable=True,
    )
    notifier_queue = await channel.declare_queue(
        NOTIFIER_QUEUE,
        durable=True,
        arguments={"x-queue-type": "quorum"},
    )
    analytics_queue = await channel.declare_queue(
        ANALYTICS_QUEUE,
        durable=True,
        arguments={"x-queue-type": "quorum"},
    )
    await notifier_queue.bind(events_exchange)
    await analytics_queue.bind(events_exchange)
    return operations_queue, events_exchange


async def publish_event(exchange: aio_pika.abc.AbstractExchange, event: dict[str, Any]) -> None:
    message = aio_pika.Message(
        body=json.dumps(event, ensure_ascii=False).encode("utf-8"),
        content_type="application/json",
        message_id=event["operation_id"],
        delivery_mode=aio_pika.DeliveryMode.PERSISTENT,
    )
    # fanout игнорирует routing_key; aio-pika требует передать аргумент.
    await exchange.publish(message, routing_key="", mandatory=True)


async def consume_operations(queue, events_exchange, channel) -> None:
    await channel.set_qos(prefetch_count=1)
    logger.info("Ожидание операций в очереди %s", OPERATIONS_QUEUE)

    async with queue.iterator() as messages:
        async for message in messages:
            try:
                data = json.loads(message.body.decode("utf-8"))
                event = await process_operation(data)
                # Сначала транзакция БД уже зафиксирована, затем подтверждается
                # публикация события, и только после этого ACK исходного сообщения.
                await publish_event(events_exchange, event)
                await message.ack()
                logger.info(
                    "Операция %s обработана: status=%s delta=%s balance=%s",
                    event["operation_id"],
                    event["status"],
                    event["points_delta"],
                    event["balance_after"],
                )
            except (UnicodeDecodeError, json.JSONDecodeError, KeyError, TypeError) as exc:
                logger.exception("Некорректное сообщение удалено из очереди: %s", exc)
                try:
                    await message.reject(requeue=False)
                except Exception:
                    logger.exception("Не удалось отклонить некорректное сообщение")
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("Ошибка обработки; сообщение будет возвращено в очередь")
                try:
                    await message.nack(requeue=True)
                except Exception:
                    logger.exception("Не удалось отправить NACK")


async def main() -> None:
    Path("/tmp/worker-ready").unlink(missing_ok=True)
    await create_tables()
    logger.info("Таблицы PostgreSQL проверены/созданы")

    connection = await aio_pika.connect_robust(RABBITMQ_URL)
    try:
        channel = await connection.channel(
            publisher_confirms=True,
            on_return_raises=True,
        )
        operations_queue, events_exchange = await declare_topology(channel)
        Path("/tmp/worker-ready").write_text("ready", encoding="utf-8")
        logger.info("Обменники и очереди RabbitMQ объявлены")
        try:
            await consume_operations(operations_queue, events_exchange, channel)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("Фоновая обработка worker завершилась с ошибкой")
            raise
    finally:
        await connection.close()
        await engine.dispose()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        logger.info("Worker остановлен")
