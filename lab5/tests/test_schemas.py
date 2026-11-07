import unittest
from pydantic import ValidationError

from api.app.schemas import OperationIn


BASE = {
    "operation_id": "S12-K03-000154",
    "customer_id": "C1042",
    "store_id": "S12",
    "check_number": "S12-000154",
    "occurred_at": "2026-11-10T14:32:05+07:00",
}


class OperationSchemaTests(unittest.TestCase):
    def test_purchase_requires_positive_amount_and_forbids_points(self):
        payload = {**BASE, "type": "purchase", "amount": "2490.00"}
        parsed = OperationIn.model_validate(payload)
        self.assertEqual(str(parsed.amount), "2490.00")
        self.assertNotIn("points", parsed.model_fields_set)

        for invalid in (
            {**BASE, "type": "purchase"},
            {**BASE, "type": "purchase", "amount": "0"},
            {**BASE, "type": "purchase", "amount": "-1"},
            {**BASE, "type": "purchase", "amount": "10", "points": 1},
        ):
            with self.subTest(invalid=invalid), self.assertRaises(ValidationError):
                OperationIn.model_validate(invalid)

    def test_return_requires_amount_and_points_to_be_absent(self):
        parsed = OperationIn.model_validate({**BASE, "type": "return"})
        self.assertEqual(parsed.type, "return")

        for invalid in (
            {**BASE, "type": "return", "amount": None},
            {**BASE, "type": "return", "points": 1},
        ):
            with self.subTest(invalid=invalid), self.assertRaises(ValidationError):
                OperationIn.model_validate(invalid)

    def test_redeem_requires_positive_amount_and_positive_integer_points(self):
        valid = {**BASE, "type": "redeem", "amount": "100.00", "points": 30}
        parsed = OperationIn.model_validate(valid)
        self.assertEqual(parsed.points, 30)

        for invalid in (
            {**BASE, "type": "redeem", "amount": "100.00"},
            {**BASE, "type": "redeem", "amount": "100.00", "points": 0},
            {**BASE, "type": "redeem", "amount": "100.00", "points": -1},
            {**BASE, "type": "redeem", "amount": "100.00", "points": 30.5},
            {**BASE, "type": "redeem", "amount": "0", "points": 1},
        ):
            with self.subTest(invalid=invalid), self.assertRaises(ValidationError):
                OperationIn.model_validate(invalid)

    def test_unknown_type_and_extra_fields_are_rejected(self):
        with self.assertRaises(ValidationError):
            OperationIn.model_validate({**BASE, "type": "refund"})

        with self.assertRaises(ValidationError):
            OperationIn.model_validate({
                **BASE,
                "type": "purchase",
                "amount": "10.00",
                "unexpected": "value",
            })


if __name__ == "__main__":
    unittest.main(verbosity=2)
