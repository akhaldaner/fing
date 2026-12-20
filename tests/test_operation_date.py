"""Экономическая дата операции: проверка, переспрос, запись в журнал (D-078 (экономическая дата операции))."""

import contextlib
import io
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import entry  # noqa: E402
import messages  # noqa: E402
import plan  # noqa: E402


class ResolveOperationDateTest(unittest.TestCase):
    """Чистая проверка даты: пустой ввод - сегодня, четыре причины отказа."""

    LAST = date(2026, 12, 15)
    TODAY = date(2026, 12, 20)

    def test_empty_means_today(self):
        self.assertEqual(
            entry.resolve_operation_date("", self.LAST, self.TODAY),
            ("2026-12-20", None),
        )

    def test_wide_format_accepted(self):
        self.assertEqual(
            entry.resolve_operation_date("16.12.2026", self.LAST, self.TODAY),
            ("2026-12-16", None),
        )

    def test_equal_to_last_date_allowed(self):
        self.assertEqual(
            entry.resolve_operation_date("2026-12-15", self.LAST, self.TODAY),
            ("2026-12-15", None),
        )

    def test_before_last_rejected(self):
        self.assertEqual(
            entry.resolve_operation_date("2026-12-14", self.LAST, self.TODAY),
            ("2026-12-14", "before_last"),
        )

    def test_future_rejected(self):
        self.assertEqual(
            entry.resolve_operation_date("2026-12-21", self.LAST, self.TODAY),
            ("2026-12-21", "future"),
        )

    def test_closed_month_rejected_with_priority_over_before_last(self):
        self.assertEqual(
            entry.resolve_operation_date(
                "2026-11-20", self.LAST, self.TODAY, closed_months={"2026-11"}
            ),
            ("2026-11-20", "closed_month"),
        )

    def test_garbage_rejected(self):
        self.assertEqual(
            entry.resolve_operation_date("не дата", self.LAST, self.TODAY),
            ("", "bad"),
        )


class ClosedMonthsValueTest(unittest.TestCase):
    def test_list_string_parsed(self):
        self.assertEqual(
            entry.closed_months_from_value("2026-11, 2026-09"),
            {"2026-11", "2026-09"},
        )

    def test_empty_or_none_gives_empty_set(self):
        self.assertEqual(entry.closed_months_from_value(None), set())
        self.assertEqual(entry.closed_months_from_value(" "), set())


class AskOperationDateTest(unittest.TestCase):
    LAST = date(2026, 12, 15)
    TODAY = date(2026, 12, 20)

    def _ask(self, inputs, closed_months=()):
        out = io.StringIO()
        with mock.patch(
            "builtins.input", side_effect=inputs
        ), contextlib.redirect_stdout(out):
            value = entry.ask_operation_date(
                self.LAST, self.TODAY, closed_months=closed_months
            )
        return value, out.getvalue()

    def test_enter_returns_today(self):
        value, _ = self._ask([""])
        self.assertEqual(value, self.TODAY)

    def test_reprompts_with_reason_until_valid(self):
        value, out = self._ask(["не дата", "2099-01-01", "16.12.2026"])
        self.assertEqual(value, date(2026, 12, 16))
        self.assertIn("другом формате", out)
        self.assertIn("позже сегодняшнего дня", out)

    def test_exit_word_returns_none(self):
        value, _ = self._ask(["отмена"])
        self.assertIsNone(value)


class ConsumeEconDateTest(unittest.TestCase):
    """Поток 'исполнено': строка -> дата -> сумма -> комментарий."""

    def _journal_lines(self, text):
        rows = []
        in_journal = False
        for line in text.splitlines():
            if line.startswith("## 1."):
                in_journal = True
            elif line.startswith("## "):
                in_journal = False
            elif in_journal and line.startswith("| A-"):
                rows.append(line)
        return rows

    def _run(self, inputs, closed=""):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        (root / "data").mkdir()
        src = root / "data" / "user_data.md"
        text = (
            "\n".join(
                [
                    "## 1. JOURNAL",
                    "| ID | Date | Sign | Type | Category | EffCategory | Amount | Period | Start | Balance | Cashback | Ref | Comment |",
                    "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
                    "| A-20261215-01 | 2026-12-15 | + | INFO | balance_confirmation | - | 0.00 | | | 10000.00 | | | |",
                    "",
                    "## 3. CALENDAR",
                    "| Date | Event | Amount | Type | Lifecycle | Flag | JournalRef | Comment |",
                    "| --- | --- | --- | --- | --- | --- | --- | --- |",
                    "| 2026-12-16 | ЖКХ | -3500.00 | ESSENT | PLANNED | | | |",
                    "",
                    "## 4. MODEL",
                    "### 4.1. Параметры",
                    "| Parameter | Value |",
                    "| --- | --- |",
                    f"| LnormCompletedFullMonths | {closed} |",
                    "",
                    "=== END USER DATA ===",
                ]
            )
            + "\n"
        )
        src.write_text(text, encoding="utf-8")
        before = src.read_bytes()
        out = io.StringIO()
        with mock.patch("builtins.input", side_effect=inputs), mock.patch.object(
            plan, "_publish", return_value=0
        ), contextlib.redirect_stdout(out):
            code = plan.run_consume(root)
        after = src.read_bytes()
        return code, out.getvalue(), before == after, src.read_text(encoding="utf-8")

    def test_econ_date_written_to_journal(self):
        code, _out, unchanged, text = self._run(
            ["", "1", "16.12.2026", "1", "чек из банка"]
        )
        self.assertEqual(code, 0)
        self.assertFalse(unchanged)
        cells = plan.confirm.fields(self._journal_lines(text)[-1])
        self.assertTrue(cells[0].startswith("A-20261216-"))
        self.assertEqual(cells[1], "2026-12-16")
        self.assertEqual(cells[6], "3500.00")
        self.assertEqual(cells[9], "6500.00")
        self.assertIn("чек из банка", cells[12])

    def test_future_date_reprompts(self):
        code, out, _unchanged, text = self._run(
            ["", "1", "2099-01-01", "16.12.2026", "1", ""]
        )
        self.assertEqual(code, 0)
        self.assertIn("позже сегодняшнего дня", out)
        cells = plan.confirm.fields(self._journal_lines(text)[-1])
        self.assertEqual(cells[1], "2026-12-16")

    def test_closed_month_reprompts(self):
        code, out, _unchanged, text = self._run(
            ["", "1", "2026-11-20", "16.12.2026", "1", ""], closed="2026-11"
        )
        self.assertEqual(code, 0)
        self.assertIn("уже закрыт", out)
        cells = plan.confirm.fields(self._journal_lines(text)[-1])
        self.assertEqual(cells[1], "2026-12-16")

    def test_exit_at_date_cancels_without_write(self):
        code, _out, unchanged, _text = self._run(["", "1", "выход"])
        self.assertEqual(code, 1)
        self.assertTrue(unchanged)


