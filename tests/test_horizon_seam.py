"""Стык горизонта: диагностика и дашборд считают его одной функцией.
Ближайшая кредитная регулярка [R-DEF-12] вынесена в dates.next_debt_date;
локальный расчет по последней дате событий не возвращается. Синтетика,
живые data/ не трогаются [D-014 (песочница)].
"""

import sys
import unittest
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import check_corrections  # noqa: E402
import dates  # noqa: E402

START = date(2026, 12, 2)


def credit(status="ACTIVE", next_date="2027-01-16"):
    """Строка CREDITS-минимум: статус и дата следующего платежа."""
    return {"status": status, "next_payment_date": next_date}


def ev(day, typ="ESSENT"):
    """Событие-минимум: дата, тип, lifecycle, сумма."""
    return {
        "date": day.isoformat(),
        "type": typ,
        "lifecycle": "CONFIRMED",
        "amount": "-100.00",
    }


class NextDebtDateTest(unittest.TestCase):
    """R-DEF-12: минимум дат следующего платежа по активным кредитам."""

    def test_min_of_active(self):
        rows = [credit(next_date="2027-01-16"), credit(next_date="2026-12-16")]
        self.assertEqual(dates.next_debt_date(rows), date(2026, 12, 16))

    def test_closed_ignored(self):
        rows = [credit(status="CLOSED", next_date="2026-12-10"), credit()]
        self.assertEqual(dates.next_debt_date(rows), date(2027, 1, 16))

    def test_empty_date_ignored(self):
        rows = [credit(next_date=""), credit()]
        self.assertEqual(dates.next_debt_date(rows), date(2027, 1, 16))

    def test_bad_date_skipped(self):
        rows = [credit(next_date="не дата"), credit()]
        self.assertEqual(dates.next_debt_date(rows), date(2027, 1, 16))

    def test_no_active_credits_returns_none(self):
        self.assertIsNone(dates.next_debt_date([]))
        self.assertIsNone(dates.next_debt_date([credit(status="CLOSED")]))


class DebtTermMattersTest(unittest.TestCase):
    """Слагаемое регулярки за пределами трех полных месяцев продлевает
    горизонт; внутри окна база платеж уже покрывает."""

    def test_debt_beyond_floor_extends(self):
        got = dates.horizon(START, [ev(date(2027, 4, 20))], date(2027, 4, 16))
        self.assertEqual(got.h_required, date(2027, 4, 17))
        self.assertEqual(got.h_forecast, date(2027, 4, 17))
        self.assertFalse(got.incomplete)

    def test_debt_inside_floor_irrelevant(self):
        got = dates.horizon(START, [ev(date(2027, 4, 20))], date(2027, 1, 16))
        self.assertEqual(got.h_required, date(2027, 2, 28))
        self.assertEqual(got.h_forecast, date(2027, 2, 28))
        self.assertFalse(got.incomplete)


class CorrectionsWindowAgreementTest(unittest.TestCase):
    """Диагностическое окно совпадает с горизонтом дашборда."""

    def test_window_matches_horizon(self):
        model = {"data_as_of_date": "2026-12-01"}
        journal = [{"id": "SYN-1", "date": "2026-12-01", "balance": "1000.00"}]
        calendar = [ev(date(2027, 1, 5))]
        credits = [credit()]
        _as_of, start, h_forecast, events = check_corrections.forecast_window(
            model, journal, calendar, credits
        )
        expected = dates.horizon(start, events, dates.next_debt_date(credits))
        self.assertEqual(start, START)
        self.assertEqual(h_forecast, expected.h_forecast)
        self.assertEqual(h_forecast, date(2027, 1, 5))


class HorizonSourceGuardTest(unittest.TestCase):
    """Локальный расчет горизонта по последней дате событий не возвращается."""

    def test_no_local_max_horizon(self):
        found = []
        for path in sorted((ROOT / "src").glob("*.py")):
            text = path.read_text(encoding="utf-8")
            for line_no, line in enumerate(text.splitlines(), start=1):
                if "h_forecast = max[" in line:
                    found.append(f"{path.name}:{line_no}")
        self.assertEqual(found, [])


if __name__ == "__main__":
    unittest.main()
