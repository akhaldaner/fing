"""Дополнительные проверки инвариантов месячного бюджета."""

from decimal import Decimal
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import monthly_budget  # noqa: E402


class MonthlyBudgetInvariantTest(unittest.TestCase):
    def test_all_spend_inside_budget_keeps_free_amount(self):
        for spent in (0, 1, 1000, 5000, 10000):
            cash = Decimal("26000") - Decimal(spent)
            got = monthly_budget.budget_state(
                "10000", str(spent), str(cash), "10000", "5000"
            )
            self.assertEqual(got["envelope_free"], Decimal("1000"))

    def test_zero_opening_budget_makes_spend_overrun(self):
        got = monthly_budget.budget_state("0", "100", "25000", "10000", "5000")
        self.assertEqual(got["remaining"], Decimal("0"))
        self.assertEqual(got["overrun"], Decimal("100"))
        self.assertEqual(got["envelope_free"], Decimal("10000"))

    def test_budget_state_keeps_decimal_precision(self):
        got = monthly_budget.budget_state(
            "10000.125", "1000.125", "20000.25", "1000", "500"
        )
        self.assertEqual(got["remaining"], Decimal("9000"))
        self.assertEqual(got["envelope_free"], Decimal("9500.25"))

    def test_combined_free_handles_two_negative_ceilings(self):
        got = monthly_budget.combined_free("-100", "-250")
        self.assertEqual(got["available"], Decimal("0"))
        self.assertEqual(got["shortfall"], Decimal("250"))


if __name__ == "__main__":
    unittest.main()
