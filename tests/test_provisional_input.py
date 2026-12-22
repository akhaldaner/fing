"""Тесты сценариев периода и начала пользования для STOCK и RARE."""

import contextlib
import io
import sys
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]  # корень проекта (папка fing)
sys.path.insert(0, str(ROOT / "src"))  # чтобы видеть модули src/

import confirm  # noqa: E402
import consumption  # noqa: E402
import entry  # noqa: E402
import messages  # noqa: E402

TAG = consumption.PROVISIONAL_TAG


class BuildProvisionalCommentTest(unittest.TestCase):
    def test_empty_comment_gives_tag_only(self):
        self.assertEqual(entry.build_provisional_comment(""), TAG)
        self.assertEqual(entry.build_provisional_comment("  "), TAG)

    def test_user_text_kept_and_tag_added_once(self):
        out = entry.build_provisional_comment("  куплен крем ")
        self.assertTrue(out.startswith("куплен крем"))
        self.assertEqual(out.count(TAG), 1)

    def test_existing_tag_not_duplicated(self):
        raw = f"уже есть {TAG}"
        out = entry.build_provisional_comment(raw)
        self.assertEqual(out.count(TAG), 1)


class ResolvePeriodChoiceTest(unittest.TestCase):
    def test_unknown_letter_and_phrase_give_empty_period_ok(self):
        for raw in ("н", "Н", "не определен"):
            self.assertEqual(
                entry.resolve_period_choice(raw, "d", "2026-12-22", date(2026, 12, 22)),
                ("", None),
            )
        self.assertEqual(
            entry.resolve_period_choice("н", "m", "2026-12", date(2026, 12, 22)),
            ("", None),
        )

    def test_empty_enter_is_not_unknown_mode(self):
        self.assertEqual(
            entry.resolve_period_choice("", "d", "2026-12-22", date(2026, 12, 22)),
            ("", "bad"),
        )

    def test_stock_days_min_one_and_long_allowed(self):
        self.assertEqual(
            entry.resolve_period_choice("1", "d", "2026-12-22", date(2026, 12, 22)),
            ("1d", None),
        )
        self.assertEqual(
            entry.resolve_period_choice("75", "d", "2026-12-22", date(2026, 12, 22)),
            ("75d", None),
        )
        self.assertEqual(
            entry.resolve_period_choice("0", "d", "2026-12-22", date(2026, 12, 22)),
            ("", "bad"),
        )

    def test_stock_end_date_computes_inclusive_days(self):
        start = "2026-12-20"
        today = date(2026, 12, 20)
        self.assertEqual(
            entry.resolve_period_choice("2026-12-25", "d", start, today), ("6d", None)
        )
        self.assertEqual(
            entry.resolve_period_choice("20.12.2026", "d", start, today), ("1d", None)
        )

    def test_stock_end_before_start_and_need_start_problems(self):
        today = date(2026, 12, 20)
        self.assertEqual(
            entry.resolve_period_choice("2026-12-19", "d", "2026-12-20", today),
            ("", "before_start"),
        )
        self.assertEqual(
            entry.resolve_period_choice("2026-12-20", "d", "", today),
            ("", "need_start"),
        )

    def test_rare_months_bounds_and_no_date_or_day_period(self):
        start = "2026-12"
        today = date(2026, 12, 22)
        self.assertEqual(
            entry.resolve_period_choice("3", "m", start, today), ("3m", None)
        )
        self.assertEqual(
            entry.resolve_period_choice("3м", "m", start, today), ("3m", None)
        )
        self.assertEqual(
            entry.resolve_period_choice("61", "m", start, today), ("", "bad")
        )
        self.assertEqual(
            entry.resolve_period_choice("15д", "m", start, today), ("", "bad")
        )
        self.assertEqual(
            entry.resolve_period_choice("15.12.2026", "m", start, today), ("", "bad")
        )

    def test_stock_garbage_and_fraction_rejected(self):
        for raw in ("4.5", "мусор", "3м"):
            self.assertEqual(
                entry.resolve_period_choice(raw, "d", "2026-12-22", date(2026, 12, 22)),
                ("", "bad"),
            )


