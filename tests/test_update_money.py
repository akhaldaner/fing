"""Ввод суммы в обновлении и правке остатков: конечные неотрицательные числа."""

import contextlib
import io
import sys
import unittest
from decimal import Decimal
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import update  # noqa: E402

BAD = "Введите корректную сумму"


class AskMoneyGuardTest(unittest.TestCase):
    """_ask_money отвергает отрицательные и неконечные значения до возврата."""

    def _ask(self, inputs, allow_empty=False, empty_value=None):
        out = io.StringIO()
        with mock.patch(
            "builtins.input", side_effect=inputs
        ), contextlib.redirect_stdout(out):
            value = update._ask_money(
                "Сумма: ",
                BAD,
                allow_empty=allow_empty,
                empty_value=empty_value,
            )
        return value, out.getvalue()

    def test_negative_rejected_then_valid(self):
        value, out = self._ask(["-5", "100"])
        self.assertEqual(value, Decimal("100"))
        self.assertIn(BAD, out)

    def test_infinity_rejected(self):
        value, _ = self._ask(["Infinity", "50"])
        self.assertEqual(value, Decimal("50"))

    def test_negative_infinity_rejected(self):
        value, _ = self._ask(["-Infinity", "50"])
        self.assertEqual(value, Decimal("50"))

    def test_nan_rejected(self):
        value, _ = self._ask(["nan", "50"])
        self.assertEqual(value, Decimal("50"))

    def test_zero_allowed(self):
        value, out = self._ask(["0"])
        self.assertEqual(value, Decimal("0"))
        self.assertEqual(out, "")

    def test_empty_allowed(self):
        value, out = self._ask([""], allow_empty=True, empty_value=None)
        self.assertIsNone(value)
        self.assertEqual(out, "")

    def test_text_rejected(self):
        value, out = self._ask(["много", "12.34"])
        self.assertEqual(value, Decimal("12.34"))
        self.assertIn(BAD, out)


if __name__ == "__main__":
    unittest.main()
