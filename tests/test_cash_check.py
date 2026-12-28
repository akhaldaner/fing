"""Сверка кассы с банком [spec:cash-confirmation]: полосы по MODEL, формулировки, границы."""

import contextlib
from decimal import Decimal
import io
import sys
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import confirm  # noqa: E402
import convert_user  # noqa: E402


def check(balance, bank, model=None):
    """Сверка с подменённым вводом: вернуть [находка, вывод]."""
    out = io.StringIO()
    kwargs = {} if model is None else {"model": model}
    with mock.patch("builtins.input", return_value=bank), contextlib.redirect_stdout(
        out
    ):
        record, _delta = confirm.ask_cash_check(balance, **kwargs)
    return record, out.getvalue()


class PromptContextTest(unittest.TestCase):
    """До вопроса о банке показан расчетный остаток и смысл сверки."""

    def test_cash_check_shows_computed_before_prompt(self):
        out = io.StringIO()
        seen = {}

        def fake_input(_prompt):
            seen["before"] = out.getvalue()
            return ""

        with mock.patch(
            "builtins.input", side_effect=fake_input
        ), contextlib.redirect_stdout(out):
            confirm.ask_cash_check("1234.56")

        before = seen["before"]
        self.assertIn("расчетный остаток", before.lower())
        self.assertRegex(before, r"1\s*234\.56")


class BandsTest(unittest.TestCase):
    """Полосы spec:cash-confirmation; дефолты: rounding=1.00, soft=15.00, medium=50.00."""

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

    def test_soft_band_with_subkopeck_balance(self):
        record, out = check("1000.006", "1001.01")
        self.assertIsNone(record)
        self.assertIn("Мягкое расхождение", out)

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


class SoftAccumulationTest(unittest.TestCase):
    """Накопление мягких расхождений: счетчик в MODEL, эскалация, обнуление."""

    def _today_month(self):
        return date.today().strftime("%Y-%m")

    def _prev_month(self):
        first = date.today().replace(day=1)
        return (first - timedelta(days=1)).strftime("%Y-%m")

    def test_crossing_soft_limit_escalates(self):
        model = {
            "discrepancy_soft_month": self._today_month(),
            "discrepancy_soft_accumulated": "12.00",
        }
        out = io.StringIO()
        with mock.patch(
            "builtins.input", return_value="1005.00"
        ), contextlib.redirect_stdout(out):
            record, delta = confirm.ask_cash_check("1000.00", model)
        self.assertIsNotNone(record)
        self.assertEqual(record["Severity"], "MEDIUM")
        self.assertIn("accumulated=17.00", record["Event"])
        self.assertEqual(delta, Decimal("-12.00"))

    def test_soft_after_escalation_adds_only(self):
        model = {
            "discrepancy_soft_month": self._today_month(),
            "discrepancy_soft_accumulated": "0.00",
        }
        out = io.StringIO()
        with mock.patch(
            "builtins.input", return_value="1005.00"
        ), contextlib.redirect_stdout(out):
            record, delta = confirm.ask_cash_check("1000.00", model)
        self.assertIsNone(record)
        self.assertEqual(delta, Decimal("5.00"))

    def test_month_rollover_resets_counter(self):
        model = {
            "discrepancy_soft_month": self._prev_month(),
            "discrepancy_soft_accumulated": "12.00",
        }
        out = io.StringIO()
        with mock.patch(
            "builtins.input", return_value="1003.00"
        ), contextlib.redirect_stdout(out):
            record, delta = confirm.ask_cash_check("1000.00", model)
        self.assertIsNone(record)
        self.assertEqual(delta, Decimal("3.00"))


