"""Create the sample data required by laboratory work 6."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from sqlalchemy import text

from app import db


RESTAURANT_NAMES = [
    "Итальянская кухня",
    "Восточная кухня",
    "Домашняя кухня",
    "Пиццерия",
    "Суши-бар",
]
DISH_NAMES = [
    "Суп дня",
    "Салат овощной",
    "Паста",
    "Рис с овощами",
    "Курица запечённая",
    "Рыба с гарниром",
    "Пицца классическая",
    "Бургер",
    "Десерт дня",
    "Напиток",
]
STATUSES = [
    db.OrderStatus.CREATED,
    db.OrderStatus.ACCEPTED,
    db.OrderStatus.READY,
    db.OrderStatus.DELIVERED,
    db.OrderStatus.CANCELLED,
]


async def seed_database() -> None:
    await db.create_tables()
    async with db.SessionLocal() as session:
        await session.execute(
            text("TRUNCATE TABLE order_items, orders, dishes, restaurants RESTART IDENTITY CASCADE")
        )

        restaurants = [
            db.Restaurant(
                name=name,
                address=f"Новосибирск, ул. Центральная, {index + 1}",
            )
            for index, name in enumerate(RESTAURANT_NAMES)
        ]
        session.add_all(restaurants)
        await session.flush()

        dishes_by_restaurant: dict[int, list[db.Dish]] = {}
        all_dishes: list[db.Dish] = []
        for restaurant_index, restaurant in enumerate(restaurants):
            dishes = [
                db.Dish(
                    restaurant_id=restaurant.id,
                    name=f"{dish_name} №{restaurant_index + 1}",
                    price=Decimal(150 + dish_index * 45 + restaurant_index * 10).quantize(
                        Decimal("0.01")
                    ),
                )
                for dish_index, dish_name in enumerate(DISH_NAMES)
            ]
            session.add_all(dishes)
            dishes_by_restaurant[restaurant.id] = dishes
            all_dishes.extend(dishes)
        await session.flush()

        now = datetime.now(timezone.utc)
        orders: list[db.Order] = []
        planned_items: list[tuple[int, int, int, Decimal, Decimal]] = []
        for index in range(100):
            restaurant = restaurants[index % len(restaurants)]
            dishes = dishes_by_restaurant[restaurant.id]
            selected = [dishes[index % 10], dishes[(index + 3) % 10]]
            quantities = [1 + (index % 3), 1 + ((index + 1) % 4)]
            total = sum(
                (Decimal(dish.price) * quantity for dish, quantity in zip(selected, quantities)),
                Decimal("0.00"),
            ).quantize(Decimal("0.01"))
            status = STATUSES[index % len(STATUSES)]
            order = db.Order(
                restaurant_id=restaurant.id,
                status=status,
                customer_name=f"Клиент {index + 1}",
                delivery_address=f"Новосибирск, ул. Тестовая, {index + 1}",
                cancel_reason=(
                    "Отмена клиентом: изменились планы"
                    if status == db.OrderStatus.CANCELLED
                    else None
                ),
                total=total,
                created_at=now - timedelta(minutes=index * 7),
            )
            orders.append(order)
            session.add(order)
            for dish, quantity in zip(selected, quantities):
                price = Decimal(dish.price)
                amount = (price * quantity).quantize(Decimal("0.01"))
                planned_items.append((index, dish.id, quantity, price, amount))

        await session.flush()
        item_rows = [
            db.OrderItem(
                order_id=orders[order_index].id,
                dish_id=dish_id,
                quantity=quantity,
                price=price,
                amount=amount,
            )
            for order_index, dish_id, quantity, price, amount in planned_items
        ]
        session.add_all(item_rows)
        await session.commit()

    print("База данных заполнена: 5 ресторанов, 50 блюд, 100 заказов.")
    print("Созданы заказы во всех состояниях: CREATED, ACCEPTED, READY, DELIVERED, CANCELLED.")


async def main() -> None:
    try:
        await seed_database()
    finally:
        await db.dispose_engine()


if __name__ == "__main__":
    asyncio.run(main())
