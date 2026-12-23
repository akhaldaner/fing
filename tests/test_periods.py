"""Тесты команды [период]: просмотр позиций STOCK/RARE по двум группам."""

import csv
import io
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]  # корень проекта (папка fing)
sys.path.insert(0, str(ROOT / "src"))  # чтобы видеть модули src/

import fing  # noqa: E402
import messages  # noqa: E402
import schema  # noqa: E402
import view  # noqa: E402

BASE = {
    "id": "A-20261210-01",
    "date": "2026-12-10",
    "sign": "-",
    "type": "STOCK",
    "category": "сыр",
    "eff_category": "Еда",
    "amount": "1000.00",
    "period": "",
    "start": "",
    "balance": "",
    "cashback": "",
    "ref": "",
    "comment": "",
}


def row(**over):
    data = dict(BASE)
    data.update(over)
    return data


class SplitPeriodRowsTest(unittest.TestCase):
    def test_grouping_by_tag_ignores_input_order(self):
        confirmed = row(id="A-20261201-01", date="2026-12-01", period="21d")
        provisional = row(
            id="A-20261210-01",
            date="2026-12-10",
            comment="закупка [provisional-period]",
        )
        provisional_first, confirmed_second = view.split_period_rows(
            [confirmed, provisional]
        )
        self.assertEqual([r["id"] for r in provisional_first], ["A-20261210-01"])
        self.assertEqual([r["id"] for r in confirmed_second], ["A-20261201-01"])

    def test_cancelled_and_replaced_rows_excluded(self):
        original = row(
            id="A-20261205-01",
            date="2026-12-05",
            comment="[provisional-period]",
        )
        reverse = row(
            id="A-20261220-01",
            date="2026-12-20",
            sign="+",
            ref="A-20261205-01",
        )
        fixed = row(
            id="A-20261220-02",
            date="2026-12-05",
            period="30d",
            start="2026-12-06",
            ref="A-20261205-01",
        )
        provisional, confirmed = view.split_period_rows([original, reverse, fixed])
        self.assertEqual(provisional, [])
        self.assertEqual([r["id"] for r in confirmed], ["A-20261220-02"])

    def test_other_types_ignored_even_with_tag(self):
        income = row(
            id="A-20261205-02",
            type="INCOME",
            sign="+",
            comment="бонус [provisional-period]",
        )
        regular = row(id="A-20261206-01", type="REG", period="", comment="")
        provisional, confirmed = view.split_period_rows([income, regular])
        self.assertEqual(provisional, [])
        self.assertEqual(confirmed, [])

    def test_empty_input_gives_empty_groups(self):
        self.assertEqual(view.split_period_rows([]), ([], []))

    def test_groups_sorted_by_date(self):
        older = row(id="A-20261210-01", comment="[provisional-period]")
        newer = row(
            id="A-20261215-01", date="2026-12-15", comment="[provisional-period]"
        )
        provisional, _confirmed = view.split_period_rows([newer, older])
        self.assertEqual(
            [r["id"] for r in provisional], ["A-20261210-01", "A-20261215-01"]
        )


class PeriodsCliTest(unittest.TestCase):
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

    def test_run_periods_prints_tagged_first_with_empty_mark(self):
        rows = [
            row(
                id="A-20261201-01",
                date="2026-12-01",
                period="21d",
                start="2026-12-01",
            ),
            row(
                id="A-20261210-01",
                date="2026-12-10",
                comment="закупка [provisional-period]",
            ),
        ]
        root = self._write_journal(rows)
        out = io.StringIO()
        with redirect_stdout(out):
            code = view.print_periods(root)
        text = out.getvalue()
        self.assertEqual(code, 0)
        self.assertLess(
            text.index(messages.VIEW_PERIODS_PROVISIONAL_TITLE),
            text.index(messages.VIEW_PERIODS_CONFIRMED_TITLE),
        )
        self.assertIn("A-20261210-01", text)
        self.assertIn("A-20261201-01", text)
        self.assertIn(messages.VIEW_PERIOD_UNKNOWN, text)

    def test_run_periods_empty_gives_single_message(self):
        root = self._write_journal(
            [row(id="A-20261201-01", type="REG", period="", comment="")]
        )
        out = io.StringIO()
        with redirect_stdout(out):
            code = view.print_periods(root)
        self.assertEqual(code, 0)
        self.assertIn(messages.VIEW_PERIODS_EMPTY, out.getvalue())


class FingCommandRegistrationTest(unittest.TestCase):
    def test_period_registered_in_all_three_layers(self):
        labels = [value for _aliases, _label, value in fing.JOURNAL_MENU]
        self.assertIn("период", labels)
        self.assertIs(fing.JOURNAL_DISPATCH.get("период"), view.run_periods)
        out = io.StringIO()
        with redirect_stdout(out), mock.patch(
            "fing.prepare_data", return_value=True
        ), mock.patch("fing.view.run_periods", return_value=0) as runner:
            code = fing.run_command("период")
        self.assertEqual(code, 0)
        self.assertTrue(runner.called)