class EntryEconDateTest(unittest.TestCase):
    """Экономическая дата операции в команде записи и сверка кассы день в день."""

    def _make_root(self, closed=""):
        import tempfile
        from datetime import date, timedelta
        from pathlib import Path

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
            "### 4.1. Параметры",
            "| Параметр | Значение |",
            "|---|---|",
            f"| LnormCompletedFullMonths | {closed} |",
            "",
        ]
        (data / "user_data.md").write_text("\n".join(lines), encoding="utf-8")
        (data / "model.json").write_text("{}", encoding="utf-8")
        return root

    def _run_entry(self, inputs, closed=""):
        import contextlib
        import io
        from unittest import mock

        import confirm
        import entry

        root = self._make_root(closed=closed)
        src = root / "data" / "user_data.md"
        before = src.read_text(encoding="utf-8")
        out = io.StringIO()
        with mock.patch("builtins.input", side_effect=inputs), mock.patch(
            "entry.publication.publish", return_value=0
        ), mock.patch("confirm.ask_cash_check", return_value=(None, None)) as cash:
            with contextlib.redirect_stdout(out):
                code = entry.run(root)
        return code, before, src.read_text(encoding="utf-8"), out.getvalue(), cash

    def _last_journal_cells(self, text):
        import confirm

        rows = confirm.journal_rows(text.splitlines())
        return confirm.fields(rows[-1])

    def test_past_date_written_with_matching_id_and_balance(self):
        import unittest
        from datetime import date, timedelta
        from decimal import Decimal

        today = date.today()
        op_day = (today - timedelta(days=4)).isoformat()
        code, _before, text, _out, cash = self._run_entry(
            ["доход", op_day, "зарплата", "500", "аванс"]
        )
        self.assertEqual(code, 0)
        self.assertFalse(cash.called, "сверка банка не спрашивается за прошедшую дату")
        cells = self._last_journal_cells(text)
        self.assertEqual(cells[1], op_day)
        self.assertTrue(cells[0].startswith(f"A-{op_day.replace('-', '')}-"))
        self.assertEqual(Decimal(cells[6]), Decimal("500.00"))
        self.assertEqual(Decimal(cells[9]), Decimal("10500.00"))
        self.assertIn("аванс", cells[12])

    def test_empty_date_means_today_and_asks_bank_check(self):
        from datetime import date

        code, _before, text, _out, cash = self._run_entry(
            ["доход", "", "зарплата", "500", ""]
        )
        self.assertEqual(code, 0)
        self.assertTrue(cash.called, "за сегодняшний день сверка банка спрашивается")
        cells = self._last_journal_cells(text)
        self.assertEqual(cells[1], date.today().isoformat())

    def test_exit_word_at_date_cancels_without_write(self):
        code, before, after, _out, cash = self._run_entry(["доход", "выход"])
        self.assertEqual(code, 1)
        self.assertEqual(after, before)
        self.assertFalse(cash.called)

    def test_future_and_before_last_reprompt_with_reason(self):
        from datetime import date, timedelta

        today = date.today()
        tomorrow = (today + timedelta(days=1)).isoformat()
        too_old = (today - timedelta(days=6)).isoformat()
        good = (today - timedelta(days=4)).isoformat()
        code, _before, text, out, _cash = self._run_entry(
            ["доход", tomorrow, too_old, good, "зарплата", "500", ""]
        )
        self.assertEqual(code, 0)
        self.assertIn("позже сегодняшнего дня", out)
        self.assertIn("раньше последней записи", out)
        self.assertEqual(self._last_journal_cells(text)[1], good)

    def test_closed_month_reprompts_with_reason(self):
        from datetime import date, timedelta

        last_day = date.today() - timedelta(days=5)
        prev_end = last_day.replace(day=1) - timedelta(days=1)
        ym = f"{prev_end.year:04d}-{prev_end.month:02d}"
        good = (date.today() - timedelta(days=4)).isoformat()
        code, _before, text, out, _cash = self._run_entry(
            ["доход", f"{ym}-10", good, "зарплата", "500", ""],
            closed=ym,
        )
        self.assertEqual(code, 0)
        self.assertIn("уже закрыт", out)
        self.assertEqual(self._last_journal_cells(text)[1], good)


if __name__ == "__main__":
    unittest.main()
