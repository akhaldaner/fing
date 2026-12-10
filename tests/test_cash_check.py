"""Сверка кассы с банком (§9.6): полосы по MODEL, формулировки, границы."""

import contextlib
import io
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import confirm  # noqa: E402


def check(balance, bank, model=None):
    """Сверка с подменённым вводом: вернуть (находка, вывод)."""
    out = io.StringIO()
    kwargs = {} if model is None else {"model": model}
    with mock.patch("builtins.input", return_value=bank), contextlib.redirect_stdout(
        out
    ):
        record = confirm.ask_cash_check(balance, **kwargs)
    return record, out.getvalue()


class BandsTest(unittest.TestCase):
    """Полосы §9.6; дефолты: rounding=1.00, soft=15.00, medium=50.00."""

    def test_over_medium_is_high(self):
        record, _out = check("1000.00", "1060.00")
        self.assertIsNotNone(record)
        self.assertEqual(record["Severity"], "HIGH")

    def test_soft_band_writes_nothing_and_is_not_called_match(self):
        record, out = check("1000.00", "1012.00")
        self.assertIsNone(record)
        self.assertIn("Мягкое расхождение", out)
        self.assertNotIn("Сошлось", out)

    def test_rounding_band_names_rounding(self):
        record, out = check("1000.00", "1000.50")
        self.assertIsNone(record)
        self.assertIn("округлен", out)

    def test_medium_band_is_medium_without_freeze(self):
        record, _out = check("1000.00", "1040.00")
        self.assertIsNotNone(record)
        self.assertEqual(record["Severity"], "MEDIUM")


class ThresholdsFromModelTest(unittest.TestCase):
    """Пороги читаются из MODEL, литерал 10.00 уходит."""

    def test_custom_soft_band(self):
        model = {
            "discrepancy_rounding": "2.00",
            "discrepancy_soft_max": "20.00",
            "discrepancy_medium_max": "30.00",
        }
        record, out = check("1000.00", "1015.00", model)
        self.assertIsNone(record)
        self.assertIn("Мягкое расхождение", out)


class BoundaryPairsTest(unittest.TestCase):
    """Границы полос включительно: 1.00/1.01, 15.00/15.01, 50.00/50.01."""

    def test_rounding_boundary(self):
        record, out = check("1000.00", "1001.00")
        self.assertIsNone(record)
        self.assertIn("округлен", out)

    def test_soft_boundary_starts_above_rounding(self):
        record, _out = check("1000.00", "1001.01")
        self.assertIsNone(record)

    def test_soft_upper_boundary(self):
        record, _out = check("1000.00", "1015.00")
        self.assertIsNone(record)

    def test_medium_boundary_starts_above_soft(self):
        record, _out = check("1000.00", "1015.01")
        self.assertIsNotNone(record)
        self.assertEqual(record["Severity"], "MEDIUM")

    def test_medium_upper_boundary(self):
        record, _out = check("1000.00", "1050.00")
        self.assertIsNotNone(record)
        self.assertEqual(record["Severity"], "MEDIUM")

    def test_high_boundary_starts_above_medium(self):
        record, _out = check("1000.00", "1050.01")
        self.assertIsNotNone(record)
        self.assertEqual(record["Severity"], "HIGH")


class ConfirmRunEmptyJournalTest(unittest.TestCase):
    """Пустой журнал: словесный отказ, не IndexError."""

    def test_empty_journal_refuses_in_words(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "data").mkdir()
            (root / "data" / "user_data.md").write_text(
                "## 1. JOURNAL\n", encoding="utf-8"
            )
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = confirm.run(root)
        self.assertEqual(code, 1)
        self.assertIn("Журнал пуст", out.getvalue())


if __name__ == "__main__":
    unittest.main()
