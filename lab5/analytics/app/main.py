import asyncio
import json
import logging
import os
from contextlib import asynccontextmanager
from typing import Any

import aio_pika
from fastapi import FastAPI, HTTPException

logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO"),
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)
logger = logging.getLogger("loyalty.analytics")

RABBITMQ_URL = os.getenv("RABBITMQ_URL", "amqp://loyalty:loyalty_secret@localhost:5672/")
EVENTS_EXCHANGE = "loyalty.events"
ANALYTICS_QUEUE = "analytics.events"


def empty_store_stats(store_id: str) -> dict[str, Any]:
    return {
        "store_id": store_id,
        "purchase_count": 0,
        "return_count": 0,
        "redeem_count": 0,
        "rejected_count": 0,
        "points_earned": 0,
        "points_returned": 0,
        "points_redeemed": 0,
    }


async def consume_events(queue, state: dict[str, Any], channel) -> None:
    await channel.set_qos(prefetch_count=1)
    logger.info("Ожидание событий в очереди %s", ANALYTICS_QUEUE)

    async with queue.iterator() as messages:
        async for message in messages:
            try:
                event = json.loads(message.body.decode("utf-8"))
                store_id = event["store_id"]
                store = state["stores"].setdefault(
                    store_id,
                    empty_store_stats(store_id),
                )
                state["received_events"] += 1

                if event["status"] == "rejected":
                    store["rejected_count"] += 1
                else:
                    points_delta = int(event["points_delta"])
                    operation_type = event["type"]
                    if operation_type == "purchase":
                        store["purchase_count"] += 1
                        store["points_earned"] += abs(points_delta)
                    elif operation_type == "return":
                        store["return_count"] += 1
                        store["points_returned"] += abs(points_delta)
                    elif operation_type == "redeem":
                        store["redeem_count"] += 1
                        store["points_redeemed"] += abs(points_delta)
                    else:
                        raise ValueError(f"Неизвестный тип операции: {operation_type!r}")

                # ACK отправляется после изменения статистики в памяти.
                await message.ack()
            except (UnicodeDecodeError, json.JSONDecodeError, KeyError, TypeError, ValueError) as exc:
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
    connection = await aio_pika.connect_robust(RABBITMQ_URL)
    channel = await connection.channel()
    exchange = await channel.declare_exchange(
        EVENTS_EXCHANGE,
        aio_pika.ExchangeType.FANOUT,
        durable=True,
    )
    queue = await channel.declare_queue(
        ANALYTICS_QUEUE,
        durable=True,
        arguments={"x-queue-type": "quorum"},
    )
    await queue.bind(exchange)

    state: dict[str, Any] = {"stores": {}, "received_events": 0}
    app.state.analytics_state = state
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
    title="Loyalty Analytics",
    description="Сбор статистики операций по магазинам сети.",
    version="1.0.0",
    lifespan=lifespan,
)


@app.get("/stores")
async def get_stores():
    state = app.state.analytics_state
    return [state["stores"][store_id] for store_id in sorted(state["stores"])]


@app.get("/stores/{store_id}")
async def get_store(store_id: str):
    state = app.state.analytics_state
    store = state["stores"].get(store_id)
    if store is None:
        raise HTTPException(status_code=404, detail="По магазину ещё нет событий")
    return store


@app.get("/stats")
async def get_stats():
    return {"received_events": app.state.analytics_state["received_events"]}
