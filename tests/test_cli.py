"""Тесты цифровых развилок (Б.10): resolve_choice - чистая функция."""

import io
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import cli


class ResolveChoiceTest(unittest.TestCase):
    OPTS = [
        (("расход", "-"), "Расход", "REG"),
        (("доход", "+"), "Доход", "INCOME"),
    ]

    def test_digit(self):
        self.assertEqual(cli.resolve_choice("2", self.OPTS), 1)

    def test_word_any_case(self):
        self.assertEqual(cli.resolve_choice(" ДоХоД ", self.OPTS), 1)
        self.assertEqual(cli.resolve_choice("расход", self.OPTS), 0)

    def test_empty_means_default(self):
        self.assertEqual(cli.resolve_choice("", self.OPTS), 0)

    def test_empty_none_when_no_default(self):
        self.assertIsNone(cli.resolve_choice("", self.OPTS, default=None))

    def test_digit_out_of_range(self):
        self.assertIsNone(cli.resolve_choice("9", self.OPTS))

    def test_unknown_word(self):
        self.assertIsNone(cli.resolve_choice("хрень", self.OPTS))


class RunMenuTest(unittest.TestCase):
    """Контейнер меню (Г.1.6г, D-045 (меню - защита неуверенного)): выбор и выход; мусор - переспрос."""

    OPTS = [
        (("альфа",), "Первый", "a"),
        (("бета",), "Второй", "b"),
    ]

    def _run(self, inputs, extra_exit=("выход",)):
        """Прогнать меню на заготовленных ответах; вернуть его результат."""
        stream = io.StringIO()
        with mock.patch("builtins.input", side_effect=inputs):
            with redirect_stdout(stream):
                return cli.run_menu(None, self.OPTS, "Выход", extra_exit)

    def test_digit_choice(self):
        self.assertEqual(self._run(["2"]), "b")

    def test_alias_any_case(self):
        self.assertEqual(self._run(["БеТа"]), "b")

    def test_zero_exits(self):
        self.assertIsNone(self._run(["0"]))

    def test_empty_exits(self):
        self.assertIsNone(self._run([""]))

    def test_exit_word(self):
        self.assertIsNone(self._run(["выход"]))

    def test_back_word_for_submenu(self):
        self.assertIsNone(self._run(["назад"], extra_exit=("назад",)))

    def test_garbage_asks_again(self):
        # не слово и не цифра из списка → меню переспрашивает, не падает
        self.assertEqual(self._run(["хрень", "9", "1"]), "a")

    def test_title_printed(self):
        stream = io.StringIO()
        with mock.patch("builtins.input", side_effect=["0"]):
            with redirect_stdout(stream):
                cli.run_menu("Заголовок", self.OPTS, "Выход")
        self.assertIn("Заголовок", stream.getvalue())


class ChooseTest(unittest.TestCase):
    """Развилка choose (листья диалога): выбор и отмена; мусор - переспрос."""

    OPTS = [
        (("альфа",), "Первый", "a"),
        (("бета",), "Второй", "b"),
    ]

    def _run(self, inputs, extra_exit=("назад", "выход"), exit_label=None):
        stream = io.StringIO()
        with mock.patch("builtins.input", side_effect=inputs):
            with redirect_stdout(stream):
                return cli.choose(
                    self.OPTS, extra_exit=extra_exit, exit_label=exit_label
                )

    def test_digit_choice(self):
        self.assertEqual(self._run(["2"]), "b")

    def test_exit_word_cancels(self):
        self.assertIsNone(self._run(["назад"]))

    def test_empty_cancels(self):
        self.assertIsNone(self._run([""]))

    def test_garbage_asks_again(self):
        self.assertEqual(self._run(["хрень", "1"]), "a")

    def test_exit_item_printed_and_cancels(self):
        stream = io.StringIO()
        with mock.patch("builtins.input", side_effect=["3"]):
            with redirect_stdout(stream):
                result = cli.choose(
                    self.OPTS, extra_exit=("назад",), exit_label="Назад"
                )
        self.assertIsNone(result)
        self.assertIn("3. Назад", stream.getvalue())


if __name__ == "__main__":
    unittest.main()
