from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, StrictInt, model_validator


class OperationIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    operation_id: str = Field(min_length=1, max_length=150)
    type: Literal["purchase", "return", "redeem"]
    customer_id: str = Field(min_length=1, max_length=100)
    store_id: str = Field(min_length=1, max_length=100)
    check_number: str = Field(min_length=1, max_length=150)
    occurred_at: datetime
    amount: Decimal | None = None
    points: StrictInt | None = None

    @model_validator(mode="after")
    def validate_operation_fields(self):
        fields = self.model_fields_set

        if self.type in {"purchase", "redeem"}:
            if "amount" not in fields or self.amount is None:
                raise ValueError("Для purchase и redeem поле amount обязательно")
            if not self.amount.is_finite() or self.amount <= 0:
                raise ValueError("Поле amount должно быть конечным положительным числом")
        elif "amount" in fields:
            raise ValueError("Для return поле amount должно отсутствовать")

        if self.type == "redeem":
            if "points" not in fields or self.points is None or self.points <= 0:
                raise ValueError("Для redeem поле points должно быть положительным целым числом")
        elif "points" in fields:
            raise ValueError("Для purchase и return поле points должно отсутствовать")

        return self
