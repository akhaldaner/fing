"""Г.1: свежесть портфеля после DEBT-события (§8.1, R-CREDIT-01).

set_freshness меняет (или добавляет) DebtFreshness в MODEL — синтетика,
живые data/ не трогаем (D-015).
"""

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import debt  # noqa: E402  (импорт ниже sys.path — норма для тестов)


class SetFreshnessTest(unittest.TestCase):
    def test_replaces_fresh_with_stale(self):
        lines = [
            "## 4. MODEL",
            "### 4.1 Параметры",
            "",
            "| Parameter | Value |",
            "|---|---|",
            "| DebtFreshness | FRESH |",
            "| PIL_CRITICAL | 10000 |",
            "",
            "### 4.2 Открытый слой D",
        ]
        result = debt.set_freshness(lines, "STALE")

        self.assertIn("| DebtFreshness | STALE |", result)
        self.assertIn("| PIL_CRITICAL | 10000 |", result)
        # исходный список не изменился (чистая функция)
        self.assertIn("| DebtFreshness | FRESH |", lines)

    def test_idempotent_when_already_stale(self):
        lines = [
            "### 4.1 Параметры",
            "| Parameter | Value |",
            "|---|---|",
            "| DebtFreshness | STALE |",
        ]
        result = debt.set_freshness(lines, "STALE")

        freshness_rows = [l for l in result if "DebtFreshness" in l]
        self.assertEqual(freshness_rows, ["| DebtFreshness | STALE |"])

    def test_inserts_when_param_missing(self):
        lines = [
            "### 4.1 Параметры",
            "| Parameter | Value |",
            "|---|---|",
            "| PIL_CRITICAL | 10000 |",
            "",
            "### 4.2 Открытый слой D",
        ]
        result = debt.set_freshness(lines, "STALE")

        self.assertIn("| DebtFreshness | STALE |", result)
        # вставлено внутрь таблицы параметров — до следующего подблока
        self.assertLess(
            result.index("| DebtFreshness | STALE |"),
            result.index("### 4.2 Открытый слой D"),
        )

    def test_no_params_block_no_change(self):
        lines = ["## 1. JOURNAL", "| A-1 | 2026-11-16 | - | DEBT |"]
        result = debt.set_freshness(lines, "STALE")

        self.assertEqual(result, lines)

    def test_ignores_same_name_outside_params(self):
        # похожее имя в другом подблоке — не трогаем
        lines = [
            "### 4.4 DebtRollForward",
            "| Field | Value |",
            "|---|---|",
            "| DebtFreshnessNote | whatever |",
        ]
        result = debt.set_freshness(lines, "STALE")

        self.assertEqual(result, lines)


if __name__ == "__main__":
    unittest.main()
