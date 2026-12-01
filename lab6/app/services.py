"""Business operations and validation rules for food orders."""

from __future__ import annotations

from decimal import Decimal
from typing import Iterable

from sqlalchemy import select

from app import db, events


class NotFound(Exception):
    """Requested restaurant, dish, or order does not exist."""


class TransitionNotAllowed(Exception):
    """The requested status transition is not valid."""


class OrderValidationError(Exception):
    """Order contents or cancellation reason violate domain rules."""


async def create_order(
    restaurant_id: int,
    customer_name: str,
    delivery_address: str,
    items: list[dict[str, int]],
) -> db.Order:
    if not customer_name.strip():
        raise OrderValidationError("Не указано имя клиента")
    if not delivery_address.strip():
        raise OrderValidationError("Не указан адрес доставки")
    if not 1 <= len(items) <= 10:
        raise OrderValidationError("Заказ должен содержать от 1 до 10 позиций")

    dish_ids = [int(item["dish_id"]) for item in items]
    if len(set(dish_ids)) != len(dish_ids):
        raise OrderValidationError("Одно блюдо не может повторяться в заказе")

    for item in items:
        quantity = int(item["quantity"])
        if not 1 <= quantity <= 20:
            raise OrderValidationError("Количество блюда должно быть от 1 до 20")

    async with db.SessionLocal() as session:
        restaurant = await session.get(db.Restaurant, restaurant_id)
        if restaurant is None:
            raise NotFound(f"Ресторан {restaurant_id} не найден")

        result = await session.scalars(select(db.Dish).where(db.Dish.id.in_(dish_ids)))
        dishes = {dish.id: dish for dish in result.all()}

        for dish_id in dish_ids:
            dish = dishes.get(dish_id)
            if dish is None:
                raise NotFound(f"Блюдо {dish_id} не найдено")
            if dish.restaurant_id != restaurant_id:
                raise OrderValidationError(
                    f"Блюдо {dish_id} не принадлежит выбранному ресторану"
                )

        total = Decimal("0.00")
        item_rows: list[db.OrderItem] = []
        order = db.Order(
            restaurant_id=restaurant_id,
            status=db.OrderStatus.CREATED,
            customer_name=customer_name.strip(),
            delivery_address=delivery_address.strip(),
            cancel_reason=None,
            total=Decimal("0.00"),
        )
        session.add(order)
        await session.flush()

        for item in items:
            dish = dishes[int(item["dish_id"])]
            quantity = int(item["quantity"])
            price = Decimal(dish.price)
            amount = (price * quantity).quantize(Decimal("0.01"))
            total += amount
            item_rows.append(
                db.OrderItem(
                    order_id=order.id,
                    dish_id=dish.id,
                    quantity=quantity,
                    price=price,
                    amount=amount,
                )
            )

        order.total = total.quantize(Decimal("0.01"))
        session.add_all(item_rows)
        await session.commit()
        await session.refresh(order)
        return order


async def _change_status(
    order_id: int,
    allowed_from: set[db.OrderStatus],
    new_status: db.OrderStatus,
    event_name: str,
) -> db.Order:
    async with db.SessionLocal() as session:
        order = await session.get(db.Order, order_id)
        if order is None:
            raise NotFound(f"Заказ {order_id} не найден")
        if order.status not in allowed_from:
            raise TransitionNotAllowed(
                f"Событие {event_name} недопустимо в состоянии {order.status.value}"
            )

        order.status = new_status
        await session.commit()
        await session.refresh(order)

    events.publish(events.OrderStatusChanged(order_id=order_id, status=new_status))
    return order


async def accept(order_id: int) -> db.Order:
    return await _change_status(
        order_id,
        {db.OrderStatus.CREATED},
        db.OrderStatus.ACCEPTED,
        "accept",
    )


async def mark_ready(order_id: int) -> db.Order:
    return await _change_status(
        order_id,
        {db.OrderStatus.ACCEPTED},
        db.OrderStatus.READY,
        "mark_ready",
    )


async def mark_delivered(order_id: int) -> db.Order:
    return await _change_status(
        order_id,
        {db.OrderStatus.READY},
        db.OrderStatus.DELIVERED,
        "mark_delivered",
    )


async def cancel(order_id: int, reason: str) -> db.Order:
    if not 3 <= len(reason.strip()) <= 200:
        raise OrderValidationError(
            "Причина отмены должна содержать от 3 до 200 символов"
        )
    async with db.SessionLocal() as session:
        order = await session.get(db.Order, order_id)
        if order is None:
            raise NotFound(f"Заказ {order_id} не найден")
        if order.status not in {db.OrderStatus.CREATED, db.OrderStatus.ACCEPTED}:
            raise TransitionNotAllowed(
                f"Событие cancel недопустимо в состоянии {order.status.value}"
            )
        order.status = db.OrderStatus.CANCELLED
        order.cancel_reason = reason.strip()
        await session.commit()
        await session.refresh(order)

    events.publish(
        events.OrderStatusChanged(
            order_id=order_id,
            status=db.OrderStatus.CANCELLED,
        )
    )
    return order
