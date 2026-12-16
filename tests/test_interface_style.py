"""Страж стиля интерфейса: круглые скобки в строках запрещены.

Канон [решение 16.12]: в текстах интерфейса скобки - квадратные.
Строки интерфейса живут в messages.py, страж сканирует все константы."""

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import messages  # noqa: E402


class InterfaceBracketsTest(unittest.TestCase):
    def test_no_round_brackets_in_messages(self):
        for name in dir(messages):
            if not name.isupper():
                continue
            value = getattr(messages, name)
            if not isinstance(value, str):
                continue
            self.assertNotIn("(", value, name)
            self.assertNotIn(")", value, name)


if __name__ == "__main__":
    unittest.main()
