"""Тесты Фазы А для src/dashboard.py: сценарий spec:scn-cashback-account-snapshot-info-only [семантика Cashback spec:cashback-rules]."""

import io
import sys
import unittest
from contextlib import redirect_stdout
from datetime import date
from types import SimpleNamespace
from decimal import Decimal
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]  # корень проекта (папка fing)
sys.path.insert(0, str(ROOT / "src"))  # чтобы видеть модули src/

import dashboard  # noqa: E402  (импорт ниже sys.path - норма для тестов)


def jrow(day, cashback):
    """Одна строка журнала-минимум: только поля, нужные latest_cashback."""
    return {"date": day, "cashback": cashback}


class LatestCashbackTest(unittest.TestCase):
    """spec:scn-cashback-account-snapshot-info-only: Cashback = ACCOUNT_BALANCE_SNAPSHOT.

    Пустая ячейка - 'не зафиксировано', а не ноль: она не затирает
    предыдущий снимок. Нуль - валидный снимок [банк честно показал 0].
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
        пустое ≠ ноль [spec:scn-cashback-account-snapshot-info-only: пустой не наследуется принудительно]."""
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
        """Снимков нет - справочный остаток 0 без даты [дефолт функции]."""
        self.assertEqual(
            dashboard.latest_cashback([jrow("2027-01-01", "")]),
            (Decimal("0"), ""),
        )


def crow(day, event, amount, typ):
    """Одна строка календаря-минимум для чистых функций dashboard [Б.5]."""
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
        """Событие вне окна [нет строки дня] - сверять не с чем, пропуск."""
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

    def test_overdue_mandatory_stays_in_obligations(self):
        """Просроченный живой платеж (дата раньше start_day) не исчезает
        из обязательств: деньги до дохода обязаны его покрывать."""
        by_date = {
            "2027-02-08": [crow("2027-02-08", "ЖКХ", "-3500", "ESSENT")],
            "2027-02-10": [crow("2027-02-10", "Зарплата", "90000", "INCOME")],
        }
        plan = dashboard.money_until_income(
            Decimal("20000"),
            by_date,
            lambda day: Decimal("0"),
            date(2027, 2, 10),
            date(2027, 2, 10),
        )
        self.assertEqual(plan["obligations"], Decimal("3500"))
        self.assertEqual(plan["left"], Decimal("16500"))

    def test_shortage_is_negative(self):
        """Денег меньше, чем нужно, - остаток отрицательный [не хватает].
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
        советов [условность 7.3.1, 16.12]."""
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


# --- Единый worksheet конвертной ликвидности и погашения ---
class EnvelopeForecastWorksheetTest(unittest.TestCase):
    def test_returns_base_worksheet_by_identity(self):
        ws = [
            {
                "date": "2027-01-16",
                "living_need": Decimal("100"),
                "day_min": Decimal("9000"),
            },
        ]
        ctx = {"worksheet": ws, "need_fn": lambda day: Decimal("999")}
        self.assertIs(dashboard.envelope_forecast_worksheet(ctx), ws)

    def test_fallback_worksheet_uses_need_fn(self):
        ctx = {
            "start": date(2027, 1, 16),
            "h_forecast": date(2027, 1, 18),
            "by_date": {},
            "reported": Decimal("20000"),
            "need_fn": lambda day: Decimal("250"),
        }
        rows = dashboard.envelope_forecast_worksheet(ctx)
        self.assertEqual(len(rows), 3)
        self.assertEqual([r["living_need"] for r in rows], [Decimal("250")] * 3)
        self.assertEqual(rows[-1]["cash_close"], Decimal("19250"))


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
    """Мертвый код с неограниченным циклом не возвращается [история 24.11.2026]."""

    def test_first_payment_dates_removed(self):
        src = Path(__file__).resolve().parent.parent / "src" / "dashboard.py"
        text = src.read_text(encoding="utf-8")
        self.assertNotIn("_first_payment_dates", text)


