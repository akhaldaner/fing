"""Слой D: читатель open_d_records (19.11)."""

import unittest

import confirm

LINES = [
    "### 4.2. Слой D - открытые проблемы",
    "",
    "| ID|Opened|Event|Class|Severity|Status|Action|Due|Resolution|",
    "| ---|---|---|---|---|---|---|---|---|",
    "| D-001 | 2026-11-19 | cash-check; computed=1; bank=2; diff=1 | CASH | MEDIUM | OPEN | проверить записи |  |  |",
    "| D-002 | 2026-11-18 | старое | CASH | HIGH | RESOLVED |  |  |  |",
]


class OpenDRecordsTest(unittest.TestCase):
    def test_open_returned(self):
        records = confirm.open_d_records(LINES)
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["ID"], "D-001")
        self.assertEqual(records[0]["Severity"], "MEDIUM")

    def test_resolved_skipped(self):
        records = confirm.open_d_records(LINES)
        self.assertNotIn("D-002", [r["ID"] for r in records])

    def test_empty_section(self):
        self.assertEqual(confirm.open_d_records(["### 4.2", "| a |", "| --- |"]), [])
