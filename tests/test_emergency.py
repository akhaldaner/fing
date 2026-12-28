"""Тесты Фазы А0 для src/emergency.py: сценарии spec:scn-negative-pillow-worst-emergency-limit, 15, 75 + инварианты spec:emergency-mode."""

import sys
import unittest
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]  # корень проекта (папка fing)
sys.path.insert(0, str(ROOT / "src"))  # чтобы видеть модули src/

import emergency  # noqa: E402
import forecast  # noqa: E402

TOLERANCE = Decimal("0.01")
ZERO = Decimal("0")

D1 = date(2027, 3, 1)
D2 = D1 + timedelta(days=1)
D3 = D1 + timedelta(days=2)
D4 = D1 + timedelta(days=3)
D5 = D1 + timedelta(days=4)


def ev(day, type_, amount, flag=""):
    """Одно событие календаря-минимум: только поля, нужные emergency.py."""
    return {
        "date": day.isoformat(),
        "event": "SYN",
        "amount": amount,
        "type": type_,
        "lifecycle": "CONFIRMED",
        "flag": flag,
        "journal_ref": "",
        "comment": "",
    }


def make_records(
    available="100",
    min_cash_required="0",
    survival_floor=ZERO,
    need=Decimal("50"),
    start=D1,
    end=D3,
    events=None,
):
    """Один вызов emergency_caps на 3-дневном окне без событий:
    бюджет 100 ₽, потребность 50 ₽/день."""
    by_date = forecast.group_by_date(events or [])

    def need_fn(day):
        return need

    return emergency.emergency_caps(
        by_date,
        start,
        end,
        available,
        need_fn,
        min_cash_required,
        survival_floor,
        TOLERANCE,
    )


class EmergencyActiveTest(unittest.TestCase):
    """spec:scn-negative-pillow-worst-emergency-limit и spec:emergency-mode: триггеры активации аварийного режима."""

    def test_negative_pillow_activates(self):
        """Projected_Pillow_Worst < 0 → режим активен [spec:scn-negative-pillow-worst-emergency-limit]."""
        self.assertTrue(
            emergency.emergency_active(Decimal("-1"), Decimal("10"), Decimal("10"))
        )

    def test_negative_min_after_scheduled_activates(self):
        """Просадка после scheduled-обязательств → режим активен."""
        self.assertTrue(
            emergency.emergency_active(Decimal("100"), Decimal("-1"), Decimal("10"))
        )

    def test_negative_current_floor_activates(self):
        """Current_Floor < 0 → режим активен."""
        self.assertTrue(
            emergency.emergency_active(Decimal("100"), Decimal("10"), Decimal("-5"))
        )

    def test_all_positive_stays_inactive(self):
        """Все показатели в плюсе → режим НЕ активен [негативный тест]."""
        self.assertFalse(
            emergency.emergency_active(Decimal("100"), Decimal("10"), Decimal("10"))
        )


class SegmentsTest(unittest.TestCase):
    """spec:emergency-segments и spec:scn-single-day-segment-not-glued-to-neighbor: событийные дни - однодневные сегменты, склейка запрещена."""

    def test_adjacent_event_days_not_glued(self):
        """События в D2 и D3 [соседние дни!] → два отдельных сегмента
        [D2,D2] и [D3,D3], а не один [D2,D3] [spec:scn-single-day-segment-not-glued-to-neighbor]."""
        by_date = forecast.group_by_date(
            [ev(D2, "ESSENT", "-100"), ev(D3, "INCOME", "500")]
        )
        segments = emergency.emergency_segments(by_date, D1, D5)
        self.assertEqual(len(segments), 4)
        self.assertEqual(segments[1], (D2, D2))
        self.assertEqual(segments[2], (D3, D3))

    def test_quiet_gap_becomes_own_segment(self):
        """Одно событие в D3: тихие дни до и после - свои сегменты."""
        by_date = forecast.group_by_date([ev(D3, "ESSENT", "-100")])
        segments = emergency.emergency_segments(by_date, D1, D5)
        self.assertEqual(segments, [(D1, D2), (D3, D3), (D4, D5)])


class CapsTest(unittest.TestCase):
    """spec:emergency-phase-limits, spec:survival-floor: детерминированные лимиты, структурный разрыв, SurvivalFloor."""

    def test_cap_is_budget_per_day(self):
        """Бюджет 100 ₽ на 3 дня, потребность 50 ₽/день → cap = 100/3
        [бюджет жестче нормы], статус OK, резерв NET."""
        records = make_records()
        self.assertEqual(len(records), 1)
        rec = records[0]
        self.assertEqual(rec["budget"], Decimal("100"))
        self.assertEqual(rec["daily_cap_exact"], Decimal("100") / 3)
        self.assertEqual(rec["status"], "OK")
        self.assertEqual(rec["reserve_basis"], "NET")

    def test_structural_gap_zero_cap(self):
        """spec:scn-segment-negative-budget-structural-gap: min_cash_required [150] > AvailableCash [100] → budget < 0:
        лимит 0, траты 0, статус STRUCTURAL_GAP."""
        records = make_records(min_cash_required="150")
        rec = records[0]
        self.assertTrue(rec["structural_gap"])
        self.assertEqual(rec["daily_cap_exact"], ZERO)
        self.assertEqual(rec["assumed_spend"], ZERO)
        self.assertEqual(rec["reserve_basis"], "ZERO_BUDGET")
        self.assertEqual(rec["status"], "STRUCTURAL_GAP")

    def test_survival_floor_breach(self):
        """spec:survival-floor: cap 33.33 < SURVIVAL_FLOOR 40 → статус SURVIVAL_FLOOR_BREACH."""
        records = make_records(survival_floor=Decimal("40"))
        self.assertEqual(records[0]["status"], "SURVIVAL_FLOOR_BREACH")


class SolvencyTest(unittest.TestCase):
    """spec:emergency-solvency: траты min[потребность, cap] не уводят кассу в минус."""

    def test_solvency_passes(self):
        """3 дня по cap 100/3 из 100 ₽ → к концу ~0, но не ниже: passed."""
        records = make_records()
        by_date = forecast.group_by_date([])

        def need_fn(day):
            return Decimal("50")

        result = emergency.solvency_simulation(
            by_date, D1, D3, records, need_fn, Decimal("0.01")
        )
        self.assertTrue(result["passed"])
        self.assertGreaterEqual(result["min_cash_after_scheduled_under_caps"], ZERO)
        self.assertGreaterEqual(result["min_day_min_under_caps"], ZERO)
        self.assertEqual(result["binding_timing_segments"], [])

    def test_solvency_fails_on_real_minus(self):
        """Cap 100/день, потребность 1000/день из 100 ₽: day_min уходит
        ниже -tolerance → passed=False [реальный минус, не остаток]."""
        records = [
            {
                "segment_id": 1,
                "start": D1,
                "end": D3,
                "daily_cap_exact": Decimal("100"),
                "cash_before_segment": Decimal("100"),
                "reserve_basis": "NET",
            }
        ]
        by_date = forecast.group_by_date([])

        def need_fn(day):
            return Decimal("1000")

        result = emergency.solvency_simulation(
            by_date, D1, D3, records, need_fn, Decimal("0.01")
        )
        self.assertFalse(result["passed"])


if __name__ == "__main__":
    unittest.main()
