"""Тесты диалогов закрытия замера и расширенной правки периода: шаг Д.3б."""

import csv
import io
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import date
from pathlib import Path
from unittest import mock
from unittest.mock import MagicMock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import confirm  # noqa: E402
import consumption  # noqa: E402
import correct  # noqa: E402
import messages  # noqa: E402
import schema  # noqa: E402
import view  # noqa: E402

TAG = consumption.PROVISIONAL_TAG

BASE = {
    "id": "A-20261210-01",
    "date": "2026-12-10",
    "sign": "-",
    "type": "STOCK",
    "category": "крем",
    "eff_category": "Уход",
    "amount": "1500.00",
    "period": "",
    "start": "",
    "balance": "",
    "cashback": "",
    "ref": "",
    "comment": f"покупка {TAG}",
}


def dict_row(**over):
    data = dict(BASE)
    data.update(over)
    return data


def make_line(**over):
    row = dict_row(**over)
    return "| " + " | ".join(row[k] for k in schema.JOURNAL_COLUMNS) + " |"


class AskMeasureValuesTest(unittest.TestCase):
    def test_stock_dates_inclusive_days(self):
        with mock.patch(
            "builtins.input", side_effect=["2026-12-12", "2026-12-26"]
        ), redirect_stdout(io.StringIO()):
            got = correct.ask_measure_values(make_orig_cells(), date(2026, 12, 23))
        self.assertEqual(got, ("15d", "2026-12-12"))

    def test_stock_reprompts_bad_dates_and_empty_enter(self):
        out = io.StringIO()
        inputs = [
            "2026-12-09",
            "abc",
            "2026-12-10",
            "2026-12-09",
            "",
            "с",
        ]
        with mock.patch("builtins.input", side_effect=inputs), redirect_stdout(out):
            got = correct.ask_measure_values(make_orig_cells(), date(2026, 12, 23))
        self.assertEqual(got, ("14d", "2026-12-10"))
        text = out.getvalue()
        self.assertEqual(text.count(messages.ECON_DATE_BAD), 2)
        self.assertIn(
            messages.START_BEFORE_PURCHASE.format(purchase_day="2026-12-10"), text
        )
        self.assertIn(messages.PERIOD_END_BEFORE_START, text)

    def test_stock_exit_word_cancels(self):
        for inputs in (["выход"], ["2026-12-12", "выход"]):
            with mock.patch("builtins.input", side_effect=inputs), redirect_stdout(
                io.StringIO()
            ):
                self.assertIsNone(
                    correct.ask_measure_values(make_orig_cells(), date(2026, 12, 23))
                )

    def test_rare_month_formats_and_period_bounds_reprompt(self):
        out = io.StringIO()
        inputs = ["2", "февраль 2027", "0", "61", "3d", "3m"]
        orig = make_orig_cells(op_type="RARE")
        with mock.patch("builtins.input", side_effect=inputs), redirect_stdout(out):
            got = correct.ask_measure_values(orig, date(2026, 12, 23))
        self.assertEqual(got, ("3m", "2027-02"))
        text = out.getvalue()
        self.assertEqual(text.count(messages.MEASURE_START_MONTH_BAD), 1)
        self.assertEqual(text.count(messages.PERIOD_MONTHS_BAD), 3)

    def test_rare_current_month_letter_t(self):
        with mock.patch("builtins.input", side_effect=["т", "2"]), redirect_stdout(
            io.StringIO()
        ):
            got = correct.ask_measure_values(
                make_orig_cells(op_type="RARE"), date(2026, 12, 23)
            )
        self.assertEqual(got, ("2m", "2026-12"))


def make_orig_cells(op_type="STOCK"):
    row = dict_row(type=op_type)
    return [row[k] for k in schema.JOURNAL_COLUMNS]


