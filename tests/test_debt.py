"""Г.1: свежесть портфеля после DEBT-события [spec:debt-freshness, R-CREDIT-01].

set_freshness меняет [или добавляет] DebtFreshness в MODEL - синтетика,
живые data/ не трогаем [D-014 (песочница: живые data/ трогают только CLI)].
"""

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from decimal import Decimal  # noqa: E402  (деньги в тестах - как в коде)

import debt  # noqa: E402  (импорт ниже sys.path - норма для тестов)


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
        # вставлено внутрь таблицы параметров - до следующего подблока
        self.assertLess(
            result.index("| DebtFreshness | STALE |"),
            result.index("### 4.2 Открытый слой D"),
        )

    def test_no_params_block_no_change(self):
        lines = ["## 1. JOURNAL", "| A-1 | 2026-11-16 | - | DEBT |"]
        result = debt.set_freshness(lines, "STALE")

        self.assertEqual(result, lines)

    def test_ignores_same_name_outside_params(self):
        # похожее имя в другом подблоке - не трогаем
        lines = [
            "### 4.4 DebtRollForward",
            "| Field | Value |",
            "|---|---|",
            "| DebtFreshnessNote | whatever |",
        ]
        result = debt.set_freshness(lines, "STALE")

        self.assertEqual(result, lines)


class RollForwardTest(unittest.TestCase):
    """spec:debt-rollforward: DebtRollForwardFunction - ожидаемый остаток, допуск,
    FRESH/STALE. Все суммы на входе - строки [деньги из строк, D-спека]."""

    def test_after_payment_basis(self):
        # снимок ПОСЛЕ последнего платежа: платеж в нем уже сидит,
        # вычитать нельзя - Expected = previous + проценты/комиссии/дraws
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
        # снимок ДО последнего платежа: платеж еще не в остатке - вычитаем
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
        # spec:debt-rollforward: basis не задан - roll-forward не выполняется, NEEDS_INPUT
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
    """Г.1.7: запись снимка в ### 4.4 DebtRollForward [стиль set_freshness]."""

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
        # вставлено внутрь 4.4 - до следующего подблока
        self.assertLess(
            result.index("| DebtEstimatedInterest | 7800.00 |"),
            result.index("### 4.5 PayoffConfirmations"),
        )

    def test_keeps_neighbours_untouched(self):
        result = debt.set_rollforward(self._lines(), {"DebtBankTotalBalance": "1.00"})
        self.assertIn("| DebtPreviousBalanceBasis | AFTER_PAYMENT |", result)
        # user_data.md MODEL 4.1 не трогаем: DebtAsOfDate живет там, отдельной правкой
        self.assertIn("| DebtAsOfDate | 2026-10-22 |", result)

    def test_pure_input_unchanged(self):
        lines = self._lines()
        debt.set_rollforward(lines, {"DebtBankTotalBalance": "1.00"})
        self.assertIn("| DebtBankTotalBalance | 550000.00 |", lines)


class JournalEntriesTest(unittest.TestCase):
    """Г.1.7: переводчик строк журнала → [дата, тип, сумма]."""

    def test_parses_realistic_rows(self):
        lines = [
            "| A-20261113-01 | 2026-11-13 | + | INCOME | Зарплата | - | 31320.00 |  |  | 56844.50 |  |  |  |",
            "| A-20261116-01 | 2026-11-16 | - | DEBT | Кредиты | - | 25073.27 |  |  | 23262.37 |  |  |  |",
        ]
        entries = debt.journal_entries(lines)

        self.assertEqual(entries[0].date, "2026-11-13")
        self.assertEqual(entries[0].typ, "INCOME")
        self.assertEqual(str(entries[0].amount), "31320.00")
        self.assertEqual(entries[1].typ, "DEBT")
        self.assertEqual(str(entries[1].amount), "25073.27")

    def test_skips_garbage(self):
        lines = [
            "## 1. `JOURNAL`",
            "| ---------- | ---------- | - | ------ |  | --- | -------- |  |  | -------- |  |  |  |",
            "",
        ]
        self.assertEqual(debt.journal_entries(lines), [])


