"""Проверки неденежной записи фиксированного бюджета месяца."""

import importlib
from decimal import Decimal
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import dates  # noqa: E402


def subject():
    return importlib.import_module("monthly_budget")


def anchor():
    return {
        "id": "SYN-BAL",
        "date": "2027-01-01",
        "sign": "",
        "type": "INFO",
        "category": "",
        "eff_category": "",
        "amount": "0",
        "period": "",
        "start": "",
        "balance": "26000",
        "cashback": "",
        "ref": "",
        "comment": "",
    }


class MonthlyBudgetRecordTest(unittest.TestCase):
    def test_record_is_noncash_and_stores_exact_budget(self):
        m = subject()
        row = m.budget_record("SYN-B-1", "2027-01", Decimal("10500.125"), "0.05")
        self.assertEqual(row["type"], "BUDGET")
        self.assertEqual(row["start"], "2027-01")
        self.assertEqual(row["amount"], "10500.125")
        self.assertEqual(row["sign"], "")
        self.assertEqual(row["balance"], "")
        journal = [anchor(), row]
        self.assertEqual(dates.effective_balance(journal), Decimal("26000"))

    def test_ensure_creates_budget_from_norm_and_buffer(self):
        m = subject()
        rows, created = m.ensure_budget_rows(
            [], "2027-01", {"food": "10000"}, "0.05", "SYN-B-1"
        )
        self.assertTrue(created)
        self.assertEqual(len(rows), 1)
        self.assertEqual(Decimal(rows[0]["amount"]), Decimal("10500"))

    def test_existing_budget_never_recalculated_from_new_norm(self):
        m = subject()
        first, _ = m.ensure_budget_rows(
            [], "2027-01", {"food": "10000"}, "0", "SYN-B-1"
        )
        second, created = m.ensure_budget_rows(
            first, "2027-01", {"food": "50000"}, "0.5", "SYN-B-2"
        )
        self.assertFalse(created)
        self.assertEqual(second, first)
        self.assertEqual(second[0]["amount"], "10000")

    def test_duplicate_month_budget_is_rejected(self):
        m = subject()
        row = m.budget_record("SYN-B-1", "2027-01", "10000", "0")
        other = dict(row, id="SYN-B-2")
        with self.assertRaises(ValueError):
            m.find_budget([row, other], "2027-01")

    def test_budget_of_another_month_does_not_block_current_month(self):
        m = subject()
        jan = m.budget_record("SYN-B-1", "2027-01", "10000", "0")
        rows, created = m.ensure_budget_rows(
            [jan], "2027-02", {"food": "12000"}, "0", "SYN-B-2"
        )
        self.assertTrue(created)
        self.assertEqual(len(rows), 2)
        self.assertEqual(
            Decimal(m.find_budget(rows, "2027-02")["amount"]),
            Decimal("12000"),
        )


if __name__ == "__main__":
    unittest.main()
