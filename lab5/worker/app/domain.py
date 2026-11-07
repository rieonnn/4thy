"""Чистые доменные правила: модуль не зависит от aio-pika и SQLAlchemy."""

from dataclasses import dataclass
from decimal import Decimal, ROUND_DOWN
from typing import Any


@dataclass(frozen=True)
class Decision:
    status: str
    points_delta: int
    balance_after: int
    reject_reason: str | None


def calculate_operation(
    operation: dict[str, Any],
    current_balance: int,
    *,
    duplicate_purchase: bool = False,
    purchase: dict[str, Any] | None = None,
    already_returned: bool = False,
) -> Decision:
    """Рассчитывает результат одной операции по правилам методички.

    Приоритет проверок для возврата и оплаты баллами соответствует порядку
    причин отказа в таблице 3.
    """
    operation_type = operation["type"]

    if operation_type == "purchase":
        if duplicate_purchase:
            return Decision("rejected", 0, current_balance, "duplicate_purchase")

        amount = Decimal(str(operation["amount"]))
        earned = int((amount * Decimal("0.05")).to_integral_value(rounding=ROUND_DOWN))
        return Decision("applied", earned, current_balance + earned, None)

    if operation_type == "return":
        if purchase is None:
            return Decision("rejected", 0, current_balance, "purchase_not_found")
        if purchase["customer_id"] != operation["customer_id"]:
            return Decision("rejected", 0, current_balance, "customer_mismatch")
        if already_returned:
            return Decision("rejected", 0, current_balance, "already_returned")

        points_to_revoke = int(purchase["points_delta"])
        return Decision("applied", -points_to_revoke, current_balance - points_to_revoke, None)

    if operation_type == "redeem":
        amount = Decimal(str(operation["amount"]))
        points = int(operation["points"])

        # Сначала проверяется лимит 30%, затем достаточность баланса.
        if Decimal(points) > amount * Decimal("0.30"):
            return Decision("rejected", 0, current_balance, "limit_exceeded")
        if points > current_balance:
            return Decision("rejected", 0, current_balance, "insufficient_balance")
        return Decision("applied", -points, current_balance - points, None)

    raise ValueError(f"Неизвестный тип операции: {operation_type!r}")
