"""Тесты экрана сверки 'обнови' (Г.1.7).

Урок боя: интерактивный код тестируем с рождения - ввод подставляем
через mock, вывод перехватываем в StringIO.
"""

import io
import unittest
from contextlib import redirect_stdout
from decimal import Decimal
from types import SimpleNamespace
from unittest import mock

import update


def _credit(no, next_date="2026-12-16"):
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
        self.assertEqual(result[0][2], "2026-12-16")  # дата из файла ещё впереди
        self.assertEqual(total, Decimal("1000.00"))

    def test_edit_unknown_number_reports_and_continues(self):
        updates = [(_credit("1"), Decimal("100.00"), "2026-12-16")]
        (result, total), out = _run(updates, ["2", "9", "1"])
        self.assertIn("Такого номера нет", out)
        self.assertEqual(total, Decimal("100.00"))


if __name__ == "__main__":
    unittest.main()