class PaymentsInWindowTest(unittest.TestCase):
    """Г.1.7: сумма кредитных платежей между двумя снимками [окно по датам]."""

    def _entries(self):
        lines = [
            "| A-20261113-01 | 2026-11-13 | + | INCOME | Зарплата | - | 31320.00 |  |  |  |  |  |  |",
            "| A-20261114-01 | 2026-11-14 | - | ESSENT | ЖКХ | - | 9049.33 |  |  |  |  |  |  |",
            "| A-20261116-01 | 2026-11-16 | - | DEBT | Кредиты | - | 25073.27 |  |  |  |  |  |  |",
            "| A-20261116-02 | 2026-11-16 | - | DEBT | Досрочка | - | 5000.00 |  |  |  |  |  |  |",
        ]
        return debt.journal_entries(lines)

    def test_sums_debt_rows_in_window(self):
        result = debt.payments_in_window(self._entries(), "2026-11-14", "2026-11-16")
        # окно: ПОСЛЕ 14.11, ДО включительно 16.11; два DEBT складываются
        self.assertEqual(str(result.total), "30073.27")
        self.assertEqual(result.count, 2)
        self.assertEqual(result.last_date, "2026-11-16")

    def test_empty_window(self):
        result = debt.payments_in_window(self._entries(), "2026-11-16", "2026-11-17")
        self.assertEqual(str(result.total), "0.00")
        self.assertEqual(result.count, 0)
        self.assertIsNone(result.last_date)


class ApplyEditsTest(unittest.TestCase):
    """Г.1.7: райтер параметров - один райтер по списку поручений."""

    def _lines(self):
        return [
            "## 4. MODEL",
            "### 4.1 Параметры",
            "| Parameter | Value |",
            "|---|---|",
            "| DebtFreshness | STALE |",
            "| DebtAsOfDate | 2026-10-22 |",
            "",
            "### 4.4 DebtRollForward",
            "| Field | Value |",
            "|---|---|",
            "| DebtBankTotalBalance | 550000.00 |",
            "",
            "### 4.5 PayoffConfirmations",
            "| ID | Loan | Status |",
        ]

    def test_updates_and_adds_in_one_call(self):
        edits = [
            ("### 4.1", "DebtFreshness", "FRESH"),
            ("### 4.1", "DebtAsOfDate", "2026-11-17"),
            ("### 4.4", "DebtBankTotalBalance", "523069.46"),
            ("### 4.4", "DebtEstimatedInterest", "0.00"),
        ]
        result = debt.apply_edits(self._lines(), edits)

        self.assertIn("| DebtFreshness | FRESH |", result)
        self.assertIn("| DebtAsOfDate | 2026-11-17 |", result)
        self.assertIn("| DebtBankTotalBalance | 523069.46 |", result)
        self.assertIn("| DebtEstimatedInterest | 0.00 |", result)
        # новое поле 4.4 встало внутри 4.4 - до 4.5
        self.assertLess(
            result.index("| DebtEstimatedInterest | 0.00 |"),
            result.index("### 4.5 PayoffConfirmations"),
        )

    def test_pure_input_unchanged(self):
        lines = self._lines()
        debt.apply_edits(lines, [("### 4.1", "DebtFreshness", "FRESH")])
        self.assertIn("| DebtFreshness | STALE |", lines)


class AddDRecordTest(unittest.TestCase):
    """Г.1.7: райтер слоя D - строка по спеке, номер сам, аудит в ячейке."""

    def _lines(self):
        return [
            "## 4. MODEL",
            "### 4.2 Слой D - открытые проблемы",
            "| ID|Opened|Event|Class|Severity|Status|Action|Due|Resolution|",
            "| ---|---|---|---|---|---|---|---|---|",
        ]

    def test_appends_first_record_with_audit(self):
        record = {
            "Opened": "2026-11-17",
            "Event": (
                "roll-forward; previous=549142.73; basis=BEFORE_PAYMENT; "
                "payment=25073.27; interest=0.00; expected=524069.46; "
                "bank=524100.00; difference=30.54; tolerance=261.53"
            ),
            "Class": "DEBT",
            "Severity": "MEDIUM",
            "Status": "OPEN",
            "Action": "проверить проценты за период",
            "Due": "2026-12-01",
            "Resolution": "",
        }
        result = debt.add_d_record(self._lines(), record)

        row = [l for l in result if l.startswith("| D-001")][0]
        cells = [c.strip() for c in row.strip("|").split("|")]
        self.assertEqual(cells[0], "D-001")
        self.assertEqual(cells[2], record["Event"])  # аудит-след целиком
        self.assertEqual(cells[4], "MEDIUM")
        # шапка и разделитель на месте
        self.assertIn(
            "| ID|Opened|Event|Class|Severity|Status|Action|Due|Resolution|", result
        )

    def test_second_record_gets_next_id(self):
        record = {
            "Opened": "2026-11-17",
            "Event": "x",
            "Class": "DEBT",
            "Severity": "MEDIUM",
            "Status": "OPEN",
            "Action": "",
            "Due": "",
            "Resolution": "",
        }
        once = debt.add_d_record(self._lines(), record)
        twice = debt.add_d_record(once, record)

        self.assertTrue(any(l.startswith("| D-001") for l in twice))
        self.assertTrue(any(l.startswith("| D-002") for l in twice))


