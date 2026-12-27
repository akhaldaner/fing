"""Проверки ликвидного лимита по потребности дня и обязательств месяца."""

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


D29 = date(2027, 1, 29)
D31 = date(2027, 1, 31)
F02 = date(2027, 2, 2)


class LiquidityPlanNeedFnTest(unittest.TestCase):
    def test_liquidity_plan_uses_daily_need_fn_values(self):
        m = subject()
        needs = {
            D29: Decimal("1000"),
            date(2027, 1, 30): Decimal("3000"),
            D31: Decimal("500"),
        }
        got = m.liquidity_plan(
            "100000", {}, D29, D31, lambda day: needs[day], "60000"
        )
        self.assertEqual(got["minimum"], Decimal("95500"))
        self.assertEqual(got["minimum_date"], D31)
        self.assertEqual(got["headroom"], Decimal("35500"))

    def test_liquidity_plan_empty_by_date_and_empty_window(self):
        m = subject()
        got = m.liquidity_plan("50000", None, D29, D31, lambda day: Decimal("0"), "10000")
        self.assertEqual(got["minimum"], Decimal("50000"))
        self.assertEqual(got["minimum_date"], D29)
        self.assertEqual(got["headroom"], Decimal("40000"))
        empty = m.liquidity_plan(
            "50000", {}, D31, D29, lambda day: Decimal("1000"), "10000"
        )
        self.assertEqual(empty["minimum"], Decimal("50000"))
        self.assertEqual(empty["headroom"], Decimal("40000"))


class LiquidityAndObligationsTest(unittest.TestCase):
    def test_liquidity_uses_schedule_not_old_need(self):
        m = subject()
        got = m.liquidity_plan("100000", {}, D29, D31, lambda day: Decimal("1000"), "60000")
        self.assertEqual(got["minimum"], Decimal("97000"))
        self.assertEqual(got["headroom"], Decimal("37000"))
        self.assertEqual(got["minimum_date"], D31)

    def test_obligations_cover_overdue_month_and_not_next_month(self):
        m = subject()
        by_date = {
            "2027-01-05": [{"type": "ESSENT", "amount": "-2000"}],
            "2027-01-31": [{"type": "DEBT", "amount": "-3000"}],
            "2027-02-01": [{"type": "ESSENT", "amount": "-9000"}],
        }
        got = m.obligations_for_month(by_date, D31)
        self.assertEqual(got, Decimal("5000"))

    def test_combined_free_uses_stricter_ceiling_and_reports_source(self):
        m = subject()
        first = m.combined_free("1000", "3000")
        second = m.combined_free("5000", "-200")
        self.assertEqual(first, {"available": Decimal("1000"), "shortfall": Decimal("0"), "source": "envelope"})
        self.assertEqual(second, {"available": Decimal("0"), "shortfall": Decimal("200"), "source": "liquidity"})


if __name__ == "__main__":
    unittest.main()
