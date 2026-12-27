"""Проверки вставки бюджета в исходник и сервисного обеспечения."""

import importlib
from pathlib import Path
from decimal import Decimal
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
import sys
sys.path.insert(0, str(ROOT / "src"))


def model_module():
    return importlib.import_module("monthly_budget")


def service_module():
    return importlib.import_module("budget_service")


def md_row(rid, day, sign, kind, amount, balance=""):
    values = [
        rid, day, sign, kind, "test", "", amount, "", "", balance, "", "", ""
    ]
    return "| " + " | ".join(values) + " |"


def source_lines():
    return [
        "## 1. JOURNAL",
        "| ID | Date | Sign | Type | Category | EffCategory | Amount | Period | Start | Balance | Cashback | Ref | Comment |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
        md_row("A-20270101-01", "2027-01-01", "+", "INCOME", "10000", "26000"),
        "",
        "## 2. CALENDAR",
    ]


def model():
    return {
        "data_as_of_date": "2027-01-10",
        "l_norm_food": "10000",
        "l_norm_household": "0",
        "l_norm_health": "0",
        "l_norm_care": "0",
        "lnorm_completed_full_months": "2026-01,2026-02,2026-03,2026-04,2026-05,2026-06",
        "rare_service_categories": [],
    }


class BudgetLinesTest(unittest.TestCase):
    def test_budget_line_inserted_in_journal_section(self):
        m = model_module()
        lines, created = m.ensure_budget_lines(
            source_lines(), "2027-01", {"food": Decimal("10000")}, "0.05", "A-20270110-01"
        )
        self.assertTrue(created)
        budget_lines = [line for line in lines if "| BUDGET |" in line]
        self.assertEqual(len(budget_lines), 1)
        self.assertLess(lines.index(budget_lines[0]), lines.index("## 2. CALENDAR"))
        cells = [cell.strip() for cell in budget_lines[0].strip("|").split("|")]
        self.assertEqual(cells[2], "")
        self.assertEqual(cells[8], "2027-01")
        self.assertEqual(cells[9], "")

    def test_second_ensure_lines_does_not_duplicate(self):
        m = model_module()
        first, _ = m.ensure_budget_lines(
            source_lines(), "2027-01", {"food": Decimal("10000")}, "0.05", "A-20270110-01"
        )
        second, created = m.ensure_budget_lines(
            first, "2027-01", {"food": Decimal("99999")}, "0.2", "A-20270110-02"
        )
        self.assertFalse(created)
        self.assertEqual(second, first)


class BudgetServiceTest(unittest.TestCase):
    def test_service_writes_once_and_republishes_once(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            data_dir = root / "data"
            data_dir.mkdir()
            src = data_dir / "user_data.md"
            src.write_text("\n".join(source_lines()) + "\n", encoding="utf-8")
            service = service_module()

            with mock.patch.object(
                service.publication, "publish", return_value=0
            ) as publish_mock, mock.patch.object(
                service.storage, "write_atomic", wraps=service.storage.write_atomic
            ) as write_mock:
                first = service.ensure_root_budget(root, model(), [], [])
                second = service.ensure_root_budget(root, model(), [], [])

            self.assertEqual(first, (0, True))
            self.assertEqual(second, (0, False))
            self.assertEqual(write_mock.call_count, 1)
            self.assertEqual(publish_mock.call_count, 1)
            text = src.read_text(encoding="utf-8")
            self.assertEqual(text.count("| BUDGET |"), 1)
            self.assertIn("A-20270110-01", text)

    def test_service_uses_buffer_from_model_and_open_d(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            data_dir = root / "data"
            data_dir.mkdir()
            src = data_dir / "user_data.md"
            src.write_text("\n".join(source_lines()) + "\n", encoding="utf-8")
            service = service_module()
            open_d = [{"Severity": "HIGH", "Status": "OPEN"}]
            with mock.patch.object(service.publication, "publish", return_value=0):
                service.ensure_root_budget(root, model(), [], open_d)
            rows = [
                line
                for line in src.read_text(encoding="utf-8").splitlines()
                if "| BUDGET |" in line
            ]
            self.assertEqual(len(rows), 1)
            amount = [cell.strip() for cell in rows[0].strip("|").split("|")][6]
            self.assertEqual(Decimal(amount), Decimal("10200"))


if __name__ == "__main__":
    unittest.main()