class CloseMeasurementByIdTest(unittest.TestCase):
    def _run_close(self, rid, inputs, extra_lines=(), base_over=None):
        over = dict(base_over or {})
        line = make_line(**over)
        rows = [line] + list(extra_lines)
        src = MagicMock()
        with mock.patch.object(
            correct, "_load", return_value=(src, (rows, rows))
        ), mock.patch.object(correct, "_publish", return_value=0) as pub, mock.patch(
            "builtins.input", side_effect=inputs
        ), redirect_stdout(
            io.StringIO()
        ) as buf:
            code = correct.close_measurement_by_id(ROOT, rid, today=date(2026, 12, 23))
        out = buf.getvalue()
        return code, pub, out

    def test_success_builds_pair_and_publishes(self):
        code, pub, _out = self._run_close(
            "A-20261210-01", ["2026-12-12", "2026-12-26", "д"]
        )
        self.assertEqual(code, 0)
        self.assertTrue(pub.called)
        new_lines = pub.call_args[0][4]
        self.assertEqual(len(new_lines), 2)
        new_cells = confirm.fields(new_lines[1])
        self.assertEqual(new_cells[7], "15d")
        self.assertEqual(new_cells[8], "2026-12-12")
        self.assertEqual(new_cells[11], "A-20261210-01")
        self.assertNotIn(TAG, new_cells[12])

    def test_confirm_no_writes_nothing(self):
        code, pub, _out = self._run_close(
            "A-20261210-01", ["2026-12-12", "2026-12-26", "н"]
        )
        self.assertEqual(code, 1)
        pub.assert_not_called()

    def test_confirm_empty_enter_reprompts(self):
        code, pub, out = self._run_close(
            "A-20261210-01", ["2026-12-12", "2026-12-26", "", "д"]
        )
        self.assertEqual(code, 0)
        self.assertTrue(pub.called)
        self.assertIn(messages.YES_NO_BAD, out)

    def test_non_provisional_refused_without_write(self):
        code, pub, out = self._run_close(
            "A-20261210-01", [], base_over={"period": "30d", "comment": ""}
        )
        self.assertEqual(code, 1)
        pub.assert_not_called()
        self.assertIn(messages.VIEW_PERIOD_NOT_PROVISIONAL, out)

    def test_already_fixed_provisional_refused(self):
        rev = make_line(
            id="A-20261220-01",
            date="2026-12-20",
            sign="+",
            ref="A-20261210-01",
        )
        code, pub, out = self._run_close("A-20261210-01", [], extra_lines=[rev])
        self.assertEqual(code, 1)
        pub.assert_not_called()
        self.assertIn(messages.CORRECT_ALREADY_FIXED.format(rid="A-20261210-01"), out)


class ViewPeriodsMenuTest(unittest.TestCase):
    def _write_journal(self, rows):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        data = root / "data"
        data.mkdir(parents=True)
        with (data / schema.JOURNAL_FILE_NAME).open("w", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=schema.JOURNAL_COLUMNS)
            writer.writeheader()
            for item in rows:
                writer.writerow(item)
        return root

    def test_print_periods_needs_no_input(self):
        root = self._write_journal([dict_row()])
        out = io.StringIO()
        with mock.patch(
            "builtins.input",
            side_effect=AssertionError("print_periods must not read input"),
        ), redirect_stdout(out):
            code = view.print_periods(root)
        self.assertEqual(code, 0)
        self.assertIn("A-20261210-01", out.getvalue())

    def test_run_periods_no_answer_keeps_data_untouched(self):
        root = self._write_journal([dict_row()])
        with mock.patch("builtins.input", side_effect=["н"]), mock.patch(
            "correct.close_measurement_by_id", return_value=0
        ) as closer, redirect_stdout(io.StringIO()):
            code = view.run_periods(root)
        self.assertEqual(code, 0)
        closer.assert_not_called()

    def test_run_periods_empty_provisional_asks_nothing(self):
        root = self._write_journal(
            [dict_row(period="30d", start="2026-12-01", comment="")]
        )
        with mock.patch(
            "builtins.input",
            side_effect=AssertionError("no provisional rows to close"),
        ), redirect_stdout(io.StringIO()):
            code = view.run_periods(root)
        self.assertEqual(code, 0)

    def test_run_periods_bad_id_reprompts_then_closes_and_reprints(self):
        root = self._write_journal([dict_row()])
        out = io.StringIO()
        with mock.patch(
            "builtins.input", side_effect=["да", "WRONG-ID", "A-20261210-01"]
        ), mock.patch(
            "correct.close_measurement_by_id", return_value=0
        ) as closer, redirect_stdout(
            out
        ):
            code = view.run_periods(root)
        self.assertEqual(code, 0)
        closer.assert_called_once_with(root, "A-20261210-01")
        text = out.getvalue()
        self.assertIn(messages.VIEW_PERIOD_NOT_PROVISIONAL, text)
        self.assertEqual(text.count(messages.VIEW_PERIODS_PROVISIONAL_TITLE), 2)

    def test_run_periods_exit_word_at_id_cancels_without_close(self):
        root = self._write_journal([dict_row()])
        with mock.patch("builtins.input", side_effect=["д", "выход"]), mock.patch(
            "correct.close_measurement_by_id", return_value=0
        ) as closer, redirect_stdout(io.StringIO()):
            code = view.run_periods(root)
        self.assertEqual(code, 1)
        closer.assert_not_called()


