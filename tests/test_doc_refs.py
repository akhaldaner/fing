"""Сторож ссылок на решения: гигиена координат в .py-файлах проекта.

Разрешено в зоне src/ и tests/:
- ссылка с расшифровкой вида «D-0NN (два-три слова)»;
- в tests/ голые идентификаторы тестовых записей D-001, D-002, D-003.

Запрещено в зоне: голый код D-0NN без расшифровки, коды DD-N и F-NN.
Сторож сам входит в зону: собственный файл не содержит запрещенных
примеров - грязные строки в тестах детектора собираются из кусков.
"""

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

RE_FORBIDDEN = re.compile(r"\bDD-\d+\b|\bF-\d{2}\b")
RE_DECISION = re.compile(r"\bD-0\d{2}\b")
TESTDATA_IDS = ("D-001", "D-002", "D-003")


def check_text(text, allow_testdata_ids):
    """Собрать нарушения гигиены координат в тексте одного файла."""
    violations = []
    for lineno, line in enumerate(text.splitlines(), start=1):
        for m in RE_FORBIDDEN.finditer(line):
            violations.append(f"строка {lineno}: запрещенный код {m.group(0)}")
        for m in RE_DECISION.finditer(line):
            if line[m.end() :].lstrip().startswith("("):
                continue  # ссылка с расшифровкой
            if allow_testdata_ids and m.group(0) in TESTDATA_IDS:
                continue  # идентификатор тестовой записи, не ссылка
            violations.append(f"строка {lineno}: голый код {m.group(0)}")
    return violations


def iter_py(subdir):
    return sorted((ROOT / subdir).rglob("*.py"))


class TestDocRefsDetector(unittest.TestCase):
    def test_detector_flags_bare_and_forbidden(self):
        bad = "# " + "D-0" + "99 без расшифровки; " + "DD-" + "7; " + "F-" + "42"
        self.assertEqual(len(check_text(bad, allow_testdata_ids=False)), 3)

    def test_detector_allows_glossed_and_testdata(self):
        good = (
            "# "
            + "D-0"
            + "21 (цепочка корректировок); "
            + "D-001"
            + " как ID тестовой записи"
        )
        self.assertEqual(check_text(good, allow_testdata_ids=True), [])


class TestDocRefsSrc(unittest.TestCase):
    def test_src_has_no_bare_codes(self):
        found = []
        for path in iter_py("src"):
            text = path.read_text(encoding="utf-8")
            for item in check_text(text, allow_testdata_ids=False):
                found.append(f"{path.relative_to(ROOT)}: {item}")
        self.assertEqual(found, [])


class TestDocRefsTests(unittest.TestCase):
    def test_tests_have_only_testdata_bare_codes(self):
        found = []
        for path in iter_py("tests"):
            text = path.read_text(encoding="utf-8")
            for item in check_text(text, allow_testdata_ids=True):
                found.append(f"{path.relative_to(ROOT)}: {item}")
        self.assertEqual(found, [])


class TestGlossBodyMatch(unittest.TestCase):
    """Сторож v2 (24.11): слова глоссы "D-0NN (слова)" обязаны встречаться
    в теле решения D-0NN в DECISIONS.md. Форма без смысла не проходит:
    глосса может ссылаться на несуществующее решение или не на то
    (показано на расхождении поколений DECISIONS, 24.11)."""

    maxDiff = None  # полный вывод списка расхождений
    RE_GLOSS = re.compile("D-0" + r"\d{2} \(([^)]+)\)")
    RE_RECORD = re.compile(r"^- (?:\*\*)?(D-0" + r"\d{2})(?:\*\*)? \(", re.M)
    SKIP = {"D-001", "D-002", "D-003"}  # тестовые ID, глоссы не проверяем

    @classmethod
    def setUpClass(cls):
        from pathlib import Path

        root = Path(__file__).resolve().parents[1]
        path = root / "DECISIONS.md"
        if not path.exists():
            raise RuntimeError("DECISIONS.md не найден: " + str(path))
        text = path.read_text(encoding="utf-8")
        marks = list(cls.RE_RECORD.finditer(text))
        cls.records = {}
        for i, m in enumerate(marks):
            end = marks[i + 1].start() if i + 1 < len(marks) else len(text)
            cls.records[m.group(1)] = text[m.start() : end].lower()

    def test_gloss_words_match_decision_body(self):
        from pathlib import Path

        root = Path(__file__).resolve().parents[1]
        files = sorted(root.glob("src/**/*.py"))
        files += sorted((root / "tests").glob("*.py"))
        bad = []
        for path in files:
            text = path.read_text(encoding="utf-8")
            for line_no, line in enumerate(text.splitlines(), 1):
                for m in self.RE_GLOSS.finditer(line):
                    num = m.group(0)[:5]
                    if num in self.SKIP:
                        continue
                    gloss = m.group(1)
                    body = self.records.get(num)
                    if body is None:
                        bad.append(
                            f"{path.name}:{line_no}: {num} ({gloss}) - "
                            f"нет записи в DECISIONS.md"
                        )
                        continue
                    tokens = [
                        t
                        for t in re.findall(r"[0-9a-zа-я]+", gloss.lower())
                        if len(t) >= 3
                    ]
                    missing = [t for t in tokens if t not in body]
                    if missing:
                        bad.append(
                            f"{path.name}:{line_no}: {num} ({gloss}) - "
                            f"слов нет в теле решения: {missing}"
                        )
        self.assertEqual([], bad)
