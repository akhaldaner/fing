"""Страж ссылок на строки вывода: каждое messages.ИМЯ в src/ обязано
существовать в messages.py (D-003 (все строки вывода)).
Основание: строки аварийного режима отсутствовали в закоммиченном
messages.py, а вызывающий код их уже использовал - падение на живом
пути, которое регресс не видел, потому что ветка печати не покрыта.
"""

import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import messages  # noqa: E402

RE_REF = re.compile(r"\bmessages\.([A-Z][A-Z0-9_]*)")


class MessageNamesTest(unittest.TestCase):
    """Имена строк, на которые ссылается код, определены в messages.py."""

    maxDiff = None

    def test_all_references_defined(self):
        missing = []
        for path in sorted((ROOT / "src").glob("*.py")):
            text = path.read_text(encoding="utf-8")
            for line_no, line in enumerate(text.splitlines(), start=1):
                for match in RE_REF.finditer(line):
                    name = match.group(1)
                    if not hasattr(messages, name):
                        missing.append(f"{path.name}:{line_no}: messages.{name}")
        self.assertEqual(missing, [])


if __name__ == "__main__":
    unittest.main()
