"""Горизонт прогноза: R-DEF-12 [H_required], R-DEF-13 [H_forecast],
spec:forecast-horizon [[incomplete-calendar]]. Пустой календарь и потолок три полных
месяца - нормативные дефолты [D-069 (горизонт при отсутствии событий)].
Синтетика: событию нужен только минимум - дата и тип.
"""

import sys
import unittest
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import dates  # noqa: E402

START = date(2026, 12, 2)
# D-077 (три полных месяца): пол - конец второго месяца после текущего
MONTH_END = date(2027, 2, 28)


def ev(day, typ="ESSENT"):
    """Событие-минимум для расчета горизонта."""
    return {"date": day.isoformat(), "type": typ}


class RequiredHorizonTest(unittest.TestCase):
    """R-DEF-12: обязательный горизонт - максимум из слагаемых."""

    def test_month_end_is_floor(self):
        got = dates.horizon(START, [ev(date(2026, 12, 5))])
        self.assertEqual(got.h_required, MONTH_END)

    def test_debt_date_plus_one_extends(self):
        """Регулярка за пределами трех полных месяцев продлевает горизонт."""
        got = dates.horizon(START, [ev(date(2026, 12, 5))], date(2027, 4, 16))
        self.assertEqual(got.h_required, date(2027, 4, 17))

    def test_income_date_plus_one_extends(self):
        """Доход за пределами трех полных месяцев продлевает горизонт."""
        got = dates.horizon(START, [ev(date(2027, 4, 10), "INCOME")])
        self.assertEqual(got.h_required, date(2027, 4, 11))

    def test_event_beyond_three_months_capped(self):
        """Событие за пределами полных трех месяцев горизонт не тянет."""
        got = dates.horizon(START, [ev(date(2027, 4, 15))])
        self.assertEqual(got.h_required, MONTH_END)
        self.assertEqual(got.h_forecast, MONTH_END)
        self.assertFalse(got.incomplete)


class ThreeMonthBoundaryTest(unittest.TestCase):
    """D-077 (три полных месяца): потолок - текущий месяц и два
    последующих; последний день третьего месяца достижим, дальше - срез."""

    def test_last_day_of_third_month_reached(self):
        boundary = date(2027, 2, 28)
        got = dates.horizon(START, [ev(boundary)])
        self.assertEqual(got.h_forecast, boundary)
        self.assertFalse(got.incomplete)

    def test_day_after_third_month_capped(self):
        far = date(2027, 3, 1)
        got = dates.horizon(START, [ev(far)])
        self.assertEqual(got.h_required, MONTH_END)
        self.assertEqual(got.h_forecast, MONTH_END)
        self.assertFalse(got.incomplete)


class IncompleteCalendarTest(unittest.TestCase):
    """spec:forecast-horizon: горизонт короче обязательного - [incomplete-calendar]."""

    def test_truncated_calendar_flagged(self):
        got = dates.horizon(START, [ev(date(2026, 12, 5))])
        self.assertEqual(got.h_forecast, date(2026, 12, 5))
        self.assertEqual(got.h_required, MONTH_END)
        self.assertTrue(got.incomplete)

    def test_events_before_start_ignored(self):
        got = dates.horizon(START, [ev(date(2026, 11, 20))])
        self.assertEqual(got.h_forecast, MONTH_END)
        self.assertTrue(got.incomplete)


class EmptyCalendarTest(unittest.TestCase):
    """Пустой вход: нормативное потребление продолжается, P1 заморожена."""

    def test_no_events_uses_required_horizon(self):
        got = dates.horizon(START, [])
        self.assertEqual(got.h_forecast, MONTH_END)
        self.assertEqual(got.h_required, MONTH_END)
        self.assertTrue(got.incomplete)

    def test_no_events_with_debt_covers_payment(self):
        """Регулярка за пределами трех месяцев покрыта даже без событий."""
        got = dates.horizon(START, [], date(2027, 4, 16))
        self.assertEqual(got.h_forecast, date(2027, 4, 17))
        self.assertTrue(got.incomplete)

    def test_bad_date_skipped(self):
        got = dates.horizon(START, [{"date": "не дата", "type": "ESSENT"}])
        self.assertEqual(got.h_forecast, MONTH_END)
        self.assertTrue(got.incomplete)


if __name__ == "__main__":
    unittest.main()
