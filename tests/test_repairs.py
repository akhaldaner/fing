"""Воспроизведение дефектов F-01...F-03 (починка consumption.py).

Каждый тест красный на текущем коде, зеленый после правок:
- F-01: remaining_norm суммирует REG без колонки Sign
  (образец нетто - entry.next_balance);
- F-02: active_prepaid держит отмененные позиции и отмененные оригиналы
  (D-023: эффективная запись - последняя в цепочке, отмененные исключены);
- F-03: неопознанная категория исчезает молча
  (§6.1.1: молча распределять запрещено).

Строки - синтетика в формате journal.csv (D-015). Конвенция знаков
entry.next_balance: "+" прибавляет, "-" вычитает; отмена - строка
с противоположным знаком и Ref на отменяемую.
"""

import sys
import unittest
from datetime import date
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import consumption  # noqa: E402

MODEL = {
    "l_norm_food": "10000.00",
    "l_norm_household": "5000.00",
    "l_norm_health": "3000.00",
    "l_norm_care": "2000.00",
    "food_aliases": ["продукты", "еда"],
    "household_aliases": ["хозяйство"],
    "health_aliases": ["аптека", "здоровье"],
    "care_aliases": ["уход"],
    "rare_service_categories": ["доктор"],
}


def jrow(
    rid,
    day,
    sign,
    row_type,
    category,
    amount,
    period="",
    start="",
    ref="",
    comment="",
    eff_category="",
):
    """Строка журнала в формате csv.DictReader (13 полей journal.csv)."""
    return {
        "id": rid,
        "date": day,
        "sign": sign,
        "type": row_type,
        "category": category,
        "eff_category": eff_category,
        "amount": amount,
        "period": period,
        "start": start,
        "balance": "",
        "cashback": "",
        "ref": ref,
        "comment": comment,
    }


class RemainingNormNettoTest(unittest.TestCase):
    """F-01: нетто по знаку в потреблении REG."""

    def test_reversal_nettos_out(self):
        # (-100, +100, -40): потребление 40, не 240. Отмена без ссылки -
        # потерянная цепочка; знак обязан спасти нетто.
        rows = [
            jrow("S1", "2026-11-05", "-", "REG", "продукты", "100.00"),
            jrow("R1", "2026-11-06", "+", "REG", "продукты", "100.00"),
            jrow("S2", "2026-11-07", "-", "REG", "продукты", "40.00"),
        ]
        consumed, remaining, _ = consumption.remaining_norm(
            rows, MODEL, date(2026, 11, 20)
        )
        self.assertEqual(consumed["COMP_FOOD"], Decimal("40"))
        self.assertEqual(remaining["COMP_FOOD"], Decimal("9960.00"))


class ActivePrepaidChainsTest(unittest.TestCase):
    """F-02: цепочки корректировок исключены из prepaid (D-023)."""

    def test_cancelled_chain_excluded(self):
        # 1500/30d исправлено на 1500/60d: одна позиция, таяние 25/день.
        # Текущий код видит три: 50 + 50 + 25 = 125.
        rows = [
            jrow(
                "P1",
                "2026-11-01",
                "-",
                "STOCK",
                "продукты",
                "1500.00",
                period="30d",
                start="2026-11-01",
            ),
            jrow(
                "P2",
                "2026-11-03",
                "+",
                "STOCK",
                "продукты",
                "1500.00",
                period="30d",
                start="2026-11-01",
                ref="P1",
            ),
            jrow(
                "P3",
                "2026-11-03",
                "-",
                "STOCK",
                "продукты",
                "1500.00",
                period="60d",
                start="2026-11-01",
            ),
        ]
        items = consumption.active_prepaid(
            rows, MODEL, date(2026, 11, 1), date(2026, 11, 30)
        )
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["period"], 60)
        draw = consumption.prepaid_drawdown(items, date(2026, 11, 10))
        self.assertEqual(draw["COMP_FOOD"], Decimal("25"))


class UnresolvedVisibilityTest(unittest.TestCase):
    """F-03: неопознанная категория возвращается списком, не тонет."""

    def test_unresolved_rows_reported(self):
        rows = [
            jrow("U1", "2026-11-05", "-", "REG", "мебель", "500.00"),
            jrow(
                "U2",
                "2026-11-06",
                "-",
                "STOCK",
                "мебель",
                "900.00",
                period="30d",
                start="2026-11-06",
            ),
            jrow("S1", "2026-11-07", "-", "REG", "продукты", "100.00"),
        ]
        self.assertEqual(consumption.unresolved_rows(rows, MODEL), ["U1", "U2"])

    def test_reclass_resolves(self):
        rows = [
            jrow("S1", "2026-11-05", "-", "REG", "мебель", "500.00"),
            jrow(
                "R1", "2026-11-06", "", "RECLASS", "", "", ref="S1", eff_category="Еда"
            ),
        ]
        self.assertEqual(consumption.unresolved_rows(rows, MODEL), [])


if __name__ == "__main__":
    unittest.main()
