"""Тесты предупреждения о дубле внепланового дохода перед записью в журнал."""

import contextlib
import io
import sys
import tempfile
import unittest
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]  # корень проекта (папка fing)
sys.path.insert(0, str(ROOT / "src"))  # чтобы видеть модули src/

import cli  # noqa: E402
import confirm  # noqa: E402
import entry  # noqa: E402
import messages  # noqa: E402


def cal_line(day, event="зарплата", amount="10000.00", typ="INCOME", life="PLANNED"):
    return f"| {day} | {event} | {amount} | {typ} | {life} |  |  |  |"


def wrap_lines(cal_rows):
    last_day = (date.today() - timedelta(days=5)).isoformat()
    lines = [
        "# Синтетика",
        "",
        "## 1. ЖУРНАЛ",
        "| ID | Date | Sign | Type | Category | EffCategory | Amount | Period | Start | Balance | Cashback | Ref | Comment |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|---|",
        f"| A-{last_day.replace('-', '')}-01 | {last_day} | + | INCOME | зарплата | - | 10000.00 |  |  | 10000.00 |  |  |  |",
        "",
        "## 2. ДОЛГИ",
        "",
        "## 3. КАЛЕНДАРЬ",
        "| Date | Event | Amount | Type | Lifecycle | Flag | JournalRef | Comment |",
        "|---|---|---|---|---|---|---|---|",
    ]
    lines.extend(cal_rows)
    lines.extend(["", "## 4. МОДЕЛЬ", "", "### 4.1. Параметры", ""])
    return lines


class ResolveYesNoTest(unittest.TestCase):
    def test_yes_forms(self):
        for raw in ("д", "Д", "да", "ДА", " да ", "1"):
            self.assertEqual(cli.resolve_yes_no(raw), "yes", raw)

    def test_no_forms(self):
        for raw in ("н", "Н", "нет", "НЕТ", "2"):
            self.assertEqual(cli.resolve_yes_no(raw), "no", raw)

    def test_unknown_returns_none(self):
        for raw in ("", "  ", "может", "выход"):
            self.assertIsNone(cli.resolve_yes_no(raw), raw)


class FindCalendarDuplicatesTest(unittest.TestCase):
    def test_exact_match_found(self):
        today = date.today()
        lines = wrap_lines([cal_line(today.isoformat(), amount="10000.00")])
        found = entry.find_calendar_duplicates(
            lines, "INCOME", today, Decimal("10000.00")
        )
        self.assertEqual(len(found), 1)
        self.assertIn("зарплата", found[0])

    def test_consumed_cancelled_and_other_type_ignored(self):
        today = date.today().isoformat()
        lines = wrap_lines(
            [
                cal_line(today, life="CONSUMED"),
                cal_line(today, life="CANCELLED"),
                cal_line(today, typ="ESSENT"),
                cal_line(today, amount="500.00"),
            ]
        )
        found = entry.find_calendar_duplicates(
            lines, "INCOME", date.today(), Decimal("10000.00")
        )
        self.assertEqual(found, [])

    def test_other_date_ignored(self):
        other = (date.today() - timedelta(days=1)).isoformat()
        lines = wrap_lines([cal_line(other)])
        found = entry.find_calendar_duplicates(
            lines, "INCOME", date.today(), Decimal("10000.00")
        )
        self.assertEqual(found, [])

    def test_header_and_bad_amount_skipped(self):
        today = date.today().isoformat()
        lines = wrap_lines(
            [cal_line("Date", "Event", "Amount"), cal_line(today, amount="abc")]
        )
        found = entry.find_calendar_duplicates(
            lines, "INCOME", date.today(), Decimal("10000.00")
        )
        self.assertEqual(found, [])


class EntryIncomeDuplicateFlowTest(unittest.TestCase):
    def _run(self, inputs, cal_rows):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        data = root / "data"
        data.mkdir(parents=True)
        lines = wrap_lines(cal_rows)
        (data / "user_data.md").write_text("\n".join(lines), encoding="utf-8")
        (data / "model.json").write_text("{}", encoding="utf-8")
        src = data / "user_data.md"
        before = src.read_text(encoding="utf-8")
        out = io.StringIO()
        with mock.patch("builtins.input", side_effect=inputs), mock.patch(
            "entry.publication.publish", return_value=0
        ) as pub, mock.patch(
            "confirm.ask_cash_check", return_value=(None, None)
        ), contextlib.redirect_stdout(
            out
        ):
            code = entry.run(root)
        return code, before, src.read_text(encoding="utf-8"), out.getvalue(), pub

    def _last_journal_cells(self, text):
        return confirm.fields(confirm.journal_rows(text.splitlines())[-1])

    def test_duplicate_no_cancels_before_write(self):
        today = date.today().isoformat()
        code, before, after, out, pub = self._run(
            ["доход", "", "зарплата", "10000", "н"],
            [cal_line(today)],
        )
        self.assertEqual(code, 1)
        self.assertEqual(after, before)
        self.assertFalse(pub.called)
        self.assertIn("В календаре открыт доход", out)

    def test_duplicate_yes_letter_writes(self):
        today = date.today().isoformat()
        code, _b, text, out, pub = self._run(
            ["доход", "", "зарплата", "10000", "д", "отдельный"],
            [cal_line(today)],
        )
        self.assertEqual(code, 0)
        self.assertTrue(pub.called)
        self.assertIn("В календаре открыт доход", out)
        cells = self._last_journal_cells(text)
        self.assertEqual(cells[3], "INCOME")
        self.assertEqual(Decimal(cells[6]), Decimal("10000.00"))
        self.assertIn("отдельный", cells[12])

    def test_duplicate_reprompts_on_garbage_and_empty(self):
        today = date.today().isoformat()
        code, _b, _text, out, _pub = self._run(
            ["доход", "", "зарплата", "10000", "может", "", "да", ""],
            [cal_line(today)],
        )
        self.assertEqual(code, 0)
        self.assertEqual(out.count(messages.INCOME_DUPLICATE_BAD), 2)

    def test_duplicate_exit_word_cancels(self):
        today = date.today().isoformat()
        code, before, after, _out, pub = self._run(
            ["доход", "", "зарплата", "10000", "отмена"],
            [cal_line(today)],
        )
        self.assertEqual(code, 1)
        self.assertEqual(after, before)
        self.assertFalse(pub.called)

    def test_other_amount_no_warning(self):
        today = date.today().isoformat()
        code, _b, text, out, _pub = self._run(
            ["доход", "", "зарплата", "10000", "тихо"],
            [cal_line(today, amount="9999.00")],
        )
        self.assertEqual(code, 0)
        self.assertNotIn("В календаре открыт доход", out)
        self.assertIn("тихо", self._last_journal_cells(text)[12])

    def test_consumed_plan_no_warning(self):
        today = date.today().isoformat()
        code, _b, text, out, _pub = self._run(
            ["доход", "", "зарплата", "10000", "тихо"],
            [cal_line(today, life="CONSUMED")],
        )
        self.assertEqual(code, 0)
        self.assertNotIn("В календаре открыт доход", out)
        self.assertIn("тихо", self._last_journal_cells(text)[12])