class ForecastOutputTest(unittest.TestCase):
    """Волна вывода прогноза [условности 7.3.1, утверждены 16.12].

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
            "spent_mtd": Decimal("0"),
            "total_left": Decimal("0"),
            "full_months": 3,
            "prepaid_items": [],
            "month_norm_total": Decimal("0"),
        }
        ctx.update(over)
        return ctx

    def _run(self, ctx, model):
        buf = io.StringIO()
        with redirect_stdout(buf), mock.patch("shutil.get_terminal_size",
            return_value=SimpleNamespace(columns=88),
        ):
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
        flat = " ".join(out.split())
        self.assertIn("Конверт на жизнь", out)
        self.assertIn("Не больше 1 258 ₽/день до 30.01.2027.", flat)
        self.assertNotIn("Доступно до дохода", out)
        self.assertNotIn("18 870", out)
        self.assertIn(
            "Лимит рассчитан только на повседневные траты. Обязательные "
            "платежи до дохода уже зарезервированы и будут оплачены в срок.",
            flat,
        )

    def test_footer_only_bonus_line_shown_without_norm_or_days(self):
        ctx = self._ctx(
            cashback=Decimal("683.63"),
            cashback_date="2027-01-15",
            month_norms={(2027, 1): Decimal("1532.55")},
        )
        out = self._run(ctx, self._model())
        self.assertIn("Бонусный счет 683.63", out)
        self.assertNotIn("Норма дня с запасом", out)
        self.assertNotIn("Дней до конца месяца", out)
        buf = io.StringIO()
        with redirect_stdout(buf):
            dashboard.print_footer(ctx)
        self.assertEqual(buf.getvalue(), "\nБонусный счет 683.63\n")

    def test_footer_empty_without_bonus_even_with_norms(self):
        ctx = self._ctx(
            cashback=Decimal("0"),
            cashback_date="",
            month_norms={
                (2026, 12): Decimal("1400"),
                (2027, 1): Decimal("1532.55"),
            },
        )
        out = self._run(ctx, self._model())
        self.assertNotIn("Норма дня с запасом", out)
        self.assertNotIn("Дней до конца месяца", out)
        self.assertNotIn("Бонусный счет", out)
        buf = io.StringIO()
        with redirect_stdout(buf):
            dashboard.print_footer(ctx)
        self.assertEqual(buf.getvalue(), "")
        buf_neg = io.StringIO()
        with redirect_stdout(buf_neg):
            dashboard.print_footer(
                self._ctx(pillow_worst=Decimal("-500"), cashback_date="")
            )
        self.assertEqual(buf_neg.getvalue(), "")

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
            worksheet=[{"date": "2027-01-16", "day_min": Decimal("12500.00")}],
            pillow_target=Decimal("10000.00"),
            credits=[
                {
                    "no": "1 в очереди",
                    "balance": "10000.00",
                    "rate": "0%",
                    "status": "ACTIVE",
                }
            ],
        )
        out = self._run(ctx, self._model(debt_as_of_date="2027-01-15"))
        self.assertIn(
            "Доступно для досрочного погашения долга сверх подушки безопасности: 2 500.00 ₽",
            out,
        )
        self.assertIn(
            "внести 2 500.00 ₽ [частичное погашение]",
            out,
        )
        self.assertNotIn("Максимум для досрочного погашения", out)

    def test_prepay_no_free_money(self):
        ctx = self._ctx(
            has_debts=True,
            worksheet=[{"date": "2027-01-16", "day_min": Decimal("8000.00")}],
            pillow_target=Decimal("10000.00"),
            credits=[
                {
                    "no": "1 в очереди",
                    "balance": "10000.00",
                    "rate": "0%",
                    "status": "ACTIVE",
                }
            ],
        )
        out = self._run(ctx, self._model())
        self.assertIn("Досрочное погашение откладывается", out)
        self.assertIn("Не хватает 2 000.00 ₽", out)
        self.assertNotIn("План внесения по очереди", out)
        self.assertNotIn("Доступно для досрочного погашения долга сверх", out)

    def test_prepay_small_counter_no_threshold(self):
        ctx = self._ctx(
            has_debts=True,
            worksheet=[{"date": "2027-01-16", "day_min": Decimal("11200.00")}],
            pillow_target=Decimal("10000.00"),
            credits=[
                {
                    "no": "1 в очереди",
                    "balance": "10000.00",
                    "rate": "0%",
                    "status": "ACTIVE",
                }
            ],
        )
        out = self._run(ctx, self._model())
        self.assertIn(
            "Доступно для досрочного погашения долга сверх подушки безопасности: 1 200.00 ₽",
            out,
        )
        self.assertNotIn("осмысленного платежа", out)

    def test_stale_debt_gate_message_with_step(self):
        ctx = self._ctx(has_debts=True, next_regular=Decimal("100"))
        out = self._run(ctx, self._model(debt_freshness="STALE"))
        self.assertIn(
            "Досрочное погашение долга заморожено: данные о долгах устарели. "
            "Обновите остатки командой 'обнови'.",
            " ".join(out.split()),
        )

    def test_envelope_shortage_new_labels_and_no_zero_sum(self):
        monthly = {
            "opening_budget": Decimal("5000"),
            "life_spent": Decimal("1000"),
            "remaining": Decimal("4000"),
            "obligations": Decimal("3500"),
            "available": Decimal("0"),
            "shortfall": Decimal("8500"),
            "source": "envelope",
        }
        ctx = self._ctx(available=Decimal("1000"), monthly=monthly)
        out = self._run(ctx, self._model())
        flat = " ".join(out.split())
        self.assertIn("Конверт на жизнь [январь 2027]", out)
        self.assertIn("Месячный бюджет на жизнь по статистике", out)
        self.assertIn("Остаток конверта жизни", out)
        self.assertIn("Месячный план обязательных платежей", out)
        self.assertIn("Остаток обязательств к оплате", out)
        self.assertIn("Подушка безопасности [не сформирована]", out)
        self.assertNotIn("Начальный бюджет жизни", out)
        self.assertNotIn("Остаток к оплате обязательств", out)
        self.assertNotRegex(out, r"(?<!\d)0\.00 ₽")
        self.assertIn("8 500.00 ₽", flat)
        self.assertIn("меню Календарь -> Просмотр", flat)
        self.assertNotIn("Доступно для дополнительных расходов", out)
        self.assertNotIn("Резерв на обычные расходы", out)


class ReportOutputTest(unittest.TestCase):
    """Доклад [full_report]: секция 'Бюджет', итоги месяца, проблемы.

    Весы первой строкой; предупреждения - только при перерасходе; сигнал
    о норме вне бюджета - при положительном остатке и полном календаре;
    'Итог месяца' без промежуточных агрегатов; пустые проблемы скрыты."""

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
            "worksheet": [self._wrow(date(2027, 1, 16), close="45070.58")],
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
            "month_norm_total": Decimal("46577.44"),
            "cashback": Decimal("0"),
            "cashback_date": "",
            "by_date": {},
            "need_fn": lambda day: Decimal("0"),
            "next_regular": Decimal("0"),
            "debt_total": Decimal("0"),
            "target_floor": Decimal("0"),
            "pillow_target": Decimal("0"),
            "queue": "",
            "passed": True,
            "has_debts": False,
            "spent_mtd": Decimal("0"),
            "total_left": Decimal("0"),
            "full_months": 3,
            "prepaid_items": [],
        }
        ctx.update(over)
        return ctx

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

    def _run(self, ctx, model, problems=None):
        buf = io.StringIO()
        with redirect_stdout(buf), mock.patch("shutil.get_terminal_size",
            return_value=SimpleNamespace(columns=88),
        ):
            dashboard.full_report(ctx, model, problems)
        return buf.getvalue()

    def _wrow(self, d, early="0", reg="0", sched="0", deff="0", living="0", close="0"):
        return {
            "date": d.isoformat(),
            "early_income": Decimal(early),
            "regular_income": Decimal(reg),
            "scheduled_outflows": Decimal(sched),
            "deferred_outflows": Decimal(deff),
            "living_need": Decimal(living),
            "cash_close": Decimal(close),
        }

    def _budget_ctx(self, **over):
        base = {
            "as_of": date(2026, 12, 15),
            "month_norms": {(2026, 12): Decimal("1532.55")},
            "month_norm_total": Decimal("46577.44"),
            "spent_mtd": Decimal("13784.99"),
            "total_left": Decimal("32792.45"),
            "worksheet": [self._wrow(date(2026, 12, 15), close="50000.00")],
        }
        base.update(over)
        return self._ctx(**base)

    def test_full_report_has_no_month_forecast_section(self):
        out = self._run(self._budget_ctx(), self._model())
        self.assertIn("=== Доклад на", out)
        self.assertIn("Конверт на жизнь [", out)
        self.assertNotIn("Прогноз по месяцам", out)
        self.assertNotIn("Сверх подушки на конец месяца", out)
        self.assertNotIn("Итог декабря", out)
        self.assertNotIn("Останется на счете:", out)
        self.assertNotIn("Бюджет в этом месяце", out)
        self.assertNotIn("Израсходовано", out)
        self.assertNotIn("Норма потребления", out)
        self.assertNotIn("До цели не хватает", out)
        self.assertNotIn("=== Итог месяца ===", out)

    def test_full_report_hides_norm_pace_and_month_rollout(self):
        ctx = self._budget_ctx(spent_mtd=Decimal("33000"))
        out = self._run(ctx, self._model())
        self.assertNotIn("Израсходовано 71% нормы", out)
        self.assertNotIn("Внимание: если так пойдет дальше", out)
        self.assertNotIn("Прогноз по месяцам", out)
        self.assertNotIn("Сверх подушки", out)
        self.assertIn("Конверт на жизнь [", out)

    def test_full_report_order_monthly_then_problems_without_months(self):
        problems = [{
            "ID": "P-SYN",
            "Severity": "HIGH",
            "Event": "проверка порядка блоков",
            "Action": "сверить вывод",
        }]
        out = self._run(self._budget_ctx(), self._model(), problems=problems)
        self.assertIn("P-SYN: проверка порядка блоков - сверить вывод", out)
        self.assertLess(out.index("Конверт на жизнь ["), out.index("=== Проблемы ==="))
        self.assertNotIn("Прогноз по месяцам", out)
        self.assertNotIn("Итог декабря", out)

    def test_full_report_output_independent_of_worksheet_rows(self):
        ws_short = [self._wrow(date(2026, 12, 15), close="45070.58")]
        ws_long = [
            self._wrow(date(2026, 12, 15), living="22128.73", close="45070.58"),
            self._wrow(date(2026, 12, 31), close="33210.58"),
            self._wrow(date(2027, 1, 31), close="90000.00"),
        ]
        out_a = self._run(self._budget_ctx(worksheet=ws_short), self._model())
        out_b = self._run(self._budget_ctx(worksheet=ws_long), self._model())
        self.assertEqual(out_a, out_b)
        self.assertNotIn("Останется на счете:", out_b)
        self.assertNotIn("33 210.58", out_b)

    def test_full_report_never_prints_month_pillow_gap_advice(self):
        ws = [self._wrow(date(2026, 12, 15), close="10000")]
        ctx = self._budget_ctx(
            worksheet=ws,
            target_floor=Decimal("48361.99"),
            pillow_target=Decimal("48361.99"),
        )
        out = self._run(ctx, self._model())
        self.assertNotIn("До цели не хватает 38 361.99 ₽", out)
        self.assertNotIn("Даже без трат на жизнь подушка не сформируется", out)
        self.assertNotIn("не выше ≈", out)
        self.assertNotIn("Целевая подушка безопасности:", out)

    def test_full_report_with_empty_worksheet_keeps_single_envelope_block(self):
        ctx = self._budget_ctx(worksheet=[], pillow_target=Decimal("48361.99"))
        out = self._run(ctx, self._model())
        self.assertEqual(out.count("Конверт на жизнь ["), 1)
        self.assertIn("=== Доклад на 15.12.2026 ===", out)
        self.assertNotIn("Итог января", out)
        self.assertNotIn("Прогноз по месяцам", out)

    def test_pillow_gap_skipped_when_horizon_incomplete(self):
        ws = [self._wrow(date(2026, 12, 15), close="10000")]
        ctx = self._budget_ctx(
            worksheet=ws,
            target_floor=Decimal("48361.99"),
            pillow_target=Decimal("48361.99"),
            horizon=SimpleNamespace(
                incomplete=True,
                h_forecast=date(2026, 12, 15),
                h_required=date(2027, 1, 31),
            ),
        )
        out = self._run(ctx, self._model())
        self.assertNotIn("До цели не хватает", out)

    def test_full_report_has_no_month_result_headers(self):
        ws = [
            self._wrow(
                date(2026, 12, 15),
                reg="36457",
                sched="-26188.27",
                living="500",
                close="45070.58",
            ),
            self._wrow(date(2026, 12, 31), close="33210.58"),
            self._wrow(date(2027, 1, 15), close="53167.26"),
        ]
        out = self._run(self._budget_ctx(worksheet=ws), self._model())
        self.assertEqual(out.count("Конверт на жизнь ["), 1)
        self.assertNotIn("=== Итог месяца ===", out)
        self.assertNotIn("Итог декабря", out)
        self.assertNotIn("Итог января", out)
        self.assertNotIn("Останется на счете:", out)
        self.assertNotIn("Сверх подушки на конец месяца", out)
        self.assertNotIn("Доходы:", out)
        self.assertNotIn("Обязательные платежи:", out)

    def test_problems_hidden_when_empty_and_shown_with_content(self):
        out = self._run(self._budget_ctx(), self._model(), problems=None)
        self.assertNotIn("=== Проблемы ===", out)
        problems = [
            {
                "ID": "P-1",
                "Severity": "HIGH",
                "Event": "просрочен платеж",
                "Action": "оплатить",
            }
        ]
        out = self._run(self._budget_ctx(), self._model(), problems=problems)
        self.assertIn("=== Проблемы ===", out)
        self.assertIn("P-1: просрочен платеж - оплатить", out)

    def test_prepaid_norm_line_not_shown_in_report(self):
        item = {
            "kind": "STOCK",
            "amount": Decimal("9300"),
            "period": Decimal("31"),
            "cover_start": date(2026, 12, 16),
            "cover_end": date(2027, 1, 15),
        }
        ctx = self._budget_ctx(start=date(2026, 12, 16), prepaid_items=[item])
        out = self._run(ctx, self._model())
        self.assertNotIn("из них оплачено впрок", out)
        self.assertNotIn("Осталось: 32 792", out)
        self.assertNotIn("На жизнь до конца месяца", out)

    def test_emergency_limit_not_duplicated_without_budget(self):
        out = self._run(self._frozen_ctx(), self._model())
        self.assertIn("Не больше 1 258 ₽/день до 30.01.2027.", out)
        self.assertNotIn("Действует лимит трат", out)
        self.assertNotIn("Бюджет в этом месяце", out)


    def test_full_report_hides_month_surplus_even_above_target(self):
        ws = [
            self._wrow(date(2026, 12, 15), close="100000.00"),
            self._wrow(date(2026, 12, 31), close="90076.43"),
            self._wrow(date(2027, 1, 31), close="104510.79"),
        ]
        ctx = self._budget_ctx(worksheet=ws, pillow_target=Decimal("62598.79"))
        out = self._run(ctx, self._model())
        self.assertNotIn("Сверх подушки на конец месяца", out)
        self.assertNotIn("27 477.64", out)
        self.assertNotIn("41 912.00", out)
        self.assertNotIn("Целевая подушка безопасности:", out)

    def test_envelope_surplus_matches_counter_and_old_left_row_hidden(self):
        rows_ws = [
            {
                "date": "2026-12-25",
                "day_min": Decimal("80000.00"),
                "cash_close": Decimal("80000.00"),
                "early_income": Decimal("0"),
                "regular_income": Decimal("0"),
                "scheduled_outflows": Decimal("0"),
                "deferred_outflows": Decimal("0"),
                "living_need": Decimal("0"),
            }
        ]
        protected = {
            "start_day": date(2026, 12, 24),
            "end_day": date(2026, 12, 31),
            "today_need_left": Decimal("0"),
            "living": Decimal("0"),
            "obligations": Decimal("0"),
            "minimum": Decimal("80000"),
            "minimum_date": date(2026, 12, 25),
            "available": Decimal("30000"),
            "pillow_risk": Decimal("0"),
        }
        ctx = self._ctx(
            available=Decimal("100000.00"),
            as_of=date(2026, 12, 24),
            start=date(2026, 12, 25),
            income_date=date(2026, 12, 31),
            by_date={},
            need_fn=lambda day: Decimal("0"),
            worksheet=rows_ws,
            pillow_target=Decimal("50000.00"),
            protected=protected,
            monthly={
                "opening_budget": Decimal("20000"),
                "life_spent": Decimal("20000"),
                "remaining": Decimal("0"),
                "obligations": Decimal("0"),
                "available": Decimal("30000"),
                "shortfall": Decimal("0"),
                "source": "envelope",
            },
        )
        out = self._run(ctx, self._model())
        self.assertRegex(out, r"Доступно для дополнительных расходов +30 000\.00 ₽")
        self.assertIn("израсходован", " ".join(out.split()))
        self.assertNotIn("Остаток конверта жизни", out)
        self.assertNotIn("Сверх конвертов и подушки", out)
        self.assertNotIn("На жизнь по норме", out)


class PrepaySmallCounterTest(unittest.TestCase):
    """Долговой блок: малый положительный счетчик выводится без порога мелочи."""

    def test_small_positive_counter_printed(self):
        out = io.StringIO()
        ctx = {
            "has_debts": True,
            "as_of": date(2026, 12, 24),
            "worksheet": [{"date": "2026-12-24", "day_min": Decimal("11200.00")}],
            "pillow_target": Decimal("10000.00"),
            "credits": [
                {
                    "no": "1 в очереди",
                    "balance": "10000.00",
                    "rate": "0%",
                    "status": "ACTIVE",
                }
            ],
        }
        model = {"debt_as_of_date": "2026-12-24"}
        with redirect_stdout(out):
            dashboard.print_debt_block(ctx, model, None, width=88)
        text = out.getvalue()
        self.assertIn(
            "Доступно для досрочного погашения долга сверх подушки безопасности: 1 200.00 ₽",
            text,
        )
        self.assertNotIn("осмысленного платежа", text)


if __name__ == "__main__":
    unittest.main()
