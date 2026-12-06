"""Усредненный дневной лимит: честный floor и одно окно бюджетов.
Синтетика: сегменты-минимум, только поля, нужные расчету
(D-014 (песочница)).
"""

import sys
import unittest
from datetime import date
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import dashboard  # noqa: E402

START = date(2026, 12, 1)


def seg(start, end, floor):
    """Сегмент-минимум: границы и пол дневного лимита."""
    return {"start": start, "end": end, "daily_cap_floor": floor}


class EvenDailyCapTest(unittest.TestCase):
    """Пол вниз без принудительной единицы; окно бюджетов = окно окна."""

    def test_below_ruble_returns_zero(self):
        """Бюджет 2 ₽ на окно 5 дней: честный пол 0, не 1 ₽/день."""
        caps = [seg(START, date(2026, 12, 2), 1)]
        self.assertEqual(
            dashboard.even_daily_cap(caps, START, date(2026, 12, 5)),
            Decimal("0"),
        )

    def test_post_income_days_excluded(self):
        """Сегмент до 05.12, доход 03.12: в бюджет входят только 3 дня.
        Без отсечения вышло бы 166 ₽/день вместо 100."""
        caps = [seg(START, date(2026, 12, 5), 100)]
        self.assertEqual(
            dashboard.even_daily_cap(caps, START, date(2026, 12, 3)),
            Decimal("100"),
        )

    def test_aligned_window_unchanged(self):
        caps = [seg(START, date(2026, 12, 3), 100)]
        self.assertEqual(
            dashboard.even_daily_cap(caps, START, date(2026, 12, 3)),
            Decimal("100"),
        )

    def test_zero_budget(self):
        caps = [seg(START, date(2026, 12, 3), 0)]
        self.assertEqual(
            dashboard.even_daily_cap(caps, START, date(2026, 12, 3)),
            Decimal("0"),
        )

    def test_empty_caps(self):
        self.assertEqual(
            dashboard.even_daily_cap([], START, date(2026, 12, 3)),
            Decimal("0"),
        )

    def test_income_before_start(self):
        caps = [seg(START, date(2026, 12, 3), 100)]
        self.assertEqual(
            dashboard.even_daily_cap(caps, START, date(2026, 11, 30)),
            Decimal("0"),
        )