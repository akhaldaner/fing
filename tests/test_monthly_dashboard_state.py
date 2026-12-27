"""Проверки сборки месячного состояния и даты записи бюджета."""

from datetime import date
from decimal import Decimal
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import budget_service  # noqa: E402
import dashboard  # noqa: E402
import monthly_budget  # noqa: E402


AS_OF = date(2027, 1, 15)
INCOME = date(2027, 1, 25)
MONTH_END = date(2027, 1, 31)


def model():
    return {
        "data_as_of_date": AS_OF.isoformat(),
        "l_norm_food": "3000",
        "l_norm_household": "0",
        "l_norm_health": "0",
        "l_norm_care": "0",
        "rare_service_categories": [],
    }


def budget_journal():
    return [monthly_budget.budget_record("SYN-B-1", "2027-01", "10000", "0")]


def spend_row(kind, amount, rid="SYN-S-1"):
    return {
        "id": rid,
        "date": AS_OF.isoformat(),
        "sign": "-",
        "type": kind,
        "category": "продукты",
        "eff_category": "Еда",
        "amount": str(amount),
        "period": "30d" if kind == "STOCK" else "",
        "start": "",
        "balance": "",
        "cashback": "",
        "ref": "",
        "comment": "",
    }


def build(journal, cash):
    return dashboard.build_monthly_dashboard(
        journal,
        model(),
        Decimal("0"),
        AS_OF,
        Decimal(str(cash)),
        {},
        Decimal("10000"),
        lambda day: Decimal("1000"),
        INCOME,
    )


class MonthlyDashboardStateTest(unittest.TestCase):
    def test_stock_inside_envelope_keeps_envelope_free_changes_available(self):
        before = build(budget_journal(), "100000")
        after_journal = budget_journal() + [spend_row("STOCK", "5000")]
        after = build(after_journal, "95000")
        self.assertEqual(after["remaining"], Decimal("5000"))
        self.assertEqual(after["life_spent"], Decimal("5000"))
        self.assertEqual(dashboard.money(before["envelope_free"]), Decimal("80000"))
        self.assertEqual(dashboard.money(after["envelope_free"]), Decimal("80000"))
        self.assertEqual(dashboard.money(before["available"]), Decimal("80000"))
        self.assertEqual(dashboard.money(after["available"]), Decimal("75000"))

    def test_overrun_reduces_envelope_free_only_by_excess(self):
        before = build(budget_journal(), "100000")
        after_journal = budget_journal() + [spend_row("REG", "12000")]
        after = build(after_journal, "88000")
        self.assertEqual(after["remaining"], Decimal("0"))
        self.assertEqual(after["overrun"], Decimal("2000"))
        self.assertEqual(
            dashboard.money(before["envelope_free"] - after["envelope_free"]),
            Decimal("2000"),
        )
        self.assertEqual(dashboard.money(after["envelope_free"]), Decimal("78000"))
        self.assertEqual(dashboard.money(after["available"]), Decimal("68000"))

    def test_existing_budget_is_fixed_and_missing_budget_uses_memory_fallback(self):
        fixed = build(budget_journal(), "100000")
        other_model = dict(model(), l_norm_food="50000")
        input_journal = []
        original = list(input_journal)
        fallback = dashboard.build_monthly_dashboard(
            input_journal, other_model, Decimal("0"), AS_OF, Decimal("100000"), {},
            Decimal("10000"), lambda day: Decimal("1000"), INCOME,
        )
        self.assertEqual(fixed["opening_budget"], Decimal("10000"))
        self.assertEqual(fallback["opening_budget"], Decimal("50000"))
        self.assertEqual(input_journal, original)

    def test_service_record_date_is_creation_date_and_start_is_month(self):
        lines = [
            "## 1. JOURNAL",
            "| ID | Date | Sign | Type | Category | EffCategory | Amount | Period | Start | Balance | Cashback | Ref | Comment |",
            "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
            "| A-20270101-01 | 2027-01-01 | + | INCOME | test |  | 1000 |  |  | 1000 |  |  |  |",
            "",
            "## 2. CALENDAR",
        ]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "data").mkdir()
            src = root / "data" / "user_data.md"
            src.write_text("\n".join(lines) + "\n", encoding="utf-8")
            with mock.patch.object(budget_service.publication, "publish", return_value=0):
                budget_service.ensure_root_budget(root, model(), [], [])
            budget_lines = [
                line for line in src.read_text(encoding="utf-8").splitlines()
                if "| BUDGET |" in line
            ]
            cells = [cell.strip() for cell in budget_lines[0].strip("|").split("|")]
            self.assertEqual(cells[1], AS_OF.isoformat())
            self.assertEqual(cells[8], "2027-01")


if __name__ == "__main__":
    unittest.main()
