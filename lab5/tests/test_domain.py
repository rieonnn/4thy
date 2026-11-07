import sys
import unittest
from decimal import Decimal
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "worker"))

from app.domain import calculate_operation  # noqa: E402


class DomainRulesTests(unittest.TestCase):
    def test_purchase_rounds_fraction_down(self):
        result = calculate_operation(
            {"type": "purchase", "amount": "2490.00"},
            0,
        )
        self.assertEqual((result.status, result.points_delta, result.balance_after), ("applied", 124, 124))
        self.assertIsNone(result.reject_reason)

    def test_purchase_credits_against_negative_balance(self):
        result = calculate_operation(
            {"type": "purchase", "amount": "2490.00"},
            -50,
        )
        self.assertEqual(result.balance_after, 74)

    def test_duplicate_purchase_is_rejected(self):
        result = calculate_operation(
            {"type": "purchase", "amount": "100.00"},
            20,
            duplicate_purchase=True,
        )
        self.assertEqual(result.reject_reason, "duplicate_purchase")
        self.assertEqual(result.points_delta, 0)
        self.assertEqual(result.balance_after, 20)

    def test_return_without_purchase_is_rejected(self):
        result = calculate_operation(
            {"type": "return", "customer_id": "C1"},
            10,
        )
        self.assertEqual(result.reject_reason, "purchase_not_found")

    def test_return_customer_mismatch_has_priority_over_already_returned(self):
        result = calculate_operation(
            {"type": "return", "customer_id": "C2"},
            10,
            purchase={"customer_id": "C1", "points_delta": 50},
            already_returned=True,
        )
        self.assertEqual(result.reject_reason, "customer_mismatch")

    def test_second_return_is_rejected(self):
        result = calculate_operation(
            {"type": "return", "customer_id": "C1"},
            10,
            purchase={"customer_id": "C1", "points_delta": 50},
            already_returned=True,
        )
        self.assertEqual(result.reject_reason, "already_returned")
        self.assertEqual(result.points_delta, 0)

    def test_return_can_make_balance_negative(self):
        result = calculate_operation(
            {"type": "return", "customer_id": "C1"},
            20,
            purchase={"customer_id": "C1", "points_delta": 124},
        )
        self.assertEqual(result.points_delta, -124)
        self.assertEqual(result.balance_after, -104)

    def test_redeem_limit_has_priority_over_insufficient_balance(self):
        result = calculate_operation(
            {"type": "redeem", "amount": "100.00", "points": 31},
            0,
        )
        self.assertEqual(result.reject_reason, "limit_exceeded")

    def test_redeem_insufficient_balance(self):
        result = calculate_operation(
            {"type": "redeem", "amount": "200.00", "points": 50},
            10,
        )
        self.assertEqual(result.reject_reason, "insufficient_balance")

    def test_redeem_success(self):
        result = calculate_operation(
            {"type": "redeem", "amount": "100.00", "points": 30},
            100,
        )
        self.assertEqual((result.status, result.points_delta, result.balance_after), ("applied", -30, 70))


if __name__ == "__main__":
    unittest.main(verbosity=2)
