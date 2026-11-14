"""Г.1: свежесть портфеля после DEBT-события (§8.1, R-CREDIT-01).

set_freshness меняет (или добавляет) DebtFreshness в MODEL — синтетика,
живые data/ не трогаем (D-015).
"""

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import debt  # noqa: E402  (импорт ниже sys.path — норма для тестов)


class SetFreshnessTest(unittest.TestCase):
    def test_replaces_fresh_with_stale(self):
        lines = [
            "## 4. MODEL",
            "### 4.1 Параметры",
            "",
            "| Parameter | Value |",
            "|---|---|",
            "| DebtFreshness | FRESH |",
            "| PIL_CRITICAL | 10000 |",
            "",
            "### 4.2 Открытый слой D",
        ]
        result = debt.set_freshness(lines, "STALE")

        self.assertIn("| DebtFreshness | STALE |", result)
        self.assertIn("| PIL_CRITICAL | 10000 |", result)
        # исходный список не изменился (чистая функция)
        self.assertIn("| DebtFreshness | FRESH |", lines)

    def test_idempotent_when_already_stale(self):
        lines = [
            "### 4.1 Параметры",
            "| Parameter | Value |",
            "|---|---|",
            "| DebtFreshness | STALE |",
        ]
        result = debt.set_freshness(lines, "STALE")

        freshness_rows = [l for l in result if "DebtFreshness" in l]
        self.assertEqual(freshness_rows, ["| DebtFreshness | STALE |"])

    def test_inserts_when_param_missing(self):
        lines = [
            "### 4.1 Параметры",
            "| Parameter | Value |",
            "|---|---|",
            "| PIL_CRITICAL | 10000 |",
            "",
            "### 4.2 Открытый слой D",
        ]
        result = debt.set_freshness(lines, "STALE")

        self.assertIn("| DebtFreshness | STALE |", result)
        # вставлено внутрь таблицы параметров — до следующего подблока
        self.assertLess(
            result.index("| DebtFreshness | STALE |"),
            result.index("### 4.2 Открытый слой D"),
        )

    def test_no_params_block_no_change(self):
        lines = ["## 1. JOURNAL", "| A-1 | 2026-11-16 | - | DEBT |"]
        result = debt.set_freshness(lines, "STALE")

        self.assertEqual(result, lines)

    def test_ignores_same_name_outside_params(self):
        # похожее имя в другом подблоке — не трогаем
        lines = [
            "### 4.4 DebtRollForward",
            "| Field | Value |",
            "|---|---|",
            "| DebtFreshnessNote | whatever |",
        ]
        result = debt.set_freshness(lines, "STALE")

        self.assertEqual(result, lines)


