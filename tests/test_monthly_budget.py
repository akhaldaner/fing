"""Синтетические проверки чистой модели месячного конверта."""

import importlib
from datetime import date
from decimal import Decimal
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))


def subject():
    return importlib.import_module("monthly_budget")


class OpeningBudgetTest(unittest.TestCase):
    def test_opening_budget_uses_norm_and_buffer_without_rounding(self):
        m = subject()
        got = m.monthly_opening_budget(
            {"food": Decimal("4000.125"), "home": Decimal("5999.875")},
            Decimal("0.05"),
        )
        self.assertEqual(got, Decimal("10500.0"))

    def test_month_key_is_calendar_month(self):
        m = subject()
        self.assertEqual(m.month_key(date(2027, 2, 1)), "2027-02")
        self.assertEqual(m.month_key(date(2027, 2, 28)), "2027-02")


class MonthlyEnvelopeTest(unittest.TestCase):
    def test_user_example_after_full_stock_purchase_keeps_free_amount(self):
        m = subject()
        before = m.budget_state("10000", "0", "26000", "10000", "5000")
        after = m.budget_state("10000", "10000", "16000", "10000", "5000")
        self.assertEqual(before["remaining"], Decimal("10000"))
        self.assertEqual(before["envelope_free"], Decimal("1000"))
        self.assertEqual(after["remaining"], Decimal("0"))
        self.assertEqual(after["envelope_free"], Decimal("1000"))
        self.assertEqual(after["available"], Decimal("1000"))
        self.assertEqual(after["shortfall"], Decimal("0"))

    def test_partial_spend_reduces_cash_and_envelope_equally(self):
        m = subject()
        got = m.budget_state("10000", "2500", "23500", "10000", "5000")
        self.assertEqual(got["remaining"], Decimal("7500"))
        self.assertEqual(got["envelope_free"], Decimal("1000"))
        self.assertEqual(got["overrun"], Decimal("0"))

    def test_overrun_uses_only_excess_from_free_amount(self):
        m = subject()
        got = m.budget_state("10000", "12000", "14000", "10000", "5000")
        self.assertEqual(got["remaining"], Decimal("0"))
        self.assertEqual(got["overrun"], Decimal("2000"))
        self.assertEqual(got["envelope_free"], Decimal("-1000"))
        self.assertEqual(got["available"], Decimal("0"))
        self.assertEqual(got["shortfall"], Decimal("1000"))

    def test_refund_cannot_raise_envelope_above_opening_budget(self):
        m = subject()
        got = m.budget_state("10000", "-2000", "28000", "10000", "5000")
        self.assertEqual(got["remaining"], Decimal("10000"))
        self.assertEqual(got["envelope_free"], Decimal("3000"))

    def test_obligation_payment_does_not_change_envelope_free(self):
        m = subject()
        before = m.budget_state("10000", "0", "26000", "10000", "5000")
        after = m.budget_state("10000", "0", "23000", "7000", "5000")
        self.assertEqual(before["envelope_free"], Decimal("1000"))
        self.assertEqual(after["envelope_free"], Decimal("1000"))

    def test_negative_free_is_shown_as_shortfall_not_available(self):
        m = subject()
        got = m.budget_state("10000", "10000", "3000", "5000", "6000")
        self.assertEqual(got["available"], Decimal("0"))
        self.assertEqual(got["shortfall"], Decimal("8000"))
        self.assertLess(got["envelope_free"], Decimal("0"))


if __name__ == "__main__":
    unittest.main()
