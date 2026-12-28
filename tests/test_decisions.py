"""Решения модели user_data.md MODEL 4.3: writer и reader по шапке, автономер,
открытый слой D не трогается. Синтетика [D-014 (песочница)].
"""

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import confirm  # noqa: E402

LINES = [
    "## 4. MODEL",
    "",
    "### 4.2. Слой D - открытые проблемы",
    "| ID|Opened|Event|Class|Severity|Status|Action|Due|Resolution|",
    "| ---|---|---|---|---|---|---|---|---|",
    "",
    "### 4.3. Решения модели",
    "| ID|Area|Decision|Effect|",
    "| ---|---|---|---|",
    "",
    "=== END USER DATA ===",
]


class DecisionWriterReaderTest(unittest.TestCase):
    def test_add_decision_roundtrip(self):
        got = confirm.add_decision(
            LINES,
            {"Area": "L_norm", "Decision": "калибровка", "Effect": "норма поднята"},
        )
        records = confirm.decision_records(got)
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["ID"], f"DD-{1:03d}")
        self.assertEqual(records[0]["Area"], "L_norm")
        self.assertEqual(records[0]["Decision"], "калибровка")
        self.assertEqual(records[0]["Effect"], "норма поднята")

    def test_second_decision_increments(self):
        once = confirm.add_decision(LINES, {"Area": "L_norm"})
        twice = confirm.add_decision(once, {"Area": "L_norm"})
        ids = [r["ID"] for r in confirm.decision_records(twice)]
        self.assertEqual(ids, [f"DD-{1:03d}", f"DD-{2:03d}"])

    def test_decisions_not_open_layer(self):
        got = confirm.add_decision(LINES, {"Area": "L_norm"})
        self.assertEqual(confirm.open_d_records(got), [])

    def test_layer_d_not_decisions(self):
        got = confirm.add_d_record(
            LINES,
            {
                "Opened": "2026-12-06",
                "Event": "расхождение",
                "Class": "CASH",
                "Severity": "HIGH",
                "Status": "OPEN",
            },
        )
        self.assertEqual(confirm.decision_records(got), [])

    def test_missing_section_creates_canonically(self):
        """Подблока нет - каноническое создание D-074 (создание подблоков
        MODEL): запись обязана быть сделана, не потеряна."""
        lines = [l for l in LINES if not l.startswith("### 4.3")]
        result = confirm.add_decision(lines, {"Area": "L_norm"})
        records = confirm.decision_records(result)
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["ID"], f"DD-{1:03d}")
        self.assertEqual(records[0]["Area"], "L_norm")

    def test_input_unchanged(self):
        snapshot = LINES[:]
        confirm.add_decision(LINES, {"Area": "L_norm"})
        self.assertEqual(LINES, snapshot)


if __name__ == "__main__":
    unittest.main()
