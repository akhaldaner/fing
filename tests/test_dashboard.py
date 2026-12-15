"""Тесты Фазы А для src/dashboard.py: сценарий §17-30 (семантика Cashback §9.2)."""

import io
import sys
import unittest
from contextlib import redirect_stdout
from datetime import date
from types import SimpleNamespace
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

    def test_hg05_advice_lives_in_worst_day_line(self):
        """HG-05: причина печатается строкой худшего дня, не каталогом
        советов (условность 7.3.1, 16.12)."""
        self.assertIsNone(dashboard.blocker_advice("HG-05", date(2027, 2, 12)))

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


class ForecastOutputTest(unittest.TestCase):
    """Волна вывода прогноза (условности 7.3.1, утверждены 16.12).

    Пользовательский слой: статус, причина, шаг - связным текстом;
    долговой блок только при наличии долгов; футер без дублей.
    """

    def _model(self, **over):
        model = {
            "pil_safe": "0",
            "pil_critical": "0",
            "debt_freshness": "FRESH",
            "balance_scope": "CONFIRMED",
            "min_meaningful_prepay": "5000",
        }
        model.update(over)
        return model

    def _ctx(self, **over):
        ctx = {
            "as_of": date(2027, 1, 15),
            "start": date(2027, 1, 16),
            "available": Decimal("45070.58"),
            "h_forecast": date(2027, 1, 31),
            "horizon": SimpleNamespace(
                incomplete=False,
                h_forecast=date(2027, 1, 31),
                h_required=date(2027, 1, 31),
            ),
            "open_d": [],
            "worksheet": [{"date": "2027-01-16", "day_min": Decimal("45070.58")}],
            "worst_row": {"date": "2027-01-30"},
            "h_emergency": date(2027, 1, 30),
            "pillow_worst": Decimal("45070.58"),
            "current_floor": Decimal("45070.58"),
            "income_date": date(2027, 1, 30),
            "em_active": False,
            "caps": [],
            "sim": {"passed": True},
            "overdue_risks": [],
            "month_norms": {(2027, 1): Decimal("1532.55")},
            "cashback": Decimal("0"),
            "cashback_date": "",
            "by_date": {},
            "need_fn": lambda day: Decimal("0"),
            "next_regular": Decimal("0"),
            "debt_total": Decimal("0"),
            "target_floor": Decimal("0"),
            "queue": "",
            "passed": True,
            "has_debts": False,
        }
        ctx.update(over)
        return ctx

    def _run(self, ctx, model):
        buf = io.StringIO()
        with redirect_stdout(buf):
            dashboard.quick_dashboard(ctx, model)
        return buf.getvalue()

    def _frozen_ctx(self, **over):
        """HG-05: аварийный режим, долги есть, лимит посчитан."""
        base = {
            "pillow_worst": Decimal("-316.09"),
            "em_active": True,
            "caps": [
                {
                    "start": date(2027, 1, 16),
                    "end": date(2027, 1, 30),
                    "daily_cap_floor": 1258,
                }
            ],
            "has_debts": True,
            "next_regular": Decimal("100"),
        }
        base.update(over)
        return self._ctx(**base)

    def test_no_debts_hides_debt_block(self):
        out = self._run(self._ctx(), self._model())
        self.assertNotIn("Досрочное погашение", out)
        self.assertNotIn("Данные о долгах", out)

    def test_frozen_hg05_status_reason_action_sequence(self):
        out = self._run(self._frozen_ctx(), self._model())
        self.assertIn("Досрочное погашение долга заморожено.", out)
        self.assertIn(
            "По норме трат 1 532.55 ₽/день касса уходит в минус "
            "30.01.2027, до −316.09 ₽",
            out,
        )
        self.assertIn(
            "Чтобы выровнять баланс, соблюдайте рассчитанный лимит трат "
            "на каждый день до поступления дохода.",
            out,
        )
        # статус -> причина -> действие, именно в этом порядке
        self.assertLess(out.index("заморожено"), out.index("По норме трат"))
        self.assertLess(out.index("По норме трат"), out.index("Чтобы выровнять"))

    def test_frozen_hides_tautology_lines(self):
        out = self._run(self._frozen_ctx(), self._model())
        self.assertNotIn("Максимум для досрочного погашения", out)
        self.assertNotIn("Что мешает досрочному погашению", out)
        self.assertNotIn("Данные о долгах", out)

    def test_emergency_limit_and_total_texts(self):
        out = self._run(self._frozen_ctx(), self._model())
        self.assertIn("Не больше 1 258 ₽/день до 30.01.2027.", out)
        self.assertIn("Доступно до дохода ≈ 18 870 ₽ на 15 дней.", out)
        self.assertIn(
            "Лимит рассчитан только на повседневные траты. Обязательные "
            "платежи до дохода уже зарезервированы и будут оплачены в срок.",
            out,
        )

    def test_footer_norm_suppressed_when_in_worst_line(self):
        out = self._run(self._frozen_ctx(), self._model())
        self.assertNotIn("Норма дня с запасом", out)
        self.assertIn("Дней до конца месяца 16.", out)

    def test_footer_norm_current_month_only(self):
        ctx = self._ctx(
            month_norms={
                (2026, 12): Decimal("1400"),
                (2027, 1): Decimal("1532.55"),
            }
        )
        out = self._run(ctx, self._model())
        self.assertIn("Норма дня с запасом: 1 532.55 ₽/день.", out)
        self.assertNotIn("1 400.00", out)
        self.assertIn("Дней до конца месяца 16.", out)

    def test_bonus_line_without_date_and_not_rubles(self):
        ctx = self._ctx(cashback=Decimal("683.63"), cashback_date="2027-01-15")
        out = self._run(ctx, self._model())
        self.assertIn("Бонусный счет 683.63", out)
        self.assertNotIn("Не рубли", out)
        self.assertNotIn("на 15.01.2027", out)

    def test_prepay_available_single_line(self):
        ctx = self._ctx(
            has_debts=True,
            next_regular=Decimal("1000"),
            current_floor=Decimal("20000"),
            pillow_worst=Decimal("20000"),
        )
        out = self._run(ctx, self._model())
        self.assertIn("Для досрочного погашения долга доступно 19 000.00 ₽", out)
        self.assertNotIn("Максимум для досрочного погашения", out)

    def test_prepay_no_free_money(self):
        ctx = self._ctx(
            has_debts=True,
            current_floor=Decimal("0"),
            pillow_worst=Decimal("0"),
        )
        out = self._run(ctx, self._model())
        self.assertIn("Для досрочного погашения долга сейчас нет свободных денег.", out)

    def test_prepay_small_max_mentioned(self):
        ctx = self._ctx(
            has_debts=True,
            current_floor=Decimal("1200"),
            pillow_worst=Decimal("1200"),
        )
        out = self._run(ctx, self._model())
        self.assertIn(
            "Для досрочного погашения долга свободных денег пока недостаточно "
            "(максимум 1 200.00 ₽)",
            out,
        )

    def test_stale_debt_gate_one_line_with_step(self):
        ctx = self._ctx(has_debts=True, next_regular=Decimal("100"))
        out = self._run(ctx, self._model(debt_freshness="STALE"))
        self.assertIn(
            "Досрочное погашение долга заморожено: данные о долгах устарели. "
            "Обновите остатки командой 'обнови'.",
            out,
        )

    def test_envelope_days_word_and_shortage_no_note(self):
        ctx = self._ctx(
            available=Decimal("1000"),
            income_date=date(2027, 1, 17),
            by_date={
                "2027-01-16": [
                    {"date": "2027-01-16", "amount": "-3500", "type": "ESSENT"}
                ]
            },
            need_fn=lambda day: Decimal("600"),
        )
        out = self._run(ctx, self._model())
        self.assertIn("Деньги до дохода 17.01.2027 (2 дней)", out)
        self.assertIn("На жизнь (2 дней)", out)
        self.assertNotIn("закроет доход", out)
        self.assertRegex(out, r"  Не хватает\s+3 700\.00 ₽")


if __name__ == "__main__":
    unittest.main()