class CashWriteAtomicityTest(unittest.TestCase):
    """Сбой записи не оставляет ни находку, ни приращение счетчика."""

    def test_failed_write_leaves_file_untouched(self):
        today = date.today()
        prev = (today - timedelta(days=2)).isoformat()
        text = "\n".join(
            [
                "## 1. JOURNAL",
                "| ID|Date|Sign|Type|Category|EffCategory|Amount|Period|Start|Balance|Cashback|Ref|Comment|",
                "| ---|---|---|---|---|---|---|---|---|---|---|---|---|",
                f"| A-{prev.replace('-', '')}-01|{prev}|-|REG|food|Еда|100.00| | |1000.00| | | |",
                "",
                "## 4. MODEL",
                "",
                "### 4.1. Параметры",
                "| Parameter|Value|",
                "| ---|---|",
                "| Currency|RUB|",
                "",
                "=== END USER DATA ===",
                "",
            ]
        )
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "data").mkdir()
            src = root / "data" / "user_data.md"
            src.write_text(text, encoding="utf-8")
            before = src.read_bytes()
            with mock.patch("builtins.input", return_value="1012.00"), mock.patch(
                "confirm.storage.write_atomic", side_effect=OSError("disk full")
            ):
                with self.assertRaises(OSError):
                    confirm.run(root)
            self.assertEqual(src.read_bytes(), before)


class SoftCounterModelKeysTest(unittest.TestCase):
    """D-075 (накопление мягких расхождений): ключи счетчика доезжают до model.json."""

    def test_build_model_passes_counter_keys(self):
        params = {
            "discrepancy_soft_month": "2026-12",
            "discrepancy_soft_accumulated": "12.00",
        }
        model = convert_user.build_model_json(params, {})
        self.assertEqual(model["discrepancy_soft_month"], "2026-12")
        self.assertEqual(model["discrepancy_soft_accumulated"], "12.00")


class OpenLayerCreationLiveTest(unittest.TestCase):
    """D-074 (создание подблоков MODEL): находка сверки кассы при
    отсутствии user_data.md MODEL 4.2 создает подблок канонически вместо молчаливой потери."""

    def test_missing_open_layer_creates_section_with_record(self):
        today = date.today()
        prev = (today - timedelta(days=2)).isoformat()
        text = "\n".join(
            [
                "## 1. JOURNAL",
                "| ID|Date|Sign|Type|Category|EffCategory|Amount|Period|Start|Balance|Cashback|Ref|Comment|",
                "| ---|---|---|---|---|---|---|---|---|---|---|---|---|",
                f"| A-{prev.replace('-', '')}-01|{prev}|-|REG|food|Еда|100.00| | |1000.00| | | |",
                "",
                "## 4. MODEL",
                "",
                "### 4.1. Параметры",
                "| Parameter|Value|",
                "| ---|---|",
                "| Currency|RUB|",
                "| DebtAsOfDate|" + prev + "|",
                "| L_norm|300.00|",
                "| L_norm_food|150.00|",
                "| L_norm_household|80.00|",
                "| L_norm_health|40.00|",
                "| L_norm_care|30.00|",
                "",
                "=== END USER DATA ===",
                "",
            ]
        )
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "data").mkdir()
            src = root / "data" / "user_data.md"
            src.write_text(text, encoding="utf-8")
            out = io.StringIO()
            with mock.patch(
                "builtins.input",
                side_effect=["1040.00", "н", "да"],
            ), mock.patch(
                "confirm._publish", return_value=0
            ), mock.patch(
                "publication.publish", return_value=0
            ), contextlib.redirect_stdout(out):
                code = confirm.run(root)
            self.assertEqual(code, 0)
            result = src.read_text(encoding="utf-8")
            self.assertIn("### 4.2", result)
            self.assertIn("Создан раздел", out.getvalue())
            records = confirm.open_d_records(result.splitlines())
            self.assertEqual(len(records), 1)
            self.assertEqual(records[0]["Class"], "CASH")
            self.assertEqual(records[0]["Severity"], "MEDIUM")
            self.assertIn("Проблемы", records[0]["Action"])
            self.assertEqual(len(confirm.journal_rows(result.splitlines())), 2)


if __name__ == "__main__":
    unittest.main()
