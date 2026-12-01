"""GraphQL schema, query and mutation resolvers, DataLoaders and subscription."""

from __future__ import annotations

import logging
from datetime import datetime
from decimal import Decimal
from typing import AsyncGenerator

import strawberry
from graphql import GraphQLError
from strawberry.dataloader import DataLoader
from strawberry.types import Info

from app import db, events, services

log = logging.getLogger(__name__)
OrderStatus = strawberry.enum(db.OrderStatus)


@strawberry.type
class Restaurant:
    id: strawberry.ID
    name: str
    address: str

    @strawberry.field
    async def dishes(self, info: Info) -> list[Dish]:
        rows = await db.list_dishes(int(self.id))
        return [to_dish(row) for row in rows]


@strawberry.type
class Dish:
    id: strawberry.ID
    name: str
    price: Decimal
    restaurant_id: strawberry.Private[int]

    @strawberry.field
    async def restaurant(self, info: Info) -> Restaurant:
        row = await info.context["restaurants"].load(self.restaurant_id)
        if row is None:
            raise GraphQLError(
                "Ресторан не найден", extensions={"code": "NOT_FOUND"}
            )
        return to_restaurant(row)


@strawberry.type
class OrderItem:
    quantity: int
    price: Decimal
    amount: Decimal
    dish_id: strawberry.Private[int]

    @strawberry.field
    async def dish(self, info: Info) -> Dish:
        row = await info.context["dishes"].load(self.dish_id)
        if row is None:
            raise GraphQLError("Блюдо не найдено", extensions={"code": "NOT_FOUND"})
        return to_dish(row)


@strawberry.type
class Order:
    id: strawberry.ID
    status: OrderStatus
    total: Decimal
    created_at: datetime
    customer_name: str
    delivery_address: str
    cancel_reason: str | None
    restaurant_id: strawberry.Private[int]

    @strawberry.field
    async def restaurant(self, info: Info) -> Restaurant:
        row = await info.context["restaurants"].load(self.restaurant_id)
        if row is None:
            raise GraphQLError(
                "Ресторан не найден", extensions={"code": "NOT_FOUND"}
            )
        return to_restaurant(row)

    @strawberry.field
    async def items(self, info: Info) -> list[OrderItem]:
        rows = await info.context["items"].load(int(self.id))
        return [to_order_item(row) for row in rows]


def to_restaurant(row: db.Restaurant) -> Restaurant:
    return Restaurant(
        id=strawberry.ID(str(row.id)),
        name=row.name,
        address=row.address,
    )


def to_dish(row: db.Dish) -> Dish:
    return Dish(
        id=strawberry.ID(str(row.id)),
        name=row.name,
        price=Decimal(row.price),
        restaurant_id=row.restaurant_id,
    )


def to_order_item(row: db.OrderItem) -> OrderItem:
    return OrderItem(
        quantity=row.quantity,
        price=Decimal(row.price),
        amount=Decimal(row.amount),
        dish_id=row.dish_id,
    )


def to_order(
    row: db.Order,
    status_override: db.OrderStatus | None = None,
) -> Order:
    return Order(
        id=strawberry.ID(str(row.id)),
        status=status_override or row.status,
        total=Decimal(row.total),
        created_at=row.created_at,
        customer_name=row.customer_name,
        delivery_address=row.delivery_address,
        cancel_reason=row.cancel_reason,
        restaurant_id=row.restaurant_id,
    )


async def load_restaurants(ids: list[int]) -> list[db.Restaurant | None]:
    found = await db.get_restaurants(ids)
    return [found.get(key) for key in ids]


async def load_dishes(ids: list[int]) -> list[db.Dish | None]:
    found = await db.get_dishes(ids)
    return [found.get(key) for key in ids]


async def load_items(order_ids: list[int]) -> list[list[db.OrderItem]]:
    found = await db.get_items_by_orders(order_ids)
    return [found.get(key, []) for key in order_ids]


