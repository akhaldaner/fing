"""Просмотр списков (пролог фазы В, 24.11): рендер и словари - без печати."""

import sys
import unittest
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]  # корень проекта (папка fing)
sys.path.insert(0, str(ROOT / "src"))  # чтобы видеть модули src/

import messages  # noqa: E402
import validate  # noqa: E402
import view  # noqa: E402


class DayAndMoneyTest(unittest.TestCase):
    def test_day_ru(self):
        self.assertEqual(view.day_ru(date(2026, 12, 5)), "05.12.2026")

    def test_parse_day_formats(self):
        self.assertEqual(view.parse_day("2026-12-05", 2026), date(2026, 12, 5))
        self.assertEqual(view.parse_day("05.12.2026", 2026), date(2026, 12, 5))
        self.assertEqual(view.parse_day("05.12.", 2026), date(2026, 12, 5))
        self.assertIsNone(view.parse_day("вчера", 2026))

    def test_parse_range_month_word(self):
        rng = view.parse_range("декабрь", date(2026, 11, 24))
        self.assertEqual(rng, (date(2026, 12, 1), date(2026, 12, 31)))

    def test_parse_range_two_dates(self):
        rng = view.parse_range("01.12 15.12", date(2026, 11, 24))
        self.assertEqual(rng, (date(2026, 12, 1), date(2026, 12, 15)))

    def test_money_ru(self):
        self.assertEqual(view.money_ru("1234.5"), "1 234.50 ₽")
        self.assertEqual(view.money_ru("-350"), "−350.00 ₽")


class TableTest(unittest.TestCase):
    def test_borders_and_money_alignment(self):
        lines = view.build_table(
            ("Дата", "Сумма"),
            (("01.12.2026", "1 234.50 ₽"), ("15.12.2026", "−350.00 ₽")),
            width=40,
        )
        self.assertTrue(lines[0].startswith("┌"))
        self.assertTrue(lines[-1].startswith("└"))
        self.assertTrue(all(len(line) == len(lines[0]) for line in lines))
        # денежная колонка выравнивается вправо: значение прижато
        # к правой рамке ячейки; «−350.00 ₽» короче ширины колонки,
        # поэтому перед ним ровно один пробел
        self.assertTrue(lines[3].endswith("1 234.50 ₽ │"))
        self.assertTrue(lines[4].endswith(" −350.00 ₽ │"))
        self.assertTrue(lines[3].startswith("│ 01.12.2026"))

    def test_cells_filled_not_torn(self):
        lines = view.build_table(
            ("Дата", "Комментарий"),
            (("01.12.2026", "очень длинный комментарий для переноса"),),
            width=30,
        )
        self.assertTrue(all(len(line) == 30 for line in lines))
        self.assertTrue(lines[3].startswith("│ 01.12.2026"))
        # длинное поле перенесено внутри ячейки: слова не потеряны,
        # запись многострочная, рамка не разорвана
        joined = " ".join(lines)
        for word in ("очень", "длинный", "комментарий", "для", "переноса"):
            self.assertIn(word, joined)
        self.assertTrue(lines[4].startswith("│"))

    def test_full_width_keeps_natural_widths(self):
        lines = view.build_table(
            ("А", "Б"),
            (("1", "2"),),
            width=80,
        )
        self.assertIn("│ 1", lines[3])


class ViewsTest(unittest.TestCase):
    def test_calendar_view_translates(self):
        row = {
            "date": "2026-12-05",
            "event": "Кредит",
            "amount": "15000",
            "type": "DEBT",
            "lifecycle": "CONFIRMED",
            "flag": "pay_after_income=true",
            "comment": "ежемесячный",
        }
        lines = view.calendar_view([row], width=80)
        self.assertIn("05.12.2026", lines[3])
        self.assertIn("кредит", lines[3])
        self.assertIn("подтверждено", lines[3])
        joined = " ".join(lines)
        self.assertIn("после", joined)
        self.assertIn("дохода", joined)

    def test_calendar_view_unknown_code_passthrough(self):
        row = {
            "date": "2026-12-05",
            "event": "?",
            "amount": "1",
            "type": "ZZZ",
            "lifecycle": "?",
            "flag": "",
            "comment": "",
        }
        lines = view.calendar_view([row], width=80)
        self.assertIn("ZZZ", lines[3])

    def test_journal_view_sign(self):
        rows = [
            {
                "date": "2026-12-05",
                "type": "REG",
                "category": "Еда",
                "sign": "-",
                "amount": "350",
                "balance": "12000.50",
                "comment": "",
            },
            {
                "date": "2026-12-06",
                "type": "RECLASS",
                "category": "ЖКХ",
                "sign": "",
                "amount": "100",
                "balance": "",
                "comment": "перекласс",
            },
        ]
        lines = view.journal_view(rows, width=80)
        self.assertIn("−350.00 ₽", lines[3])
        self.assertTrue(any("100.00 ₽" in line for line in lines))
        self.assertTrue(any("перекласс" in line for line in lines))

    def test_credits_view_status_and_dates(self):
        row = {
            "no": "Кредит А",
            "balance": "168713.11",
            "payment": "15000",
            "rate": "18.9",
            "next_payment_date": "2026-12-10",
            "end_date": "2028-06-10",
            "status": "ACTIVE",
            "comment": "",
        }
        lines = view.credits_view([row], width=80)
        self.assertTrue(any("10.12.2026" in line for line in lines))
        self.assertTrue(any("открыт" in line for line in lines))


class VocabularyGuardTest(unittest.TestCase):
    def test_view_covers_allowed_values(self):
        self.assertTrue(
            validate.ALLOWED_JOURNAL_TYPES <= set(messages.VIEW_JOURNAL_TYPE)
        )
        self.assertTrue(
            validate.ALLOWED_CALENDAR_TYPES <= set(messages.VIEW_CALENDAR_TYPE)
        )
        self.assertTrue(validate.ALLOWED_LIFECYCLES <= set(messages.VIEW_LIFECYCLE))


class SortTest(unittest.TestCase):
    def test_journal_by_date_then_numeric_id(self):
        rows = [
            {"date": "2026-12-05", "id": "10"},
            {"date": "2026-12-05", "id": "2"},
            {"date": "2026-12-01", "id": "1"},
        ]
        ordered = view.sort_journal(rows)
        self.assertEqual([r["id"] for r in ordered], ["1", "2", "10"])

    def test_calendar_stable_within_day(self):
        rows = [
            {"date": "2026-12-05", "event": "первое"},
            {"date": "2026-12-01", "event": "раньше"},
            {"date": "2026-12-05", "event": "второе"},
        ]
        ordered = view.sort_calendar(rows)
        self.assertEqual(
            [r["event"] for r in ordered],
            ["раньше", "первое", "второе"],
        )
