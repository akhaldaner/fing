"""Тесты цифровых развилок (Б.10): resolve_choice — чистая функция."""

import sys
import unittest
from pathlib import Path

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


if __name__ == "__main__":
    unittest.main()
