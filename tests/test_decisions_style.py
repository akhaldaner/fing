"""Страж структуры и плотности новых записей DECISIONS."""

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FOOTER = "План фаз, открытые вопросы и отложенное - в [ROADMAP.md](ROADMAP.md)."
RE_RECORD = re.compile(r"^- (?:\*\*)?D-(\d{3})(?:\*\*)?", re.M)
RE_NEW_HEADER = re.compile(
    r"^- \*\*D-\d{3}\*\* \(\d{4}-\d{2}-\d{2}\) .+\. Почему: .+ Что: .+$"
)


def records(text):
    marks = list(RE_RECORD.finditer(text))
    result = []
    for index, mark in enumerate(marks):
        line_end = text.find("\n", mark.start())
        if line_end == -1:
            line_end = len(text)
        end = marks[index + 1].start() if index + 1 < len(marks) else len(text)
        result.append((int(mark.group(1)), text[mark.start():line_end], text[line_end:end]))
    return result


class DecisionStyleTest(unittest.TestCase):
    def setUp(self):
        self.text = (ROOT / "DECISIONS.md").read_text(encoding="utf-8")
        self.records = records(self.text)

    def test_numbering_is_complete_without_duplicates(self):
        numbers = [number for number, _, _ in self.records]
        self.assertTrue(numbers)
        self.assertEqual(numbers, list(range(1, numbers[-1] + 1)))

    def test_new_records_have_compact_pochemu_chto_shape(self):
        current = [item for item in self.records if item[0] >= 78]
        self.assertTrue(current)
        for number, line, tail in current:
            with self.subTest(number=number):
                self.assertRegex(line, RE_NEW_HEADER)
                self.assertEqual(line.count("Почему:"), 1)
                self.assertEqual(line.count("Что:"), 1)
                self.assertLess(line.index("Почему:"), line.index("Что:"))
                self.assertIn(tail.strip(), ("", FOOTER))

    def test_new_records_do_not_contain_work_chronicle(self):
        banned = (
            "регресс", "репетици", "карточк", "песочниц",
            "по решению", "unittest", "tests/test_", "ислам",
        )
        for number, line, _ in self.records:
            if number < 78:
                continue
            with self.subTest(number=number):
                self.assertLessEqual(len(line), 1200)
                low = line.lower()
                for token in banned:
                    self.assertNotIn(token.lower(), low)
                self.assertIsNone(re.search(r"\b(?:RED|GREEN|Ran)\b", line))
                for char in ("ё", "Ё", "—", "«", "»"):
                    self.assertNotIn(char, line)


if __name__ == "__main__":
    unittest.main()
