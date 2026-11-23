"""Тесты Фазы А для src/dashboard.py: сценарий §17-30 (семантика Cashback §9.2)."""

import sys
import unittest
from datetime import date
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]  # корень проекта (папка fing)
sys.path.insert(0, str(ROOT / "src"))  # чтобы видеть модули src/

import dashboard  # noqa: E402  (импорт ниже sys.path - норма для тестов)


def jrow(day, cashback):
    """Одна строка журнала-минимум: только поля, нужные latest_cashback."""
    return {"date": day, "cashback": cashback}


class LatestCashbackTest(unittest.TestCase):
    """§17-30: Cashback = ACCOUNT_BALANCE_SNAPSHOT.

    Пустая ячейка - 'не зафиксировано', а не ноль: она не затирает
    предыдущий снимок. Нуль - валидный снимок (банк честно показал 0).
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
        """Пустой Cashback в конце не обнуляет справочный бонусный остаток -
        пустое ≠ ноль (§17-30: пустой не наследуется принудительно)."""
        journal = [jrow("2027-01-01", "100"), jrow("2027-01-02", "")]
        self.assertEqual(
            dashboard.latest_cashback(journal),
            (Decimal("100"), "2027-01-01"),
        )

    def test_zero_is_real_snapshot(self):
        """'0' - честный снимок: банк показал пустой бонусный счет,
        и это зафиксировано."""
        journal = [jrow("2027-01-01", "100"), jrow("2027-01-02", "0")]
        self.assertEqual(
            dashboard.latest_cashback(journal),
            (Decimal("0"), "2027-01-02"),
        )

    def test_no_snapshots_at_all(self):
        """Снимков нет - справочный остаток 0 без даты (дефолт функции)."""
        self.assertEqual(
            dashboard.latest_cashback([jrow("2027-01-01", "")]),
            (Decimal("0"), ""),
        )


def crow(day, event, amount, typ):
    """Одна строка календаря-минимум для чистых функций dashboard (Б.5)."""
    return {"date": day, "event": event, "amount": amount, "type": typ}


class ReservedOutflowsTest(unittest.TestCase):
    """Б.5 / R-DEF-08: 'зарезервировано' = живые обязательства в окне прогноза."""

    def test_sums_mandatory_types_only(self):
        """ESSENT + DEBT + ONEOFF суммируются; INCOME не резервирует."""
        events = [
            crow("2027-02-10", "ЖКХ", "-3500", "ESSENT"),
            crow("2027-02-12", "Кредит", "-12000", "DEBT"),
            crow("2027-02-15", "Стрижка", "-1500", "ONEOFF"),
            crow("2027-02-20", "Зарплата", "90000", "INCOME"),
        ]
        got = dashboard.reserved_outflows(events, date(2027, 2, 5), date(2027, 3, 5))
        self.assertEqual(got, Decimal("17000"))

    def test_outside_window_not_counted(self):
        """Событие до начала окна прогноза в бронь не входит."""
        events = [crow("2027-02-01", "ЖКХ", "-3500", "ESSENT")]
        got = dashboard.reserved_outflows(events, date(2027, 2, 5), date(2027, 3, 5))
        self.assertEqual(got, Decimal("0"))

    def test_expense_amounts_are_negative(self):
        """Суммы расходов в календаре отрицательные - бронь берется по модулю."""
        events = [crow("2027-02-10", "Интернет", "-800", "ESSENT")]
        got = dashboard.reserved_outflows(events, date(2027, 2, 5), date(2027, 2, 20))
        self.assertEqual(got, Decimal("800"))


class OverdueRisksTest(unittest.TestCase):
    """Б.5: маркер риска просрочки - ESSENT/DEBT в день с day_min < 0."""

    def wrow(self, day, day_min):
        """Минимальная строка worksheet: только дата и day_min."""
        return {"date": day, "day_min": Decimal(str(day_min))}

    def test_mandatory_in_negative_day_flagged(self):
        events = [crow("2027-02-10", "Кредит", "-12000", "DEBT")]
        worksheet = [self.wrow("2027-02-10", "-5000")]
        self.assertEqual(len(dashboard.overdue_risks(events, worksheet)), 1)

    def test_positive_day_is_safe(self):
        events = [crow("2027-02-10", "ЖКХ", "-3500", "ESSENT")]
        worksheet = [self.wrow("2027-02-10", "20000")]
        self.assertEqual(dashboard.overdue_risks(events, worksheet), [])

    def test_income_and_oneoff_ignored(self):
        """Маркер - только для обязательств; доход и разовая покупка не маркируются."""
        events = [
            crow("2027-02-10", "Зарплата", "90000", "INCOME"),
            crow("2027-02-10", "Покупка", "-5000", "ONEOFF"),
        ]
        worksheet = [self.wrow("2027-02-10", "-100")]
        self.assertEqual(dashboard.overdue_risks(events, worksheet), [])

    def test_event_outside_worksheet_ignored(self):
        """Событие вне окна (нет строки дня) - сверять не с чем, пропуск."""
        events = [crow("2027-01-01", "ЖКХ", "-3500", "ESSENT")]
        worksheet = [self.wrow("2027-02-10", "-100")]
        self.assertEqual(dashboard.overdue_risks(events, worksheet), [])


class MoneyUntilIncomeTest(unittest.TestCase):
    """Б.7: деньги до дохода - обязательства, жизнь, остаток."""

    def test_obligations_living_left(self):
        """Обязательства окна суммируются, жизнь = Σ living_need,
        остаток = доступно − обязательства − жизнь."""
        by_date = {
            "2027-02-10": [
                crow("2027-02-10", "ЖКХ", "-3500", "ESSENT"),
                crow("2027-02-10", "Зарплата", "90000", "INCOME"),
            ],
            "2027-02-12": [crow("2027-02-12", "Кредит", "-12000", "DEBT")],
        }
        plan = dashboard.money_until_income(
            Decimal("20000"),
            by_date,
            lambda day: Decimal("100"),
            date(2027, 2, 10),
            date(2027, 2, 12),
        )
        self.assertEqual(plan["obligations"], Decimal("15500"))  # 3500 + 12000
        self.assertEqual(plan["living"], Decimal("300"))  # 3 дня × 100
        self.assertEqual(plan["left"], Decimal("4200"))  # 20000 − 15500 − 300

    def test_income_event_not_reserved(self):
        """Доход внутри окна - не обязательство и в резерв не идет."""
        by_date = {"2027-02-10": [crow("2027-02-10", "Зарплата", "90000", "INCOME")]}
        plan = dashboard.money_until_income(
            Decimal("0"),
            by_date,
            lambda day: Decimal("0"),
            date(2027, 2, 10),
            date(2027, 2, 10),
        )
        self.assertEqual(plan["obligations"], Decimal("0"))

    def test_shortage_is_negative(self):
        """Денег меньше, чем нужно, - остаток отрицательный (не хватает).
        Окно 10–11.02 = 2 дня × 600 = 1200 жизни; 1000 − 1200 = −200."""
        plan = dashboard.money_until_income(
            Decimal("1000"),
            {},
            lambda day: Decimal("600"),
            date(2027, 2, 10),
            date(2027, 2, 11),
        )
        self.assertEqual(plan["left"], Decimal("-200"))


class PillowStatusTest(unittest.TestCase):
    """Б.7: статус подушки - не сформирована / сформирована / оптимальна."""

    def test_not_formed(self):
        status, amount = dashboard.pillow_status(
            Decimal("500"), Decimal("10000"), Decimal("46000")
        )
        self.assertEqual((status, amount), ("not_formed", Decimal("9500")))

    def test_formed(self):
        status, amount = dashboard.pillow_status(
            Decimal("20000"), Decimal("10000"), Decimal("46000")
        )
        self.assertEqual((status, amount), ("formed", Decimal("26000")))

    def test_optimal(self):
        status, amount = dashboard.pillow_status(
            Decimal("50000"), Decimal("10000"), Decimal("46000")
        )
        self.assertEqual((status, amount), ("optimal", Decimal("4000")))


class BlockerAdviceTest(unittest.TestCase):
    """Б.7: блокер досрочки человеческим языком, с ближайшим шагом."""

    def test_hg05_has_date_and_step(self):
        advice = dashboard.blocker_advice("HG-05", date(2027, 2, 12))
        self.assertIn("12.02.2027", advice)
        self.assertIn("баланс", advice)

    def test_no_gate_no_advice(self):
        self.assertIsNone(dashboard.blocker_advice(None, date(2027, 2, 12)))


class EnvelopeSplitTest(unittest.TestCase):
    """Б.8: конверты - водопад обязательства → жизнь → подушка → свободно."""

    def test_shortage_no_pillow_no_free(self):
        """Денег меньше нужного: остаток отрицательный -
        подушке и свободным по нулю."""
        got = dashboard.envelope_split(
            Decimal("1000"),
            Decimal("800"),
            Decimal("500"),
            Decimal("10000"),
            Decimal("15000"),
        )
        self.assertEqual(got["needed"], Decimal("1300"))
        self.assertEqual(got["left"], Decimal("-300"))
        self.assertEqual(got["pillow"], Decimal("0"))
        self.assertEqual(got["free"], Decimal("0"))
        self.assertEqual(got["status"], "none")

    def test_below_minimum_all_to_pillow(self):
        """Остаток меньше минимума подушки - весь остаток идет в подушку,
        свободных нет."""
        got = dashboard.envelope_split(
            Decimal("11000"),
            Decimal("800"),
            Decimal("500"),
            Decimal("10000"),
            Decimal("15000"),
        )
        self.assertEqual(got["left"], Decimal("9700"))
        self.assertEqual(got["pillow"], Decimal("9700"))
        self.assertEqual(got["free"], Decimal("0"))
        self.assertEqual(got["status"], "not_formed")

    def test_formed_between_min_and_opt(self):
        """Между минимумом и оптимумом: весь остаток идет в подушку,
        свободных нет."""
        got = dashboard.envelope_split(
            Decimal("13300"),
            Decimal("800"),
            Decimal("500"),
            Decimal("10000"),
            Decimal("15000"),
        )
        self.assertEqual(got["left"], Decimal("12000"))
        self.assertEqual(got["pillow"], Decimal("12000"))
        self.assertEqual(got["free"], Decimal("0"))
        self.assertEqual(got["status"], "formed")

    def test_optimal_free_above_pillow(self):
        """Оптимум достигнут: подушка = оптимум, все сверх - свободно."""
        got = dashboard.envelope_split(
            Decimal("30000"),
            Decimal("800"),
            Decimal("500"),
            Decimal("10000"),
            Decimal("15000"),
        )
        self.assertEqual(got["left"], Decimal("28700"))
        self.assertEqual(got["pillow"], Decimal("15000"))
        self.assertEqual(got["free"], Decimal("13700"))
        self.assertEqual(got["status"], "optimal")


# --- Б.9: 'Что дальше' - помесячная раскладка ---
class MonthlyRolloutTest(unittest.TestCase):
    def _row(self, d, reg="0", sched="0", living="0", close="0"):
        return {
            "date": d,
            "early_income": Decimal("0"),
            "regular_income": Decimal(reg),
            "scheduled_outflows": Decimal(sched),
            "deferred_outflows": Decimal("0"),
            "living_need": Decimal(living),
            "cash_close": Decimal(close),
        }

    def test_two_months_aggregated(self):
        ws = [
            self._row("2026-11-12", reg="34800", living="100", close="34700"),
            self._row("2026-11-30", sched="-25073.27", living="100", close="9526.73"),
            self._row("2026-12-01", reg="500", living="100", close="9926.73"),
            self._row("2026-12-28", living="100", close="9826.73"),
        ]
        roll = dashboard.monthly_rollout(ws, Decimal("5000"))
        self.assertEqual(len(roll), 2)
        nov, dec = roll
        self.assertEqual(nov["income"], Decimal("34800"))
        self.assertEqual(nov["obligations"], Decimal("25073.27"))
        self.assertEqual(nov["living"], Decimal("200"))
        self.assertEqual(nov["closing"], Decimal("9526.73"))
        self.assertFalse(nov["truncated"])
        self.assertEqual(nov["over"], Decimal("4526.73"))
        self.assertEqual(dec["income"], Decimal("500"))
        self.assertTrue(dec["truncated"])
        self.assertEqual(dec["over"], Decimal("4826.73"))

    def test_over_zero_below_target(self):
        ws = [self._row("2026-11-12", close="4000")]
        roll = dashboard.monthly_rollout(ws, Decimal("5000"))
        self.assertEqual(roll[0]["over"], Decimal("0"))


class MoneyContractTest(unittest.TestCase):
    def test_money_returns_decimal_half_up(self):
        result = dashboard.money(Decimal("549142.735"))
        self.assertIsInstance(result, Decimal)
        self.assertEqual(result, Decimal("549142.74"))

    def test_fmt_thousands_by_space(self):
        self.assertEqual(
            dashboard.fmt(dashboard.money(Decimal("549142.73"))),
            "549 142.73",
        )


class DeadCodeGuardTest(unittest.TestCase):
    """Мертвый код с неограниченным циклом не возвращается (история 24.11.2026)."""

    def test_first_payment_dates_removed(self):
        src = Path(__file__).resolve().parent.parent / "src" / "dashboard.py"
        text = src.read_text(encoding="utf-8")
        self.assertNotIn("_first_payment_dates", text)


if __name__ == "__main__":
    unittest.main()
