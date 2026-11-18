"""Г.8: команда «поправь» - точечная правка остатка кредита."""

import io
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

import confirm
import update

DATA = """## 2. CREDITS

| No | Balance | Payment | Rate | NextPaymentDate | EndDate | PrepayEffect | Status | Comment |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 в очереди | 10000.00 | 1000 | 12% | 2026-12-16 | 2027-12-16 | TERM_REDUCTION | ACTIVE | - |
| 2 в очереди | 5000.00 | 500 | 15% | 2026-12-16 | 2027-06-16 | TERM_REDUCTION | ACTIVE | - |

## 4. MODEL

### 4.1. Параметры

| Parameter | Value |
| --- | --- |
| DebtFreshness | FRESH |

=== END USER DATA ===
"""


class FixBalanceTest(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "data").mkdir()
        (self.root / "data" / "user_data.md").write_text(DATA, encoding="utf-8")
        self.addCleanup(self.tmp.cleanup)

    def _run(self, inputs):
        out = io.StringIO()
        with mock.patch("builtins.input", side_effect=inputs), mock.patch.object(
            confirm, "convert_and_validate", return_value=0
        ), redirect_stdout(out):
            code = update._run_fix_balance(self.root)
        text = (self.root / "data" / "user_data.md").read_text(encoding="utf-8")
        return code, out.getvalue(), text

    def test_happy_path(self):
        code, out, text = self._run(["1", "1234,5"])
        self.assertEqual(code, 0)
        self.assertIn("| 1 в очереди | 1234.50 |", text)
        self.assertIn("DebtFreshness | STALE", text)
        self.assertIn("Принято", out)

    def test_cancel_by_word(self):
        code, out, text = self._run(["выход"])
        self.assertEqual(code, 0)
        self.assertIn("| 1 в очереди | 10000.00 |", text)
        self.assertIn("DebtFreshness | FRESH", text)

    def test_cancel_by_enter(self):
        code, out, text = self._run([""])
        self.assertIn("| 2 в очереди | 5000.00 |", text)
        self.assertIn("DebtFreshness | FRESH", text)

    def test_bad_num_then_good(self):
        code, out, text = self._run(["9", "слово", "2", "50"])
        self.assertIn("| 2 в очереди | 50.00 |", text)
        self.assertIn("Номер не из списка", out)

    def test_bad_money_then_good(self):
        code, out, text = self._run(["1", "много", "77"])
        self.assertIn("| 1 в очереди | 77.00 |", text)
        self.assertIn("Введите сумму остатка по банку", out)
