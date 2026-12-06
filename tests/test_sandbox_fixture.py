"""Песочная фикстура боевого формата: проходит предполётную проверку.
Живые data/ не трогаются (D-014 (песочница)). Файл - вход для ручных
сценариев через интерфейс; ожидания чисел живут в сценариях, не здесь.
"""

import sys
import unittest
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import convert_user  # noqa: E402
import validate  # noqa: E402

FIXTURE = ROOT / "tests" / "fixtures" / "sandbox_user_data.md"


class SandboxFixtureTest(unittest.TestCase):
    """Каркас, синтетика и предполётная проверка."""

    @classmethod
    def setUpClass(cls):
        cls.text = FIXTURE.read_text(encoding="utf-8")
        (
            cls.journal,
            cls.calendar,
            cls.credits,
            cls.params,
            cls.rollforward,
            cls.open_d,
        ) = convert_user.parse_user_data(cls.text)
        cls.model = convert_user.build_model_json(cls.params, cls.rollforward)

    def test_sections_present(self):
        for marker in (
            "## 1.",
            "## 2.",
            "## 3.",
            "## 4.",
            "### 4.1",
            "### 4.2",
            "### 4.3",
            "### 4.4",
            "### 4.5",
        ):
            self.assertIn(marker, self.text)

    def test_ids_are_battle_format(self):
        """Команды читают журнал только по строкам '| A-'."""
        for row in self.journal:
            self.assertTrue(row["id"].startswith("A-"), row["id"])

    def test_consumption_categories_synthetic(self):
        for row in self.journal:
            if row["type"] in ("REG", "STOCK", "RARE"):
                self.assertTrue(row["category"].startswith("syn"), row["id"])

    def test_open_layer_empty(self):
        self.assertEqual(self.open_d, [])

    def test_passes_preflight(self):
        saved_e, saved_w = list(validate.ERRORS), list(validate.WARNINGS)
        try:
            validate.ERRORS.clear()
            validate.WARNINGS.clear()
            validate.validate_model(self.model)
            ids = validate.validate_journal(self.journal, self.model)
            validate.validate_calendar(
                self.calendar, ids, self.journal, date(2026, 12, 3)
            )
            validate.validate_credits(self.credits, self.model)
            self.assertEqual(validate.ERRORS, [])
        finally:
            validate.ERRORS[:] = saved_e
            validate.WARNINGS[:] = saved_w
