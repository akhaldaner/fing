"""Тесты экрана сверки 'обнови' (Г.1.7).

Урок боя: интерактивный код тестируем с рождения - ввод подставляем
через mock, вывод перехватываем в StringIO.
"""

import io
import sys
import unittest
from contextlib import redirect_stdout
from datetime import date
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]  # корень проекта (папка fing)
sys.path.insert(0, str(ROOT / "src"))  # чтобы видеть модули src/

import update  # noqa: E402  (импорт ниже sys.path - норма для тестов)


def _credit(no, next_date="2027-01-16"):
    return SimpleNamespace(
        no=no, balance="100.00", next_payment_date=next_date, comment=""
    )


def _run(updates, inputs):
    """прогнать _review_updates с подставленным вводом; вернуть (result, out)."""
    buf = io.StringIO()
    with mock.patch("builtins.input", side_effect=inputs), redirect_stdout(buf):
        result = update._review_updates(updates)
    return result, buf.getvalue()


class ReviewUpdatesTest(unittest.TestCase):
    def test_accept_returns_updates_and_total(self):
        updates = [
            (_credit("1"), Decimal("100.00"), "2026-12-16"),
            (_credit("2"), Decimal("50.00"), "2026-11-20"),
        ]
        (result, total), out = _run(updates, ["1"])
        self.assertIs(result, updates)
        self.assertEqual(total, Decimal("150.00"))
        self.assertIn("150", out)  # итог напечатан на экране

    def test_zero_raises_keyboardinterrupt(self):
        updates = [(_credit("1"), Decimal("100.00"), "2026-12-16")]
        with self.assertRaises(KeyboardInterrupt):
            _run(updates, ["0"])

    def test_garbage_asks_again(self):
        updates = [(_credit("1"), Decimal("100.00"), "2026-12-16")]
        (result, total), _ = _run(updates, ["хрень", "1"])
        self.assertEqual(total, Decimal("100.00"))

    def test_edit_replaces_balance_and_date(self):
        updates = [(_credit("1"), Decimal("100.00"), "2026-12-16")]
        (result, total), out = _run(updates, ["2", "1", "1000,00", "", "1"])
        self.assertEqual(result[0][1], Decimal("1000.00"))
        self.assertEqual(result[0][2], "2027-01-16")  # дата из файла ещё впереди
        self.assertEqual(total, Decimal("1000.00"))

    def test_edit_unknown_number_reports_and_continues(self):
        updates = [(_credit("1"), Decimal("100.00"), "2026-12-16")]
        (result, total), out = _run(updates, ["2", "9", "1"])
        self.assertIn("Такого номера нет", out)
        self.assertEqual(total, Decimal("100.00"))


class _FixedToday(date):
    """'Сегодня' на фиксированную дату - время в тестах не течет."""

    @classmethod
    def today(cls):
        return date(2026, 12, 16)


class AskNextPaymentDateTest(unittest.TestCase):
    """Г.3: предложение даты следующего платежа.

    Дата из файла строго впереди - предлагается она; день платежа или
    прошедшая - сдвиг на месяц вперед до ближайшей будущей."""

    def _ask(self, stored, typed="", fallback=None):
        credit = _credit("1", next_date=stored)
        with mock.patch("update.date", _FixedToday), mock.patch(
            "builtins.input", return_value=typed
        ):
            return update._ask_next_payment_date(credit, fallback)

    def test_stored_day_is_today_shifts_month_forward(self):
        self.assertEqual(self._ask("2026-12-16"), "2027-01-16")

    def test_stored_future_kept(self):
        self.assertEqual(self._ask("2026-12-20"), "2026-12-20")

    def test_stored_past_shifts_to_nearest_future(self):
        self.assertEqual(self._ask("2026-11-20"), "2026-12-20")

    def test_typed_date_wins(self):
        self.assertEqual(self._ask("2026-12-16", "25.12.2026"), "2026-12-25")

    def test_fallback_used_when_stored_empty(self):
        self.assertEqual(self._ask("", fallback="2026-12-16"), "2027-01-16")

    def test_fallback_future_kept(self):
        self.assertEqual(self._ask("", fallback="2026-12-20"), "2026-12-20")

    def test_no_stored_no_fallback_means_today(self):
        self.assertEqual(self._ask(""), "2026-12-16")


class AskInterestTest(unittest.TestCase):
    """Enter по процентам - 'не знаю': вывод из остатков с подтверждением.

    Явный ввод - независимое утверждение, возвращается без расчета."""

    PREV = Decimal("533513.00")
    PAID = Decimal("25073.27")
    BANK = Decimal("519497.31")
    ESTIMATE = Decimal("10320.42")

    def _ask(self, inputs):
        buf = io.StringIO()
        with mock.patch("builtins.input", side_effect=inputs), redirect_stdout(buf):
            result = update._ask_interest(
                self.PREV,
                "BEFORE_PAYMENT",
                self.PAID,
                self.BANK,
                self.ESTIMATE,
                "2026-11-18",
                "2026-12-16",
            )
        return result, buf.getvalue()

    def test_enter_derives_from_balances_and_accepts(self):
        result, out = self._ask(["", "да"])
        self.assertEqual(result, Decimal("11057.58"))
        self.assertIn("11 057.58", out)
        self.assertIn("10 320.42", out)

    def test_enter_decline_loops_to_explicit_input(self):
        result, _ = self._ask(["", "нет", "11057,58"])
        self.assertEqual(result, Decimal("11057.58"))

    def test_enter_bad_confirm_asks_again(self):
        result, _ = self._ask(["", "хрень", "", "д"])
        self.assertEqual(result, Decimal("11057.58"))

    def test_explicit_value_returned_without_derivation(self):
        result, out = self._ask(["10320.42"])
        self.assertEqual(result, Decimal("10320.42"))
        self.assertNotIn("выходит процентов", out)


if __name__ == "__main__":
    unittest.main()
