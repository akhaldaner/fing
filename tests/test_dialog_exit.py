"""D-042 (единый словарь диалогов): выход словом из каждого застревания.

Одно слово в моке ввода: честный диалог отменяется сразу, застрявший
просит ввод повторно и падает StopIteration - RED без зависания.
"""

import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import cli  # noqa: E402  (импорт ниже sys.path - норма для тестов)
import entry  # noqa: E402
import plan  # noqa: E402
import view  # noqa: E402


class DialogExitTest(unittest.TestCase):
    def _cancelled(self, fn):
        with mock.patch("builtins.input", side_effect=["назад"]):
            return fn()

    def test_plan_ask_type_accepts_back(self):
        self.assertIsNone(self._cancelled(plan.ask_type))

    def test_plan_ask_lifecycle_accepts_back(self):
        self.assertIsNone(self._cancelled(plan.ask_lifecycle))

    def test_plan_ask_flag_accepts_back(self):
        self.assertIsNone(self._cancelled(lambda: plan.ask_flag("ONEOFF", "PLANNED")))

    def test_entry_ask_category_accepts_back(self):
        self.assertIsNone(self._cancelled(lambda: entry.ask_category({})))

    def test_choose_accepts_canon_words(self):
        """Канон вывода + толерантный вход: все синонимы отменяют."""
        for word in ("назад", "отмена", "выход", "q", "exit"):
            with self.subTest(word=word):
                with mock.patch("builtins.input", side_effect=[word]):
                    self.assertIsNone(cli.choose(plan.PLAN_TYPE_MENU))

    def test_no_hand_rolled_exit_words_in_src(self):
        """Страж D-042 (единый словарь управления диалогами): канон один.
        Литерал слова выхода в коде вне src/cli.py и src/messages.py означает
        второй словарь: диалог молча не узнает слово из канона, и точка
        застревает. messages.py в белом списке: там тексты подсказок.
        Исключения, не словари: строка-пункт меню [декларация канона,
        начинается с "(("] и сравнение результата cli.choose с кодом
        действия "exit". Docstring'и не исключены: тексты причесаны под
        канон, литералов в них не осталось.
        """
        offenders = []
        for path in sorted((ROOT / "src").glob("*.py")):
            if path.name in ("cli.py", "messages.py"):
                continue
            for lineno, line in enumerate(
                path.read_text(encoding="utf-8").splitlines(), 1
            ):
                stripped = line.strip()
                if stripped.startswith("(("):
                    continue
                if '== "exit"' in line or 'in (None, "exit")' in line:
                    continue
                for word in ("выход", "exit"):
                    if f'"{word}"' in line or f"'{word}'" in line:
                        offenders.append(f"{path.name}:{lineno}: {line.strip()}")
        self.assertEqual(offenders, [])

    def test_edit_field_menu_accepts_back(self):
        """Меню полей команды "редактируй": реальный список plan.EDIT_FIELD_MENU.
        D-042 (единый словарь управления диалогами) покрывает меню через
        cli.choose; страж держится за само меню, а не за его копию в тесте.
        """
        self.assertIsNone(self._cancelled(lambda: cli.choose(plan.EDIT_FIELD_MENU)))

    def test_resolve_row_choice_accepts_canon(self):
        """Чистый парсер выбора строки: канон через cli.is_back.
        'отмена' прежде не была его словом: парсер возвращал None,
        диалог крутился до StopIteration.
        """
        self.assertEqual(plan.resolve_row_choice("отмена", 5), -1)

    def test_resolve_fact_menu_accepts_canon(self):
        """Развилка 'как в плане?': канон через cli.is_back."""
        self.assertEqual(plan.resolve_fact_menu("exit"), "cancel")

    def test_view_ask_range_accepts_canon(self):
        """Диалог диапазона (view.ask_range): общий вход, слово 'назад'."""
        with mock.patch("builtins.input", side_effect=["назад"]):
            self.assertIsNone(view.ask_range("д", ("x", "x"), None))


if __name__ == "__main__":
    unittest.main()
