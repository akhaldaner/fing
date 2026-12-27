"""Проверки настоящего валидатора для неденежных записей BUDGET."""

import sys
from decimal import Decimal
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import messages  # noqa: E402
import monthly_budget  # noqa: E402
import validate  # noqa: E402
import view  # noqa: E402


def balance_anchor():
    return {
        "id": "SYN-A-1",
        "date": "2027-01-01",
        "sign": "+",
        "type": "INCOME",
        "category": "доход",
        "eff_category": "",
        "amount": "100",
        "period": "",
        "start": "",
        "balance": "26000",
        "cashback": "",
        "ref": "",
        "comment": "",
    }


def budget_row():
    return monthly_budget.budget_record(
        "SYN-B-1", "2027-01", Decimal("10500.25"), Decimal("0.05")
    )


class BudgetValidationTest(unittest.TestCase):
    def setUp(self):
        self.saved = (
            list(validate.ERRORS),
            list(validate.WARNINGS),
            list(validate.INFO),
        )
        validate.ERRORS.clear()
        validate.WARNINGS.clear()
        validate.INFO.clear()

    def tearDown(self):
        validate.ERRORS[:] = self.saved[0]
        validate.WARNINGS[:] = self.saved[1]
        validate.INFO[:] = self.saved[2]

    def run_validator(self, extra):
        validate.validate_journal([balance_anchor(), *extra], {})
        return list(validate.ERRORS)

    def assert_message(self, errors, fragment):
        self.assertTrue(
            any(fragment in item for item in errors),
            msg=f"Нет фрагмента {fragment!r} в ошибках: {errors}",
        )

    def test_valid_noncash_budget_passes(self):
        self.assertEqual(self.run_validator([budget_row()]), [])

    def test_budget_has_russian_view_label(self):
        self.assertIn("BUDGET", messages.VIEW_JOURNAL_TYPE)
        self.assertIn(
            "бюджет жизни на месяц", "\n".join(view.journal_view([budget_row()]))
        )

    def test_non_empty_sign_is_rejected_by_budget_rule(self):
        row = budget_row()
        row["sign"] = "-"
        errors = self.run_validator([row])
        self.assert_message(errors, "BUDGET: Sign должен быть пустым")

    def test_non_empty_balance_is_rejected_by_budget_rule(self):
        row = budget_row()
        row["balance"] = "27000"
        errors = self.run_validator([row])
        self.assert_message(errors, "BUDGET: Balance должен быть пустым")

    def test_bad_month_format_is_rejected(self):
        row = budget_row()
        row["start"] = "2027-1"
        errors = self.run_validator([row])
        self.assert_message(
            errors, "BUDGET: Start должен иметь формат YYYY-MM"
        )

    def test_negative_budget_amount_is_rejected(self):
        row = budget_row()
        row["amount"] = "-1"
        errors = self.run_validator([row])
        self.assert_message(errors, "BUDGET: Amount не должен быть отрицательным")

    def test_duplicate_month_is_rejected_even_with_other_id(self):
        first = budget_row()
        second = dict(budget_row(), id="SYN-B-2")
        errors = self.run_validator([first, second])
        self.assert_message(
            errors, "BUDGET: повторный бюджет за 2027-01"
        )


if __name__ == "__main__":
    unittest.main()