class FixPeriodExtendedTest(unittest.TestCase):
    def _call_fix_period(self, orig, inputs):
        line = make_line(**orig)
        rows = [line]
        with mock.patch.object(correct, "_publish", return_value=0) as pub, mock.patch(
            "builtins.input", side_effect=inputs
        ), redirect_stdout(io.StringIO()) as buf:
            code = correct._fix_period(
                ROOT, MagicMock(), rows, rows, confirm.fields(line), date(2026, 12, 23)
            )
        new_lines = pub.call_args[0][4] if pub.called else []
        return code, pub, new_lines, buf.getvalue()

    def test_rare_period_fix_months_with_reprompt(self):
        code, pub, new_lines, out = self._call_fix_period(
            {"type": "RARE", "period": "2m", "start": "2026-11", "comment": ""},
            ["3d", "0", "61", "3"],
        )
        self.assertEqual(code, 0)
        self.assertTrue(pub.called)
        new_cells = confirm.fields(new_lines[1])
        self.assertEqual(new_cells[7], "3m")
        self.assertEqual(new_cells[8], "2026-11")
        self.assertEqual(out.count(messages.PERIOD_MONTHS_BAD), 3)

    def test_stock_empty_provisional_period_accepted(self):
        code, pub, new_lines, _out = self._call_fix_period({}, ["0", "40"])
        self.assertEqual(code, 0)
        self.assertTrue(pub.called)
        new_cells = confirm.fields(new_lines[1])
        self.assertEqual(new_cells[7], "40d")
        self.assertNotIn(TAG, new_cells[12])

    def test_same_period_reprompts(self):
        code, pub, new_lines, out = self._call_fix_period(
            {"period": "30d", "start": "2026-12-01", "comment": ""},
            ["30d", "45"],
        )
        self.assertEqual(code, 0)
        self.assertTrue(pub.called)
        self.assertEqual(confirm.fields(new_lines[1])[7], "45d")
        self.assertIn(messages.CORRECT_PERIOD_SAME, out)

    def test_exit_word_cancels_period_fix(self):
        code, pub, _new_lines, _out = self._call_fix_period({}, ["выход"])
        self.assertEqual(code, 1)
        pub.assert_not_called()

    def test_run_fix_offers_period_choice_for_rare(self):
        line = make_line(type="RARE", period="2m", start="2026-11", comment="")
        rows = [line]
        with mock.patch.object(
            correct, "_load", return_value=(MagicMock(), (rows, rows))
        ), mock.patch.object(correct.cli, "choose", return_value=1), mock.patch.object(
            correct, "_fix_period", return_value=0
        ) as fix_mock, mock.patch(
            "builtins.input", side_effect=["з", "A-20261210-01"]
        ), redirect_stdout(
            io.StringIO()
        ):
            code = correct.run_fix(ROOT)
        self.assertEqual(code, 0)
        self.assertTrue(fix_mock.called)


if __name__ == "__main__":
    unittest.main()
