"""Категория расхода: канонические метки компонентов принимаются наравне
с алиасами MODEL [spec:l-norm-alias]. Живой прогон 04.12: ввод Здоровье отклонялся,
потому что распознавателю передавалась только category, без eff_category.
Синтетика; живые data/ не трогаются [D-014 (песочница)].
"""

import contextlib
import io
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import entry  # noqa: E402

MODEL = {
    "food_aliases": ["synfood"],
    "household_aliases": [],
    "health_aliases": ["лекарства"],
    "care_aliases": [],
}


class CategoryLabelTest(unittest.TestCase):
    """Метка компонента и алиас дают один компонент; мусор не принимается."""

    def _ask(self, inputs):
        with mock.patch(
            "builtins.input", side_effect=inputs
        ), contextlib.redirect_stdout(io.StringIO()):
            return entry.ask_category(MODEL)

    def test_component_label_accepted(self):
        self.assertEqual(self._ask(["Здоровье"]), ("Здоровье", "COMP_HEALTH"))

    def test_label_case_insensitive(self):
        self.assertEqual(self._ask(["здоровье"]), ("здоровье", "COMP_HEALTH"))

    def test_alias_still_accepted(self):
        self.assertEqual(self._ask(["лекарства"]), ("лекарства", "COMP_HEALTH"))

    def test_unknown_then_exit(self):
        self.assertIsNone(self._ask(["998", "выход"]))


if __name__ == "__main__":
    unittest.main()