class ActiveCreditSumTest(unittest.TestCase):
    """Г.1.7: сумма остатков активных кредитов - для cross-check и
    как 'прошлый остаток' следующего roll-forward."""

    def _lines(self):
        return [
            "## 2. `CREDITS`",
            "| No  | Balance   | Payment  | Rate   | NextPaymentDate | EndDate    | PrepayEffect   | Status | Comment |",
            "| --- | --------- | -------- | ------ | --------------- | ---------- | -------------- | ------ | ------- |",
            "| 5   | 25190.46  | 2542.87  | 36.3%  | 2026-11-16      | 2027-10-13 | TERM_REDUCTION | ACTIVE | приоритет 1 |",
            "| 1   | 311529.36 | 13233.04 | 19.95% | 2026-11-16      | 2029-03-22 | TERM_REDUCTION | ACTIVE | приоритет 4 |",
            "| 3   | 9000.00   | 500.00   | 15.0%  | 2026-05-01      | 2027-01-01 | TERM_REDUCTION | CLOSED | закрыт |",
        ]

    def test_sums_active_only(self):
        result = debt.active_credit_sum(self._lines())
        self.assertEqual(str(result), "336719.82")  # 25190.46 + 311529.36

    def test_pure(self):
        lines = self._lines()
        debt.active_credit_sum(lines)
        self.assertIn("| 5   | 25190.46", lines[3])


class UpdateCreditTest(unittest.TestCase):
    """Г.1.7: картотекарь CREDITS - переписать остаток/дату по номеру кредита."""

    def _lines(self):
        return [
            "## 2. `CREDITS`",
            "| No  | Balance   | Payment  | Rate   | NextPaymentDate | EndDate    | PrepayEffect   | Status | Comment |",
            "| --- | --------- | -------- | ------ | --------------- | ---------- | -------------- | ------ | ------- |",
            "| 5   | 25190.46  | 2542.87  | 36.3%  | 2026-11-16      | 2027-10-13 | TERM_REDUCTION | ACTIVE | приоритет 1 |",
            "| 1   | 311529.36 | 13233.04 | 19.95% | 2026-11-16      | 2029-03-22 | TERM_REDUCTION | ACTIVE | приоритет 4 |",
        ]

    def test_updates_balance_only(self):
        result = debt.update_credit(self._lines(), "5", balance="23000.00")
        self.assertIn("| 5 | 23000.00", "\n".join(result))
        # сосед не тронут
        self.assertIn("| 1   | 311529.36", "\n".join(result))

    def test_updates_next_payment_date(self):
        result = debt.update_credit(self._lines(), "5", next_payment_date="2026-12-16")
        row = [l for l in result if l.startswith("| 5 ")][0]
        self.assertIn("2026-12-16", row)
        self.assertIn("25190.46", row)  # остаток не меняли

    def test_updates_both(self):
        result = debt.update_credit(
            self._lines(), "1", balance="300000.00", next_payment_date="2026-12-16"
        )
        row = [l for l in result if l.startswith("| 1 ")][0]
        self.assertIn("300000.00", row)
        self.assertIn("2026-12-16", row)

    def test_unknown_credit_unchanged(self):
        lines = self._lines()
        result = debt.update_credit(lines, "99", balance="1.00")
        self.assertEqual(result, lines)

    def test_pure(self):
        lines = self._lines()
        debt.update_credit(lines, "5", balance="23000.00")
        self.assertIn("| 5   | 25190.46", lines[3])


