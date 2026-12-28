"""Буфер доверия при открытых HIGH [spec:lnorm-daily, D-067 (буфер доверия при открытых HIGH)]:
ступени <3 и 3-5 безусловны, стаж >=6 зависит от открытой HIGH.
Чтение открытого слоя на краю и признак HIGH для двух форм записи.
Синтетика во временном каталоге [D-014 (песочница)].
"""

import sys
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import confirm  # noqa: E402
import consumption  # noqa: E402

SIX_MONTHS = "2026-06,2026-07,2026-08,2026-09,2026-10,2026-11"


class ConfidenceBufferTest(unittest.TestCase):
    """Пять случаев буфера: при <3+HIGH буфер остается 5%, не 2%."""

    def test_short_history_without_high(self):
        self.assertEqual(consumption.confidence_buffer(0, False), Decimal("0.05"))

    def test_short_history_with_high_stays_five(self):
        self.assertEqual(consumption.confidence_buffer(2, True), Decimal("0.05"))

    def test_middle_history_with_high(self):
        self.assertEqual(consumption.confidence_buffer(4, True), Decimal("0.02"))

    def test_long_history_without_high_zero(self):
        self.assertEqual(consumption.confidence_buffer(6, False), Decimal("0"))

    def test_long_history_with_high_two(self):
        self.assertEqual(consumption.confidence_buffer(6, True), Decimal("0.02"))


class HasOpenHighTest(unittest.TestCase):
    """Признак HIGH для обеих форм записи; RESOLVED и MEDIUM не блокируют."""

    def test_converter_shape(self):
        rows = [{"id": "D-001", "severity": "HIGH", "status": "IN_PROGRESS"}]
        self.assertTrue(confirm.has_open_high(rows))

    def test_header_shape(self):
        rows = [{"ID": "D-001", "Severity": "HIGH", "Status": "OPEN"}]
        self.assertTrue(confirm.has_open_high(rows))

    def test_resolved_not_open(self):
        rows = [{"ID": "D-001", "Severity": "HIGH", "Status": "RESOLVED"}]
        self.assertFalse(confirm.has_open_high(rows))

    def test_medium_not_high(self):
        rows = [{"ID": "D-002", "Severity": "MEDIUM", "Status": "OPEN"}]
        self.assertFalse(confirm.has_open_high(rows))

    def test_empty_list(self):
        self.assertFalse(confirm.has_open_high([]))


class ReadOpenDTest(unittest.TestCase):
    """Чтение слоя на краю: файла нет - пусто, не падение."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / "data").mkdir()

    def test_missing_source_returns_empty(self):
        self.assertEqual(confirm.read_open_d(self.root), [])

    def test_reads_open_records(self):
        text = (
            "## 4. MODEL\n"
            "\n"
            "### 4.2. Открытый слой D\n"
            "\n"
            "| ID|Opened|Event|Class|Severity|Status|Action|Due|Resolution|\n"
            "| ---|---|---|---|---|---|---|---|---|\n"
            "| D-001|2026-12-01|расхождение|CASH|HIGH|OPEN|проверить|||\n"
        )
        (self.root / "data" / "user_data.md").write_text(text, encoding="utf-8")
        rows = confirm.read_open_d(self.root)
        self.assertEqual([r["ID"] for r in rows], ["D-001"])
        self.assertTrue(confirm.has_open_high(rows))


if __name__ == "__main__":
    unittest.main()
