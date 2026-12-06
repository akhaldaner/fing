"""Просмотр - последний пункт доменных меню перед Назад.
Синтетика: проверяются только данные меню, живые data/ не трогаются.
"""

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import fing  # noqa: E402


class DomainMenuOrderTest(unittest.TestCase):
    def test_credits_view_last(self):
        self.assertEqual(fing.CREDITS_MENU[-1][2], "просмотр")

    def test_calendar_view_last(self):
        self.assertEqual(fing.CALENDAR_MENU[-1][2], "просмотр")

    def test_journal_view_last(self):
        self.assertEqual(fing.JOURNAL_MENU[-1][2], "просмотр")


if __name__ == "__main__":
    unittest.main()
