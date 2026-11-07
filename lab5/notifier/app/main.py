import asyncio
import json
import logging
import os
import random
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Any

import aio_pika
from fastapi import FastAPI, Query

logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO"),
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)
logger = logging.getLogger("loyalty.notifier")

RABBITMQ_URL = os.getenv("RABBITMQ_URL", "amqp://loyalty:loyalty_secret@localhost:5672/")
EVENTS_EXCHANGE = "loyalty.events"
NOTIFIER_QUEUE = "notifier.events"
MIN_DELAY_MS = int(os.getenv("MIN_DELAY_MS", "200"))
MAX_DELAY_MS = int(os.getenv("MAX_DELAY_MS", "1500"))
UNSUBSCRIBED = {
    customer_id.strip()
    for customer_id in os.getenv("UNSUBSCRIBED", "").split(",")
    if customer_id.strip()
}


async def consume_events(queue, state: dict[str, Any], channel) -> None:
    await channel.set_qos(prefetch_count=1)
    logger.info("Ожидание событий в очереди %s", NOTIFIER_QUEUE)

    async with queue.iterator() as messages:
        async for message in messages:
            try:
                event = json.loads(message.body.decode("utf-8"))
                state["received_events"] += 1
                customer_id = event["customer_id"]

                if customer_id in UNSUBSCRIBED:
                    logger.info(
                        "Уведомление не отправлено: покупатель %s отписался",
                        customer_id,
                    )
                else:
                    delay_ms = random.randint(MIN_DELAY_MS, MAX_DELAY_MS)
                    await asyncio.sleep(delay_ms / 1000)

                    if event["status"] == "rejected":
                        notification_text = (
                            f"Операция отклонена: {event['reject_reason']}"
                        )
                    elif event["type"] == "purchase":
                        notification_text = (
                            f"Начислено {abs(int(event['points_delta']))} баллов, "
                            f"баланс {event['balance_after']}"
                        )
                    else:
                        notification_text = (
                            f"Списано {abs(int(event['points_delta']))} баллов, "
                            f"баланс {event['balance_after']}"
                        )

                    notification = {
                        "operation_id": event["operation_id"],
                        "customer_id": customer_id,
                        "text": notification_text,
                        "sent_at": datetime.now(timezone.utc).isoformat(),
                    }
                    state["notifications"].append(notification)
                    state["sent_notifications"] += 1
                    logger.info(
                        "Уведомление покупателю %s: %s",
                        customer_id,
                        notification_text,
                    )

                # Событие подтверждается только после завершения обработки.
                await message.ack()
            except (UnicodeDecodeError, json.JSONDecodeError, KeyError, TypeError) as exc:
                logger.exception("Некорректное событие удалено из очереди: %s", exc)
                try:
                    await message.reject(requeue=False)
                except Exception:
                    logger.exception("Не удалось отклонить некорректное событие")
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("Ошибка обработки события; повторная доставка")
                try:
                    await message.nack(requeue=True)
                except Exception:
                    logger.exception("Не удалось отправить NACK")


async def guarded_consumer(queue, state: dict[str, Any], channel) -> None:
    try:
        await consume_events(queue, state, channel)
    except asyncio.CancelledError:
        raise
    except Exception:
        logger.exception("Фоновый получатель событий завершился с ошибкой")


@asynccontextmanager
async def lifespan(app: FastAPI):
    if MIN_DELAY_MS < 0 or MAX_DELAY_MS < MIN_DELAY_MS:
        raise ValueError("Требуется 0 <= MIN_DELAY_MS <= MAX_DELAY_MS")

    connection = await aio_pika.connect_robust(RABBITMQ_URL)
    channel = await connection.channel()
    exchange = await channel.declare_exchange(
        EVENTS_EXCHANGE,
        aio_pika.ExchangeType.FANOUT,
        durable=True,
    )
    queue = await channel.declare_queue(
        NOTIFIER_QUEUE,
        durable=True,
        arguments={"x-queue-type": "quorum"},
    )
    await queue.bind(exchange)

    state: dict[str, Any] = {
        "notifications": [],
        "received_events": 0,
        "sent_notifications": 0,
    }
    app.state.notifier_state = state
    consumer_task = asyncio.create_task(guarded_consumer(queue, state, channel))
    logger.info("Фоновый получатель событий запущен")

    try:
        yield
    finally:
        consumer_task.cancel()
        try:
            await consumer_task
        except asyncio.CancelledError:
            pass
        await connection.close()


app = FastAPI(
    title="Loyalty Notifier",
    description="Фоновая обработка событий и имитация уведомлений покупателям.",
    version="1.0.0",
    lifespan=lifespan,
)


@app.get("/notifications")
async def get_notifications(customer_id: str = Query(..., min_length=1)):
    state = app.state.notifier_state
    return [
        notification
        for notification in state["notifications"]
        if notification["customer_id"] == customer_id
    ]


@app.get("/stats")
async def get_stats():
    state = app.state.notifier_state
    return {
        "received_events": state["received_events"],
        "sent_notifications": state["sent_notifications"],
    }