class RollForwardTest(unittest.TestCase):
    """§8.4.1: DebtRollForwardFunction — ожидаемый остаток, допуск,
    FRESH/STALE. Все суммы на входе — строки (деньги из строк, D-спека)."""

    def test_after_payment_basis(self):
        # снимок ПОСЛЕ последнего платежа: платёж в нём уже сидит,
        # вычитать нельзя — Expected = previous + проценты/комиссии/дraws
        result = debt.roll_forward(
            previous="100000.00",
            basis="AFTER_PAYMENT",
            last_payment="5000.00",
            interest="0.00",
            fees="0.00",
            draws="0.00",
            bank="100100.00",
        )
        self.assertEqual(str(result.expected), "100000.00")
        self.assertEqual(str(result.difference), "100.00")
        self.assertTrue(result.within_tolerance)
        self.assertEqual(result.freshness, "FRESH")

    def test_before_payment_basis_subtracts(self):
        # снимок ДО последнего платежа: платёж ещё не в остатке — вычитаем
        result = debt.roll_forward(
            previous="100000.00",
            basis="BEFORE_PAYMENT",
            last_payment="5000.00",
            interest="0.00",
            fees="0.00",
            draws="0.00",
            bank="95050.00",
        )
        self.assertEqual(str(result.expected), "95000.00")
        self.assertTrue(result.within_tolerance)
        self.assertEqual(result.freshness, "FRESH")

    def test_interest_fees_draws_add_up(self):
        result = debt.roll_forward(
            previous="100000.00",
            basis="AFTER_PAYMENT",
            last_payment="0.00",
            interest="300.00",
            fees="50.00",
            draws="150.00",
            bank="100500.00",
        )
        self.assertEqual(str(result.expected), "100500.00")
        self.assertEqual(result.freshness, "FRESH")

    def test_tolerance_is_max_100_or_005pct(self):
        # 0.05% от 100000 = 50 ₽ < 100 ₽ → допуск 100 ₽
        result = debt.roll_forward(
            previous="100000.00",
            basis="AFTER_PAYMENT",
            last_payment="0.00",
            interest="0.00",
            fees="0.00",
            draws="0.00",
            bank="100099.99",
        )
        self.assertTrue(result.within_tolerance)
        self.assertEqual(str(result.difference), "99.99")
        # 0.05% от 1000000 = 500 ₽ > 100 ₽ → допуск 500 ₽
        big = debt.roll_forward(
            previous="1000000.00",
            basis="AFTER_PAYMENT",
            last_payment="0.00",
            interest="0.00",
            fees="0.00",
            draws="0.00",
            bank="1000500.00",
        )
        self.assertTrue(big.within_tolerance)
        over = debt.roll_forward(
            previous="1000000.00",
            basis="AFTER_PAYMENT",
            last_payment="0.00",
            interest="0.00",
            fees="0.00",
            draws="0.00",
            bank="1000500.01",
        )
        self.assertFalse(over.within_tolerance)
        self.assertEqual(over.freshness, "STALE")

    def test_missing_basis_no_formula(self):
        # §8.4.1: basis не задан — roll-forward не выполняется, NEEDS_INPUT
        result = debt.roll_forward(
            previous="100000.00",
            basis="",
            last_payment="0.00",
            interest="0.00",
            fees="0.00",
            draws="0.00",
            bank="100000.00",
        )
        self.assertIsNone(result.expected)
        self.assertEqual(result.freshness, "NEEDS_INPUT")

    def test_stale_marks_difference(self):
        result = debt.roll_forward(
            previous="100000.00",
            basis="AFTER_PAYMENT",
            last_payment="0.00",
            interest="0.00",
            fees="0.00",
            draws="0.00",
            bank="102000.00",
        )
        self.assertEqual(str(result.difference), "2000.00")
        self.assertEqual(result.freshness, "STALE")


class SetRollForwardTest(unittest.TestCase):
    """Г.1.7: запись снимка в ### 4.4 DebtRollForward (стиль set_freshness)."""

    def _lines(self):
        return [
            "## 4. MODEL",
            "### 4.1 Параметры",
            "| Parameter | Value |",
            "|---|---|",
            "| DebtAsOfDate | 2026-10-22 |",
            "",
            "### 4.4 DebtRollForward",
            "| Field | Value |",
            "|---|---|",
            "| DebtBankTotalBalance | 550000.00 |",
            "| DebtPreviousBalanceBasis | AFTER_PAYMENT |",
            "",
            "### 4.5 PayoffConfirmations",
            "| ID | Loan | Status |",
        ]

    def test_updates_existing_field(self):
        result = debt.set_rollforward(
            self._lines(), {"DebtBankTotalBalance": "540000.00"}
        )
        self.assertIn("| DebtBankTotalBalance | 540000.00 |", result)

    def test_adds_missing_field_inside_44(self):
        result = debt.set_rollforward(
            self._lines(), {"DebtEstimatedInterest": "7800.00"}
        )
        self.assertIn("| DebtEstimatedInterest | 7800.00 |", result)
        # вставлено внутрь 4.4 — до следующего подблока
        self.assertLess(
            result.index("| DebtEstimatedInterest | 7800.00 |"),
            result.index("### 4.5 PayoffConfirmations"),
        )

    def test_keeps_neighbours_untouched(self):
        result = debt.set_rollforward(self._lines(), {"DebtBankTotalBalance": "1.00"})
        self.assertIn("| DebtPreviousBalanceBasis | AFTER_PAYMENT |", result)
        # §4.1 не трогаем: DebtAsOfDate живёт там, отдельной правкой
        self.assertIn("| DebtAsOfDate | 2026-10-22 |", result)

    def test_pure_input_unchanged(self):
        lines = self._lines()
        debt.set_rollforward(lines, {"DebtBankTotalBalance": "1.00"})
        self.assertIn("| DebtBankTotalBalance | 550000.00 |", lines)


if __name__ == "__main__":
    unittest.main()