class EntryProvisionalFlowTest(unittest.TestCase):
    def _make_root(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        data = root / "data"
        data.mkdir(parents=True)
        last_day = (date.today() - timedelta(days=5)).isoformat()
        last_id = f"A-{last_day.replace('-', '')}-01"
        lines = [
            "# Синтетика",
            "",
            "## 1. ЖУРНАЛ",
            "| ID | Date | Sign | Type | Category | EffCategory | Amount | Period | Start | Balance | Cashback | Ref | Comment |",
            "|---|---|---|---|---|---|---|---|---|---|---|---|---|",
            f"| {last_id} | {last_day} | + | INCOME | зарплата | - | 10000.00 |  |  | 10000.00 |  |  |  |",
            "",
            "## 2. КАЛЕНДАРЬ",
            "",
        ]
        (data / "user_data.md").write_text("\n".join(lines), encoding="utf-8")
        (data / "model.json").write_text("{}", encoding="utf-8")
        return root

    def _run(self, inputs):
        root = self._make_root()
        src = root / "data" / "user_data.md"
        before = src.read_text(encoding="utf-8")
        out = io.StringIO()
        with mock.patch("builtins.input", side_effect=inputs), mock.patch(
            "entry.ask_category", return_value=("крем", "COMP_CARE")
        ), mock.patch("entry.publication.publish", return_value=0), mock.patch(
            "confirm.ask_cash_check", return_value=(None, None)
        ), contextlib.redirect_stdout(
            out
        ):
            code = entry.run(root)
        text = src.read_text(encoding="utf-8")
        cells = (
            confirm.fields(confirm.journal_rows(text.splitlines())[-1])
            if code == 0
            else None
        )
        return code, before, text, out.getvalue(), cells

    def test_scenario_1_stock_unknown_start_skips_period(self):
        code, _b, _t, _o, cells = self._run(["2", "", "2000", "н", "коммент"])
        self.assertEqual(code, 0)
        self.assertEqual(cells[3], "STOCK")
        self.assertEqual(cells[7], "")
        self.assertEqual(cells[8], "")
        self.assertIn(TAG, cells[12])
        self.assertIn("коммент", cells[12])

    def test_scenario_1_rare_unknown_start_skips_period(self):
        code, _b, _t, _o, cells = self._run(["3", "", "3000", "н", "курс"])
        self.assertEqual(code, 0)
        self.assertEqual(cells[3], "RARE")
        self.assertEqual(cells[7], "")
        self.assertEqual(cells[8], "")
        self.assertIn(TAG, cells[12])

    def test_scenario_2_known_start_unknown_period(self):
        today = date.today().isoformat()
        code, _b, _t, _o, cells = self._run(["2", "", "2000", today, "н", "запас"])
        self.assertEqual(code, 0)
        self.assertEqual(cells[7], "")
        self.assertEqual(cells[8], today)
        self.assertIn(TAG, cells[12])
        self.assertIn("запас", cells[12])

    def test_scenario_3_anchor_c_days_period_confirmed_without_tag(self):
        today = date.today().isoformat()
        code, _b, _t, _o, cells = self._run(["2", "", "2000", "с", "75", "корм"])
        self.assertEqual(code, 0)
        self.assertEqual(cells[7], "75d")
        self.assertEqual(cells[8], today)
        self.assertNotIn(TAG, cells[12])
        self.assertIn("корм", cells[12])

    def test_scenario_3_end_date_auto_days_confirmed(self):
        end_day = date.today() + timedelta(days=39)
        end_raw = end_day.strftime("%d.%m.%Y")
        code, _b, _t, _o, cells = self._run(["2", "", "1000", "с", end_raw, "пачка"])
        self.assertEqual(code, 0)
        self.assertEqual(cells[7], "40d")
        self.assertNotIn(TAG, cells[12])

    def test_start_before_purchase_rejected_and_equal_allowed(self):
        op_day = date.today() - timedelta(days=1)
        bad_start = (op_day - timedelta(days=1)).isoformat()
        op_iso = op_day.isoformat()
        code, _b, _t, out, cells = self._run(
            ["2", op_iso, "1000", bad_start, op_iso, "10", ""]
        )
        self.assertEqual(code, 0)
        self.assertIn("раньше даты покупки", out)
        self.assertEqual(cells[8], op_iso)
        self.assertEqual(cells[7], "10d")
        self.assertNotIn(TAG, cells[12])

    def test_future_start_and_future_end_allowed(self):
        future_start_d = date.today() + timedelta(days=10)
        future_end_d = future_start_d + timedelta(days=19)
        end_raw = future_end_d.strftime("%d.%m.%Y")
        code, _b, _t, _o, cells = self._run(
            ["2", "", "1000", future_start_d.isoformat(), end_raw, "будущее"]
        )
        self.assertEqual(code, 0)
        self.assertEqual(cells[8], future_start_d.isoformat())
        self.assertEqual(cells[7], "20d")

    def test_end_before_start_reprompts_period(self):
        past_end = (date.today() - timedelta(days=1)).isoformat()
        code, _b, _t, out, cells = self._run(["2", "", "1000", "с", past_end, "15", ""])
        self.assertEqual(code, 0)
        self.assertIn("раньше даты начала", out)
        self.assertEqual(cells[7], "15d")

    def test_exit_at_start_cancels_without_write(self):
        code, before, after, _o, _c = self._run(["2", "", "1000", "выход"])
        self.assertEqual(code, 1)
        self.assertEqual(after, before)

    def test_exit_at_period_cancels_without_write(self):
        code, before, after, _o, _c = self._run(["2", "", "1000", "с", "отмена"])
        self.assertEqual(code, 1)
        self.assertEqual(after, before)

    def test_user_typed_tag_not_duplicated(self):
        code, _b, _t, _o, cells = self._run(["2", "", "1000", "н", f"метка {TAG}"])
        self.assertEqual(code, 0)
        self.assertEqual(cells[12].count(TAG), 1)
