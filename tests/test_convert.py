"""Дымовой тест Фазы А0: парсер читает tests/fixtures/user_data.md.

Важно: вызываем только чистые функции parse_user_data[] и build_model_json[]
из src/convert_user.py. Функция main[] парсера НЕ вызывается - она писала бы
CSV в data/. Тесты никогда не трогают data/ [D-014 (песочница: живые data/ трогают только CLI)].
"""

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]  # корень проекта (папка fing)
sys.path.insert(
    0, str(ROOT / "src")
)  # чтобы видеть модули src/ как import convert_user

import convert_user  # noqa: E402  (импорт ниже sys.path - это норма для тестов)


class ParseSyntheticFixtureTest(unittest.TestCase):
    """Парсер src/convert_user.py на синтетической фикстуре."""

    @classmethod
    def setUpClass(cls):
        """Один раз для всего класса: прочитать фикстуру и распарсить."""
        text = (ROOT / "tests" / "fixtures" / "user_data.md").read_text(
            encoding="utf-8"
        )
        (
            cls.journal,
            cls.calendar,
            cls.credits,
            cls.params,
            cls.rollforward,
            cls.layer_d,
        ) = convert_user.parse_user_data(text)
        cls.model = convert_user.build_model_json(cls.params, cls.rollforward)

    def test_journal_row_count(self):
        """В журнале фикстуры ровно 6 строк."""
        self.assertEqual(len(self.journal), 6)

    def test_calendar_row_count(self):
        """В календаре фикстуры ровно 3 строки."""
        self.assertEqual(len(self.calendar), 3)

    def test_credits_empty(self):
        """Секция кредитов в фикстуре пуста [не создана]."""
        self.assertEqual(self.credits, [])

    def test_open_layer_d_empty(self):
        """Открытых позиций слоя D в фикстуре нет."""
        self.assertEqual(self.layer_d, [])

    def test_placeholder_cleanup(self):
        """Тире-заполнители JournalRef в календаре очищены в пустую строку."""
        for row in self.calendar:
            self.assertEqual(row["journal_ref"], "")

    def test_last_balance_row(self):
        """Последняя строка с балансом - SYN-006 от 2027-01-25 [spec:scn-snapshot-start-day-after-balance]."""
        last = self.journal[-1]
        self.assertEqual(last["id"], "SYN-006")
        self.assertEqual(last["date"], "2027-01-25")
        self.assertEqual(last["balance"], "84400.00")

    def test_model_params(self):
        """Параметры MODEL прочитаны из фикстуры."""
        self.assertEqual(self.model["l_norm_food"], "15000")
        self.assertEqual(self.model["food_aliases"], ["synfood"])
        self.assertEqual(self.model["rare_service_categories"], ["syndoctor"])

    def test_model_defaults_and_auto_date(self):
        """Значения по умолчанию и авто-режим даты среза [R-DEF-03]:
        DataAsOfDate пустой - дата возьмется из журнала."""
        self.assertEqual(self.model["currency"], "RUB")
        self.assertEqual(self.model["pil_safe"], "15000")
        self.assertEqual(self.model["data_as_of_date"], "")

    def test_synthetic_guard(self):
        """Страж синтетики: все ID журнала начинаются с 'SYN-' -
        в фикстуру случайно не попали реальные данные."""
        for row in self.journal:
            self.assertTrue(row["id"].startswith("SYN-"))


if __name__ == "__main__":
    unittest.main()
