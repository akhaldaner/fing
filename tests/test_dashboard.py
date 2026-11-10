"""Тесты Фазы А для src/dashboard.py: сценарий §17-30 (семантика Cashback §9.2)."""

import sys
import unittest
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]  # корень проекта (папка fing)
sys.path.insert(0, str(ROOT / "src"))  # чтобы видеть модули src/

import dashboard  # noqa: E402  (импорт ниже sys.path — норма для тестов)


def jrow(day, cashback):
    """Одна строка журнала-минимум: только поля, нужные latest_cashback."""
    return {"date": day, "cashback": cashback}


class LatestCashbackTest(unittest.TestCase):
    """§17-30: Cashback = ACCOUNT_BALANCE_SNAPSHOT.

    Пустая ячейка — «не зафиксировано», а не ноль: она не затирает
    предыдущий снимок. Нуль — валидный снимок (банк честно показал 0).
    """

    def test_last_nonempty_snapshot_wins(self):
        """Побеждает последний непустой снимок, даже если он в середине."""
        journal = [
            jrow("2027-01-01", "100"),
            jrow("2027-01-02", ""),
            jrow("2027-01-03", "250.50"),
        ]
        self.assertEqual(
            dashboard.latest_cashback(journal),
            (Decimal("250.50"), "2027-01-03"),
        )

    def test_trailing_empty_keeps_previous(self):
        """Пустой Cashback в конце не обнуляет справочный бонусный остаток —
        пустое ≠ ноль (§17-30: пустой не наследуется принудительно)."""
        journal = [jrow("2027-01-01", "100"), jrow("2027-01-02", "")]
        self.assertEqual(
            dashboard.latest_cashback(journal),
            (Decimal("100"), "2027-01-01"),
        )

    def test_zero_is_real_snapshot(self):
        """«0» — честный снимок: банк показал пустой бонусный счёт,
        и это зафиксировано."""
        journal = [jrow("2027-01-01", "100"), jrow("2027-01-02", "0")]
        self.assertEqual(
            dashboard.latest_cashback(journal),
            (Decimal("0"), "2027-01-02"),
        )

    def test_no_snapshots_at_all(self):
        """Снимков нет — справочный остаток 0 без даты (дефолт функции)."""
        self.assertEqual(
            dashboard.latest_cashback([jrow("2027-01-01", "")]),
            (Decimal("0"), ""),
        )


if __name__ == "__main__":
    unittest.main()
