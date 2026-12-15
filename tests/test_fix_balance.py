"""Г.8: команда «поправь» - точечная правка остатка кредита."""

import io
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import confirm  # noqa: E402  (импорт ниже sys.path - норма для тестов)
import update  # noqa: E402  (импорт ниже sys.path - норма для тестов)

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
        ), mock.patch(
            "publication.publish", return_value=0
        ) as publish, redirect_stdout(
            out
        ):
            code = update._run_fix_balance(self.root)
        self.publish = publish
        text = (self.root / "data" / "user_data.md").read_text(encoding="utf-8")
        return code, out.getvalue(), text

    def test_happy_path(self):
        """D-073 (публикация после любой пишущей команды): правка остатка публикует данные."""
        code, out, text = self._run(["1", "1234,5"])
        self.assertEqual(code, 0)
        self.publish.assert_called_once_with(self.root)
        self.assertIn("| 1 в очереди | 1234.50 |", text)
        self.assertIn("DebtFreshness | STALE", text)
        self.assertIn("Принято", out)

    def test_fix_balance_rounds_half_up(self):
        """R-ARITH-02: граница .505 квантуется вверх, а не к четному."""
        code, out, text = self._run(["1", "1234.505"])
        self.assertEqual(code, 0)
        self.assertIn("| 1 в очереди | 1234.51 |", text)

    def test_fix_balance_pick_accepts_canon_word(self):
        """Страж точки src/update.py: выбор строки баланса.
        Одно слово из канона в моке: без общего входа цикл крутился бы
        до StopIteration; с общим входом команда отменяется чисто.
        """
        self._run(["отмена"])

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


class UpdatePublishSeamTest(unittest.TestCase):
    """D-073 (публикация после любой пишущей команды): обновление делегирует публикацию."""

    def test_publish_writes_and_delegates(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / "user_data.md"
            src.write_text("старая строка\n", encoding="utf-8")

            with mock.patch(
                "publication.publish", return_value=0
            ) as publish, redirect_stdout(io.StringIO()):
                rc = update._publish(root, src, ["новая строка"])

            self.assertEqual(rc, 0)
            self.assertEqual(
                src.read_text(encoding="utf-8"),
                "новая строка\n",
            )
            publish.assert_called_once_with(root)


if __name__ == "__main__":
    unittest.main()