async def get_context() -> dict:
    """Create fresh request-scoped DataLoaders for each GraphQL operation."""
    return {
        "restaurants": DataLoader(load_fn=load_restaurants),
        "dishes": DataLoader(load_fn=load_dishes),
        "items": DataLoader(load_fn=load_items),
    }


async def call(operation):
    """Translate domain exceptions into GraphQL errors with stable codes."""
    error_codes = {
        services.NotFound: "NOT_FOUND",
        services.TransitionNotAllowed: "TRANSITION_NOT_ALLOWED",
        services.OrderValidationError: "VALIDATION_ERROR",
    }
    try:
        return await operation
    except tuple(error_codes) as exc:
        raise GraphQLError(
            str(exc), extensions={"code": error_codes[type(exc)]}
        ) from exc
    except Exception as exc:
        log.exception("Ошибка при выполнении операции GraphQL")
        raise GraphQLError(
            "Internal error", extensions={"code": "INTERNAL_ERROR"}
        ) from exc


@strawberry.input
class CreateOrderItemInput:
    dish_id: strawberry.ID
    quantity: int


@strawberry.input
class CreateOrderInput:
    restaurant_id: strawberry.ID
    customer_name: str
    delivery_address: str
    items: list[CreateOrderItemInput]


@strawberry.type
class Query:
    @strawberry.field
    async def order(self, id: strawberry.ID) -> Order | None:
        row = await db.get_order(int(id))
        return to_order(row) if row is not None else None

    @strawberry.field
    async def orders(
        self, status: OrderStatus | None = None
    ) -> list[Order]:
        rows = await db.list_orders(status)
        return [to_order(row) for row in rows]

    @strawberry.field
    async def restaurants(self) -> list[Restaurant]:
        rows = await db.list_restaurants()
        return [to_restaurant(row) for row in rows]


@strawberry.type
class Mutation:
    @strawberry.mutation
    async def create_order(self, input: CreateOrderInput) -> Order | None:
        items = [
            {"dish_id": int(item.dish_id), "quantity": item.quantity}
            for item in input.items
        ]
        row = await call(
            services.create_order(
                restaurant_id=int(input.restaurant_id),
                customer_name=input.customer_name,
                delivery_address=input.delivery_address,
                items=items,
            )
        )
        return to_order(row)

    @strawberry.mutation
    async def accept_order(self, id: strawberry.ID) -> Order | None:
        return to_order(await call(services.accept(int(id))))

    @strawberry.mutation
    async def mark_order_ready(self, id: strawberry.ID) -> Order | None:
        return to_order(await call(services.mark_ready(int(id))))

    @strawberry.mutation
    async def mark_order_delivered(self, id: strawberry.ID) -> Order | None:
        return to_order(await call(services.mark_delivered(int(id))))

    @strawberry.mutation
    async def cancel_order(
        self, id: strawberry.ID, reason: str
    ) -> Order | None:
        return to_order(await call(services.cancel(int(id), reason)))


FINAL_STATES = {db.OrderStatus.DELIVERED, db.OrderStatus.CANCELLED}


@strawberry.type
class Subscription:
    @strawberry.subscription
    async def order_status_changed(
        self, order_id: strawberry.ID
    ) -> AsyncGenerator[Order, None]:
        oid = int(order_id)
        queue = events.subscribe(oid)
        try:
            # Register first, then read the current state, so a change cannot
            # be missed between the initial read and queue registration.
            row = await db.get_order(oid)
            if row is None:
                raise GraphQLError(
                    f"Заказ {oid} не найден", extensions={"code": "NOT_FOUND"}
                )

            yield to_order(row)
            status = row.status

            while status not in FINAL_STATES:
                event = await queue.get()
                status = event.status
                row = await db.get_order(oid)
                if row is None:
                    raise GraphQLError(
                        f"Заказ {oid} не найден", extensions={"code": "NOT_FOUND"}
                    )
                # The status comes from the event, not from the latest DB row,
                # so fast transitions do not hide intermediate states.
                yield to_order(row, status_override=event.status)
        finally:
            events.unsubscribe(oid, queue)


schema = strawberry.Schema(
    query=Query,
    mutation=Mutation,
    subscription=Subscription,
)
