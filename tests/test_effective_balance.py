"""Тесты единого расчета эффективного остатка и хвоста исправлений."""

import sys
import tempfile
import unittest
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import confirm  # noqa: E402
import dates  # noqa: E402
import entry  # noqa: E402
import validate  # noqa: E402


def vrow(rid, sign, amount, balance="", ref="", typ="INCOME"):
    return {
        "id": rid,
        "date": "2026-12-23",
        "sign": sign,
        "type": typ,
        "category": "a",
        "eff_category": "-",
        "amount": amount,
        "period": "",
        "start": "",
        "balance": balance,
        "cashback": "",
        "ref": ref,
        "comment": "",
    }


class EffectiveBalanceTest(unittest.TestCase):
    def test_correction_tail_added_to_last_anchor(self):
        rows = [
            {"balance": "2745.54", "sign": "-", "amount": "1254.66"},
            {"balance": "2800.78", "sign": "+", "amount": "55.24"},
            {"balance": "", "sign": "-", "amount": "55.24"},
            {"balance": "", "sign": "+", "amount": "53.24"},
        ]
        self.assertEqual(dates.effective_balance(rows), Decimal("2798.78"))

    def test_new_anchor_resets_tail_and_reclass_ignored(self):
        rows = [
            {"balance": "100.00", "sign": "+", "amount": "100.00"},
            {"balance": "", "sign": "", "amount": "0.00"},
            {"balance": "", "sign": "+", "amount": "20.00"},
            {"balance": "130.00", "sign": "+", "amount": "10.00"},
            {"balance": "", "sign": "-", "amount": "5.00"},
        ]
        self.assertEqual(dates.effective_balance(rows), Decimal("125.00"))
        self.assertIsNone(dates.effective_balance([]))
        self.assertIsNone(
            dates.effective_balance([{"balance": "", "sign": "+", "amount": "10"}])
        )

    def test_entry_last_balance_uses_shared_function(self):
        day = "2026-12-23"
        lines = [
            entry.build_line(
                row_id="A-1",
                day=day,
                sign="+",
                op_type="INCOME",
                category="a",
                eff_category="-",
                amount=Decimal("100.00"),
                balance="100.00",
            ),
            entry.build_line(
                row_id="A-2",
                day=day,
                sign="-",
                op_type="INCOME",
                category="a",
                eff_category="-",
                amount=Decimal("30.00"),
                ref="A-1",
                comment="отмена ошибочной записи",
            ),
            entry.build_line(
                row_id="A-3",
                day=day,
                sign="+",
                op_type="INCOME",
                category="a",
                eff_category="-",
                amount=Decimal("20.00"),
                ref="A-1",
                comment="корректная запись",
            ),
        ]
        with mock.patch(
            "dates.effective_balance", wraps=dates.effective_balance
        ) as spy:
            got = entry.last_balance(lines)
        self.assertTrue(spy.called)
        self.assertEqual(got, "90.00")
        self.assertEqual(entry.last_balance([]), "")


class ValidatorTailInfoTest(unittest.TestCase):
    def setUp(self):
        validate.ERRORS[:] = []
        validate.WARNINGS[:] = []
        validate.INFO[:] = []

    def tearDown(self):
        validate.ERRORS[:] = []
        validate.WARNINGS[:] = []
        validate.INFO[:] = []

    def test_only_ref_tail_gives_info_without_warning(self):
        rows = [
            vrow("A-1", "+", "2800.78", balance="2800.78"),
            vrow("A-2", "-", "2800.78", ref="A-1"),
            vrow("A-3", "+", "2798.78", ref="A-1"),
        ]
        validate.validate_journal(rows, {})
        self.assertEqual(validate.ERRORS, [])
        self.assertEqual(validate.WARNINGS, [])
        self.assertTrue(
            any("учтены исправления на -2.00" in s for s in validate.INFO),
            msg=str(validate.INFO),
        )

    def test_manual_empty_balance_tail_keeps_warning(self):
        rows = [
            vrow("A-1", "+", "100.00", balance="100.00"),
            vrow("A-2", "-", "10.00"),
        ]
        validate.validate_journal(rows, {})
        self.assertEqual(len(validate.WARNINGS), 1)
        self.assertIn("непроведенные операции на -10.00", validate.WARNINGS[0])


class ConfirmUsesEffectiveBalanceTest(unittest.TestCase):
    def test_confirm_writes_effective_balance_not_stale_anchor(self):
        day = (date.today() - timedelta(days=1)).isoformat()
        row_id = f"A-{date.today():%Y%m%d}-CONF"
        raw_lines = [
            entry.build_line(
                row_id="A-1",
                day=day,
                sign="+",
                op_type="INCOME",
                category="a",
                eff_category="-",
                amount=Decimal("100.00"),
                balance="100.00",
            ),
            entry.build_line(
                row_id="A-2",
                day=day,
                sign="-",
                op_type="INCOME",
                category="a",
                eff_category="-",
                amount=Decimal("30.00"),
                ref="A-1",
            ),
            entry.build_line(
                row_id="A-3",
                day=day,
                sign="+",
                op_type="INCOME",
                category="a",
                eff_category="-",
                amount=Decimal("20.00"),
                ref="A-1",
            ),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            data = root / "data"
            data.mkdir()
            src = data / "user_data.md"
            text = "\n".join(["## 1. JOURNAL"] + raw_lines) + "\n"
            src.write_text(text, encoding="utf-8")

            with mock.patch.object(
                confirm, "ask_cash_check", return_value=(None, None)
            ), mock.patch.object(
                confirm.convert_user,
                "parse_user_data",
                return_value=([], [], [], [], [], []),
            ), mock.patch.object(
                confirm.convert_user, "build_model_json", return_value={}
            ), mock.patch.object(
                confirm, "apply_cash_result", side_effect=lambda lines, d, s, m: lines
            ), mock.patch.object(
                confirm.storage, "write_atomic"
            ) as write_mock, mock.patch.object(
                confirm, "_publish", return_value=0
            ), mock.patch(
                "builtins.input", side_effect=AssertionError("unexpected input")
            ):
                code = confirm.run(root)

            self.assertEqual(code, 0)
            self.assertTrue(write_mock.called)
            written = write_mock.call_args[0][1]
            conf_lines = [l for l in written if row_id in l]
            self.assertEqual(len(conf_lines), 1)
            self.assertEqual(confirm.fields(conf_lines[0])[9], "90.00")


if __name__ == "__main__":
    unittest.main()
