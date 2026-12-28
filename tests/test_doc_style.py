"""Страж оформления публичных документов [ПАКТ, условность 16.12].

Механические правила: типографика без запрещенной буквы, кавычек-елочек
и длинного тире, терминология аудитории - только 'пользователь'.
Область: README.md, ROADMAP.md, DECISIONS.md, FING_CORE.md, ARCHITECTURE.md.
Безличность и нейтральность лексики страж не проверяет: только механику.
"""

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOCS = ("README.md", "ROADMAP.md", "DECISIONS.md", "FING_CORE.md", "ARCHITECTURE.md")
# Словарь запрещенной терминологии аудитории (convention/audience-terms):
# только 'пользователь'/'пользовательский'; слова про 'человек' - запрещены.
FORBIDDEN = (r"\bчеловек\w*", r"\bпротухш\w*")


class DocStyleGuardTest(unittest.TestCase):
    def _lines(self, name):
        return (ROOT / name).read_text(encoding="utf-8").splitlines()

    def test_no_yo_in_public_docs(self):
        """Буква ё запрещена в публичных документах [ПАКТ]."""
        offenders = []
        for name in DOCS:
            for lineno, line in enumerate(self._lines(name), 1):
                if "ё" in line or "Ё" in line:
                    offenders.append(f"{name}:{lineno}: {line.strip()}")
        self.assertEqual(offenders, [])

    def test_no_guillemets_in_public_docs(self):
        """Кавычки « » запрещены; канон - прямые двойные."""
        offenders = []
        for name in DOCS:
            for lineno, line in enumerate(self._lines(name), 1):
                if "«" in line or "»" in line:
                    offenders.append(f"{name}:{lineno}: {line.strip()}")
        self.assertEqual(offenders, [])

    def test_no_em_dash_in_public_docs(self):
        """Длинное тире запрещено; канон - короткое дефис [ПАКТ, 16.12]."""
        offenders = []
        for name in DOCS:
            for lineno, line in enumerate(self._lines(name), 1):
                if "\u2014" in line:
                    offenders.append(f"{name}:{lineno}: {line.strip()}")
        self.assertEqual(offenders, [])

    def test_audience_terms_in_public_docs(self):
        """Терминология аудитории: 'пользователь', не 'человек'."""
        offenders = []
        for name in DOCS:
            for lineno, line in enumerate(self._lines(name), 1):
                for pattern in FORBIDDEN:
                    if re.search(pattern, line, re.IGNORECASE):
                        offenders.append(f"{name}:{lineno}: {line.strip()}")
        self.assertEqual(offenders, [])