class EstimateInterestTest(unittest.TestCase):
    """Г.1.7: оценка процентов по ставкам CREDITS - простые проценты
    по дням между снимками; Enter-дефолт в диалоге 'обнови'."""

    def _lines(self):
        return [
            "## 2. `CREDITS`",
            "| No  | Balance   | Payment  | Rate   | NextPaymentDate | EndDate    | PrepayEffect   | Status | Comment |",
            "| --- | --------- | -------- | ------ | --------------- | ---------- | -------------- | ------ | ------- |",
            "| 5   | 25190.46  | 2542.87  | 36.3%  | 2026-11-16      | 2027-10-13 | TERM_REDUCTION | ACTIVE | приоритет 1 |",
            "| 1   | 100000.00 | 13233.04 | 19.95% | 2026-11-16      | 2029-03-22 | TERM_REDUCTION | ACTIVE | приоритет 4 |",
            "| 3   | 50000.00  | 500.00   | 15.0%  | 2026-05-01      | 2027-01-01 | TERM_REDUCTION | CLOSED | закрыт |",
        ]

    def test_simple_interest_25_days(self):
        # 22.10 → 16.11 = 25 дней; закрытый №3 не считается
        result = debt.estimate_interest(self._lines(), "2026-10-22", "2026-11-16")
        # на выводе округляем (деньги - только на выводе)
        self.assertEqual(str(result.quantize(Decimal("0.01"))), "1992.75")

    def test_zero_days_no_interest(self):
        result = debt.estimate_interest(self._lines(), "2026-11-16", "2026-11-16")
        self.assertEqual(str(result.quantize(Decimal("0.01"))), "0.00")


class NextMonthlyDateTest(unittest.TestCase):
    """Г.1.7: дата следующего платежа = прошлая, сдвинутая на месяц."""

    def test_plain_shift(self):
        self.assertEqual(debt.next_monthly_date("2026-11-16"), "2026-12-16")

    def test_year_wrap(self):
        self.assertEqual(debt.next_monthly_date("2026-12-16"), "2027-01-16")

    def test_month_end_clamps(self):
        # 31 января → февраль короткий, день прижимаем к 28
        self.assertEqual(debt.next_monthly_date("2027-01-31"), "2027-02-28")


class GetParamTest(unittest.TestCase):
    """Г.1.7: ридер MODEL - прочитать поле из подблока; нет - None."""

    def _lines(self):
        return [
            "### 4.1 Параметры",
            "| Parameter | Value |",
            "|---|---|",
            "| DebtAsOfDate | 2026-10-22 |",
            "| DebtFreshness | FRESH |",
            "",
            "### 4.4 DebtRollForward",
            "| Field | Value |",
            "|---|---|",
            "| DebtPreviousBalanceBasis | BEFORE_PAYMENT |",
        ]

    def test_reads_value(self):
        self.assertEqual(
            debt.get_param(self._lines(), "### 4.1", "DebtAsOfDate"), "2026-10-22"
        )

    def test_reads_from_44(self):
        self.assertEqual(
            debt.get_param(self._lines(), "### 4.4", "DebtPreviousBalanceBasis"),
            "BEFORE_PAYMENT",
        )

    def test_missing_returns_none(self):
        self.assertIsNone(debt.get_param(self._lines(), "### 4.1", "НетТакогоПоля"))


class ActiveCreditsTest(unittest.TestCase):
    """Г.1.7: список активных кредитов - чем диалог перебирает вопросы."""

    def _lines(self):
        return [
            "## 2. `CREDITS`",
            "| No  | Balance   | Payment  | Rate   | NextPaymentDate | EndDate    | PrepayEffect   | Status | Comment |",
            "| --- | --------- | -------- | ------ | --------------- | ---------- | -------------- | ------ | ------- |",
            "| 5   | 25190.46  | 2542.87  | 36.3%  | 2026-11-16      | 2027-10-13 | TERM_REDUCTION | ACTIVE | приоритет 1 |",
            "| 3   | 50000.00  | 500.00   | 15.0%  | 2026-05-01      | 2027-01-01 | TERM_REDUCTION | CLOSED | закрыт |",
        ]

    def test_lists_active_only(self):
        result = debt.active_credits(self._lines())
        self.assertEqual(len(result), 1)
        credit = result[0]
        self.assertEqual(credit.no, "5")
        self.assertEqual(credit.balance, "25190.46")
        self.assertEqual(credit.next_payment_date, "2026-11-16")
        self.assertIn("приоритет 1", credit.comment)


if __name__ == "__main__":
    unittest.main()
