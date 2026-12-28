"""Тесты Фазы А0 для src/forecast.py: сценарии spec:scn-same-day-obligation-before-income, 8, 9, 61, 63, 69."""

import sys
import unittest
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]  # корень проекта (папка fing)
sys.path.insert(0, str(ROOT / "src"))  # чтобы видеть модули src/

import forecast  # noqa: E402  (импорт ниже sys.path - норма для тестов)

TOLERANCE = Decimal("0.01")  # как arithmetic_residual_tolerance в MODEL


def event(day, type_, amount, flag="", lifecycle="CONFIRMED"):
    """Одно событие календаря-минимум: только поля, нужные forecast.py."""
    return {
        "date": day.isoformat(),
        "event": "SYN",
        "amount": amount,
        "type": type_,
        "lifecycle": lifecycle,
        "flag": flag,
        "journal_ref": "",
        "comment": "",
    }


def worksheet_for(events, start, days, opening="2000"):
    """Прогон build_worksheet: days дней начиная с start, стартовый баланс opening."""
    by_date = forecast.group_by_date(events)
    end = start + timedelta(days=days - 1)
    return forecast.build_worksheet(start, end, by_date, opening)


DAY1 = date(2027, 2, 1)


class IntradayOrderTest(unittest.TestCase):
    """spec:scn-same-day-obligation-before-income, 8, 9: порядок операций внутри дня по spec:intraday-order.

    Во всех трех тестах: баланс 2000, расход -1000, доход +5000.
    Меняется только порядок применения - меняется day_min.
    """

    def test_obligation_before_income_by_default(self):
        """spec:scn-same-day-obligation-before-income: обязательство и доход в один день без флага -
        худший момент считает обязательство до дохода."""
        events = [
            event(DAY1, "ESSENT", "-1000"),
            event(DAY1, "INCOME", "5000"),
        ]
        row = worksheet_for(events, DAY1, 1)[0]
        self.assertEqual(row["cash_after_scheduled"], Decimal("1000"))
        self.assertEqual(row["day_min"], Decimal("1000"))
        self.assertEqual(row["cash_close"], Decimal("6000"))

    def test_pay_after_income_flag(self):
        """spec:scn-pay-after-income-flag-order: pay_after_income=true - обязательство применяется
        после доходов дня."""
        events = [
            event(DAY1, "ESSENT", "-1000", flag="pay_after_income=true"),
            event(DAY1, "INCOME", "5000"),
        ]
        row = worksheet_for(events, DAY1, 1)[0]
        self.assertEqual(row["cash_after_scheduled"], Decimal("2000"))
        self.assertEqual(row["cash_after_deferred"], Decimal("6000"))
        self.assertEqual(row["day_min"], Decimal("2000"))

    def test_early_confirmed_income_flag(self):
        """spec:scn-early-confirmed-income-order: income_timing=EARLY_CONFIRMED - доход применяется
        до обязательств дня."""
        events = [
            event(DAY1, "ESSENT", "-1000"),
            event(DAY1, "INCOME", "5000", flag="income_timing=EARLY_CONFIRMED"),
        ]
        row = worksheet_for(events, DAY1, 1)[0]
        self.assertEqual(row["cash_after_early_income"], Decimal("7000"))
        self.assertEqual(row["cash_after_scheduled"], Decimal("6000"))
        self.assertEqual(row["day_min"], Decimal("6000"))


class WorstDateTest(unittest.TestCase):
    """spec:scn-equal-day-min-picks-earliest-worst-date: равные минимумы на двух датах - WorstDate = самая ранняя."""

    def test_equal_minima_earliest_day_wins(self):
        """День 2 [расход -500] и день 3 [доход +3000 без флага] имеют
        одинаковый day_min = 1500; худшим должен стать день 2."""
        day2 = DAY1 + timedelta(days=1)
        day3 = DAY1 + timedelta(days=2)
        events = [
            event(day2, "ESSENT", "-500"),
            event(day3, "INCOME", "3000"),
        ]
        ws = worksheet_for(events, DAY1, 4)
        self.assertEqual(ws[1]["day_min"], Decimal("1500"))
        self.assertEqual(ws[2]["day_min"], Decimal("1500"))
        worst = forecast.worst_date(ws)
        self.assertEqual(worst["date"], day2.isoformat())


class ArithmeticCheckTest(unittest.TestCase):
    """spec:scn-residual-closing-above-tolerance-not-published, spec:forecast-self-check: самопроверка spec:forecast-self-check проходит на честных числах
    и ловит подделанные."""

    def _three_day_events(self):
        day2 = DAY1 + timedelta(days=1)
        day3 = DAY1 + timedelta(days=2)
        return [
            event(DAY1, "ESSENT", "-500"),
            event(day2, "INCOME", "3000"),
            event(day3, "ESSENT", "-100"),
        ]

    def test_honest_worksheet_passes(self):
        """Честный прогон: residual_closing = 0, residual_worst = 0, PASS."""
        ws = worksheet_for(self._three_day_events(), DAY1, 3)
        res_c, res_w, passed = forecast.arithmetic_check(ws, "2000", TOLERANCE)
        self.assertEqual(res_c, Decimal("0"))
        self.assertEqual(res_w, Decimal("0"))
        self.assertTrue(passed)

    def test_tampered_close_fails(self):
        """Подделали cash_close последнего дня на +10 - самопроверка FAIL:
        это доказывает, что spec:forecast-self-check реально считает, а не пропускает все."""
        ws = worksheet_for(self._three_day_events(), DAY1, 3)
        ws[-1]["cash_close"] += Decimal("10")
        res_c, res_w, passed = forecast.arithmetic_check(ws, "2000", TOLERANCE)
        self.assertFalse(passed)
        self.assertEqual(res_c, Decimal("10"))
        self.assertEqual(res_w, Decimal("0"))


class CashbackNotInForecastTest(unittest.TestCase):
    """spec:scn-cashback-account-snapshot-info-only: бонусы не участвуют в рублевом прогнозе."""

    def test_info_event_not_a_flow(self):
        """INFO нет среди FLOW_TYPES - событие-кэшбэк даже
        с lifecycle=CONFIRMED не входит в денежный поток."""
        events = [event(DAY1, "INFO", "0")]
        self.assertEqual(forecast.active_events(events), [])

    def test_cashback_field_does_not_move_cash(self):
        """Поле cashback в событии игнорируется расчетом: деньги двигает
        только amount. Огромный 'бонусный счет' не спасает от расхода."""
        events = [event(DAY1, "ESSENT", "-100")]
        events[0]["cashback"] = "99999"
        row = worksheet_for(events, DAY1, 1)[0]
        self.assertEqual(row["cash_close"], Decimal("1900"))


if __name__ == "__main__":
    unittest.main()
