"""Контракт открытого слоя D: конвертер и confirm читают один список id.
Каноническая шапка spec:open-problems [9 колонок], статусы OPEN/IN_PROGRESS/RESOLVED.
Синтетика; живые data/ не трогаются.
"""

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import confirm  # noqa: E402
import convert_user  # noqa: E402

TEXT = (
    "## 4. MODEL\n"
    "\n"
    "### 4.2. Открытый слой D\n"
    "\n"
    "| ID|Opened|Event|Class|Severity|Status|Action|Due|Resolution|\n"
    "| ---|---|---|---|---|---|---|---|---|\n"
    "| D-001|2026-12-01|расхождение кассы|CASH|HIGH|OPEN|проверить|||\n"
    "| D-002|2026-12-01|расхождение долга|DEBT|MEDIUM|IN_PROGRESS|в работе|||\n"
    "| D-003|2026-11-10|старая запись|CASH|HIGH|RESOLVED|||закрыто|\n"
)

EMPTY = (
    "## 4. MODEL\n"
    "\n"
    "### 4.2. Открытый слой D\n"
    "\n"
    "| ID|Opened|Event|Class|Severity|Status|Action|Due|Resolution|\n"
    "| ---|---|---|---|---|---|---|---|---|\n"
)


class CanonicalLayerDAgreementTest(unittest.TestCase):
    """Оба ридера дают одинаковый список открытых id на канонической шапке."""

    def test_open_ids_agree(self):
        converter = convert_user.parse_user_data(TEXT)[5]
        confirm_records = confirm.open_d_records(TEXT.splitlines())
        self.assertEqual(
            [item["id"] for item in converter],
            [record["ID"] for record in confirm_records],
        )

    def test_in_progress_included(self):
        converter = convert_user.parse_user_data(TEXT)[5]
        self.assertIn("D-002", [item["id"] for item in converter])

    def test_resolved_excluded(self):
        converter = convert_user.parse_user_data(TEXT)[5]
        self.assertNotIn("D-003", [item["id"] for item in converter])

    def test_empty_section(self):
        self.assertEqual(convert_user.parse_user_data(EMPTY)[5], [])
        self.assertEqual(confirm.open_d_records(EMPTY.splitlines()), [])


if __name__ == "__main__":
    unittest.main()
