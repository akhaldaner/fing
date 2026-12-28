"""Тесты Фазы А0 для src/dates.py: сценарий spec:scn-snapshot-start-day-after-balance, правила R-DEF-01…04."""

import sys
import unittest
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]  # корень проекта (папка fing)
sys.path.insert(0, str(ROOT / "src"))  # чтобы видеть модули src/

import convert_user  # noqa: E402  (импорты ниже sys.path - норма для тестов)
import dates  # noqa: E402


def journal_row(rid, day, balance=""):
    """Одна строка журнала-минимум: только поля, нужные dates.py."""
    return {"id": rid, "date": day, "balance": balance}


class SyntheticJournalDatesTest(unittest.TestCase):
    """spec:scn-snapshot-start-day-after-balance и R-DEF-01…04 на крошечных журналах, построенных прямо в коде."""

    def test_latest_balance_picks_last_date(self):
        """R-DEF-01: последняя строка с балансом - самая поздняя по дате."""
        journal = [
            journal_row("SYN-001", "2027-01-10", "1000.00"),
            journal_row("SYN-002", "2027-01-12"),  # без баланса
            journal_row("SYN-003", "2027-01-15", "950.00"),
        ]
        last = dates.latest_balance_row(journal)
        self.assertEqual(last["id"], "SYN-003")
        self.assertEqual(last["date"], "2027-01-15")
        self.assertEqual(last["balance"], "950.00")

    def test_rows_without_balance_skipped(self):
        """Строки с пустым балансом не становятся опорными."""
        journal = [
            journal_row("SYN-001", "2027-01-10", "1000.00"),
            journal_row("SYN-002", "2027-01-20"),  # позже, но без баланса
        ]
        last = dates.latest_balance_row(journal)
        self.assertEqual(last["id"], "SYN-001")

    def test_same_date_last_row_in_file_wins(self):
        """Две строки с балансом в один день: побеждает нижняя в файле."""
        journal = [
            journal_row("SYN-001", "2027-01-10", "1000.00"),
            journal_row("SYN-002", "2027-01-10", "985.00"),
        ]
        last = dates.latest_balance_row(journal)
        self.assertEqual(last["id"], "SYN-002")
        self.assertEqual(last["balance"], "985.00")

    def test_auto_date_from_journal_rdef03(self):
        """R-DEF-03 [авто-режим]: DataAsOfDate нет в MODEL - берется из журнала."""
        journal = [journal_row("SYN-001", "2027-01-15", "950.00")]
        as_of = dates.data_as_of_date({}, journal)
        self.assertEqual(as_of, date(2027, 1, 15))

    def test_explicit_date_in_model_wins(self):
        """R-DEF-03: если DataAsOfDate задан в MODEL, он имеет приоритет."""
        journal = [journal_row("SYN-001", "2027-01-15", "950.00")]
        model = {"data_as_of_date": "2027-01-20"}
        as_of = dates.data_as_of_date(model, journal)
        self.assertEqual(as_of, date(2027, 1, 20))

    def test_start_day_crosses_month_and_year(self):
        """R-DEF-04: старт прогноза - следующий календарный день,
        включая границы месяца и года."""
        self.assertEqual(dates.forecast_start_day(date(2027, 1, 31)), date(2027, 2, 1))
        self.assertEqual(dates.forecast_start_day(date(2027, 12, 31)), date(2028, 1, 1))


class FixtureDatesTest(unittest.TestCase):
    """Сквозная проверка: фикстура А0.1 → даты по R-DEF-03/04."""

    @classmethod
    def setUpClass(cls):
        text = (ROOT / "tests" / "fixtures" / "user_data.md").read_text(
            encoding="utf-8"
        )
        cls.journal = convert_user.parse_user_data(text)[0]

    def test_fixture_data_as_of(self):
        """Фикстура: последний баланс 2027-01-25 [SYN-006] → срез 2027-01-25."""
        as_of = dates.data_as_of_date({}, self.journal)
        self.assertEqual(as_of, date(2027, 1, 25))

    def test_fixture_start_day(self):
        """Фикстура: прогноз стартует на следующий день - 2027-01-26."""
        as_of = dates.data_as_of_date({}, self.journal)
        self.assertEqual(dates.forecast_start_day(as_of), date(2027, 1, 26))


class SnapshotStalenessTest(unittest.TestCase):
    """D-022 (свежесть среза) - сколько дней не подтверждено [spec:slice-freshness]."""

    def test_fresh_yesterday(self):
        """Срез вчерашний - прогноз с сегодня: свежо."""
        self.assertEqual(
            dates.snapshot_staleness(date(2027, 1, 4), date(2027, 1, 5)), 0
        )

    def test_fresh_today(self):
        """Баланс сегодняшней записью - свежо [не бывает отрицательной устарелости]."""
        self.assertLessEqual(
            dates.snapshot_staleness(date(2027, 1, 5), date(2027, 1, 5)), 0
        )

    def test_stale_two_days(self):
        """Срез позавчерашний - один неподтвержденный день."""
        self.assertEqual(
            dates.snapshot_staleness(date(2027, 1, 3), date(2027, 1, 5)), 1
        )

    def test_across_month_boundary(self):
        """Граница месяца: срез 31.01, сегодня 01.02 - вчерашний срез, свежо."""
        self.assertEqual(
            dates.snapshot_staleness(date(2027, 1, 31), date(2027, 2, 1)), 0
        )

    def test_across_month_boundary_stale(self):
        """Срез 31.01, сегодня 02.02 - один неподтвержденный день [01.02]."""
        self.assertEqual(
            dates.snapshot_staleness(date(2027, 1, 31), date(2027, 2, 2)), 1
        )


if __name__ == "__main__":
    unittest.main()
