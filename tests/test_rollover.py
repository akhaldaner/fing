"""Тесты Фазы В для src/rollover.py: факт месяца spec:l-fact-month, spec:provisional-periods, spec:scn-stock-cross-month-day-amortization, spec:scn-provisional-stock-default-period-fact, spec:scn-provisional-stock-explicit-period-fact,
цепочки смены периода [spec:error-corrections], пустой вход, оценочный RARE с периодом."""

import sys
import unittest
from datetime import date
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]  # корень проекта (папка fing)
sys.path.insert(0, str(ROOT / "src"))  # чтобы видеть модули src/

import convert_user  # noqa: E402
import rollover  # noqa: E402

ZERO = Decimal("0")

# Минимальная модель-минимум: нормы и алиасы, как в test_consumption.py.
MODEL = {
    "l_norm_food": "3000",
    "l_norm_household": "1500",
    "l_norm_health": "0",
    "l_norm_care": "0",
    "food_aliases": ["synfood"],
    "household_aliases": ["synhouse"],
    "health_aliases": ["synhealth"],
    "care_aliases": ["syncare"],
    "rare_service_categories": ["syndoctor"],
}

HEADER = (
    "ID",
    "Date",
    "Sign",
    "Type",
    "Category",
    "EffCategory",
    "Amount",
    "Period",
    "Start",
    "Balance",
    "Cashback",
    "Ref",
    "Comment",
)


def jline(
    id_="SYN-001",
    day="2027-01-10",
    sign="-",
    type_="REG",
    category="synfood",
    eff="Еда",
    amount="100.00",
    period="",
    start="",
    balance="1000.00",
    cashback="-",
    ref="-",
    comment="",
):
    """Строка журнала в настоящем формате user_data.md [13 ячеек]."""
    cells = (
        id_,
        day,
        sign,
        type_,
        category,
        eff,
        amount,
        period,
        start,
        balance,
        cashback,
        ref,
        comment,
    )
    return "| " + " | ".join(cells) + " |"


def parse_journal(lines):
    """Прогнать строки через настоящий парсер: формат - часть теста."""
    text = (
        "\n## 1. Журнал\n\n| "
        + " | ".join(HEADER)
        + " |\n"
        + "|"
        + "---|" * len(HEADER)
        + "\n"
        + "\n".join(lines)
        + "\n"
    )
    journal, _cal, _cred, _params, _rf, _open_d = convert_user.parse_user_data(text)
    return journal


class FormatGuardTest(unittest.TestCase):
    """Страж формата: конструктор строк зеркалит парсер [13 ячеек]."""

    def test_roundtrip_through_parser(self):
        journal = parse_journal(
            [
                jline(
                    id_="SYN-100",
                    day="2027-01-05",
                    amount="250.50",
                    comment="тестовая строка",
                ),
                jline(
                    id_="SYN-101",
                    day="2027-01-06",
                    type_="STOCK",
                    category="synhouse",
                    eff="Хозяйство",
                    amount="3000.00",
                    period="30d",
                    start="2027-01-06",
                    comment="закупка",
                ),
            ]
        )
        self.assertEqual(len(journal), 2)
        first = journal[0]
        self.assertEqual(first["id"], "SYN-100")
        self.assertEqual(first["type"], "REG")
        self.assertEqual(first["amount"], "250.50")
        self.assertEqual(first["ref"], "")  # '-' -> пусто по контракту парсера
        self.assertEqual(first["comment"], "тестовая строка")
        self.assertEqual(journal[1]["period"], "30d")

    def test_cell_count_mismatch_fails(self):
        """Строка с 12 ячейками отвергается парсером [контракт spec:journal-columns]."""
        bad = (
            "| SYN-1 | 2027-01-01 | - | REG | synfood | Еда | 100.00 "
            "| | | 1000.00 | - | - |"
        )
        with self.assertRaises(SystemExit):
            parse_journal([bad])


class RegFactTest(unittest.TestCase):
    """spec:l-fact-month: REG месяца входят в факт, чужие типы - нет."""

    def test_reg_sum_and_type_filter(self):
        journal = parse_journal(
            [
                jline(id_="SYN-1", day="2027-01-10", amount="100.00"),
                jline(id_="SYN-2", day="2027-01-20", amount="250.00"),
                jline(id_="SYN-3", day="2027-02-01", amount="999.00"),
                jline(
                    id_="SYN-4",
                    day="2027-01-15",
                    type_="ESSENT",
                    category="synzhkh",
                    eff="—",
                    amount="700.00",
                ),
                jline(
                    id_="SYN-5",
                    day="2027-01-16",
                    type_="ONEOFF",
                    category="synraz",
                    eff="—",
                    amount="800.00",
                ),
                jline(
                    id_="SYN-6",
                    day="2027-01-17",
                    type_="DEBT",
                    category="syncredit",
                    eff="—",
                    amount="900.00",
                ),
            ]
        )
        facts, marks = rollover.month_fact(journal, MODEL, 2027, 1)
        self.assertEqual(facts["COMP_FOOD"], Decimal("350.00"))
        self.assertEqual(sum(facts.values(), ZERO), Decimal("350.00"))
        self.assertEqual(marks, [])

    def test_correction_nettos_in_fact(self):
        """spec:error-corrections, spec:scn-correction-reverse-new-net-and-ref: отмена [Sign '+'] гасит исходную строку в факте."""
        journal = parse_journal(
            [
                jline(id_="SYN-1", day="2027-01-10", amount="100.00"),
                jline(
                    id_="SYN-2",
                    day="2027-01-10",
                    sign="+",
                    amount="100.00",
                    ref="SYN-1",
                    comment="отмена ошибочной записи",
                ),
                jline(
                    id_="SYN-3",
                    day="2027-01-10",
                    amount="40.00",
                    comment="корректная запись",
                ),
            ]
        )
        facts, _marks = rollover.month_fact(journal, MODEL, 2027, 1)
        self.assertEqual(facts["COMP_FOOD"], Decimal("40.00"))


class StockOverlapTest(unittest.TestCase):
    """spec:scn-stock-cross-month-day-amortization: STOCK через границу месяцев делится по фактическим дням."""

    def setUp(self):
        self.journal = parse_journal(
            [
                jline(
                    id_="SYN-1",
                    day="2027-01-12",
                    type_="STOCK",
                    category="synhouse",
                    eff="Хозяйство",
                    amount="6200.00",
                    period="31d",
                    start="2027-01-12",
                    comment="закупка",
                ),
            ]
        )

    def test_january_and_february_shares(self):
        """Покрытие 12.01–11.02: январю 20 дней, февралю 11."""
        jan, _ = rollover.month_fact(self.journal, MODEL, 2027, 1)
        feb, _ = rollover.month_fact(self.journal, MODEL, 2027, 2)
        self.assertEqual(jan["COMP_HOUSEHOLD"], Decimal("6200.00") * 20 / 31)
        self.assertEqual(feb["COMP_HOUSEHOLD"], Decimal("6200.00") * 11 / 31)


class RareFactTest(unittest.TestCase):
    """spec:l-fact-month, spec:prepaid-coverage: RARE тянется помесячно, целиком по месяцам покрытия."""

    def test_three_month_rare(self):
        journal = parse_journal(
            [
                jline(
                    id_="SYN-1",
                    day="2027-01-20",
                    type_="RARE",
                    category="synhealth",
                    eff="Здоровье",
                    amount="3000.00",
                    period="3m",
                    comment="расходник",
                ),
            ]
        )
        jan, _ = rollover.month_fact(journal, MODEL, 2027, 1)
        feb, _ = rollover.month_fact(journal, MODEL, 2027, 2)
        apr, _ = rollover.month_fact(journal, MODEL, 2027, 4)
        self.assertEqual(jan["COMP_HEALTH"], Decimal("1000.00"))
        self.assertEqual(feb["COMP_HEALTH"], Decimal("1000.00"))
        self.assertEqual(apr["COMP_HEALTH"], ZERO)

    def test_rare_service_enters_fact_at_purchase_month(self):
        """spec:rare-service-rule, D-066 (RARE-service в L_fact): услуга потреблена в день оплаты - вся сумма
        в факте месяца покупки, в следующих месяцах 0."""
        journal = parse_journal(
            [
                jline(
                    id_="SYN-1",
                    day="2027-01-15",
                    type_="RARE",
                    category="syndoctor",
                    eff="Здоровье",
                    amount="2000.00",
                    period="3m",
                    comment="прием",
                ),
            ]
        )
        jan, _ = rollover.month_fact(journal, MODEL, 2027, 1)
        feb, _ = rollover.month_fact(journal, MODEL, 2027, 2)
        self.assertEqual(jan["COMP_HEALTH"], Decimal("2000.00"))
        self.assertEqual(feb["COMP_HEALTH"], ZERO)


class ProvisionalFactTest(unittest.TestCase):
    """spec:scn-provisional-stock-default-period-fact, spec:scn-provisional-stock-explicit-period-fact: provisional входит в L_fact с указанным или дефолтным
    периодом и пометкой low-confidence [spec:provisional-periods]."""

    def test_provisional_stock_without_period_uses_default(self):
        """Еда без периода: дефолт 21 день. 2100 ₽ с 01.01: таяние
        100 ₽/день, январю ровно 21 день покрытия."""
        journal = parse_journal(
            [
                jline(
                    id_="SYN-1",
                    day="2027-01-01",
                    type_="STOCK",
                    category="synfood",
                    eff="Еда",
                    amount="2100.00",
                    period="",
                    start="2027-01-01",
                    comment="закупка [provisional-period]",
                ),
            ]
        )
        facts, marks = rollover.month_fact(journal, MODEL, 2027, 1)
        self.assertEqual(facts["COMP_FOOD"], Decimal("2100.00"))
        self.assertEqual(marks, ["COMP_FOOD"])

    def test_provisional_stock_with_period_uses_it(self):
        """spec:scn-provisional-stock-explicit-period-fact: указанный период побеждает дефолт.
        2100 ₽ на 20 дней с 15.01: покрытие 15.01–03.02, январю 17 дней.
        Дефолт 21 день дал бы 2100 × 17 / 21 - тест их различает."""
        journal = parse_journal(
            [
                jline(
                    id_="SYN-1",
                    day="2027-01-15",
                    type_="STOCK",
                    category="synfood",
                    eff="Еда",
                    amount="2100.00",
                    period="20d",
                    start="2027-01-15",
                    comment="закупка [provisional-period]",
                ),
            ]
        )
        facts, marks = rollover.month_fact(journal, MODEL, 2027, 1)
        self.assertEqual(facts["COMP_FOOD"], Decimal("2100.00") * 17 / 20)
        self.assertEqual(marks, ["COMP_FOOD"])

    def test_provisional_rare_without_period_one_month(self):
        """RARE provisional без периода: 1 месяц - вся сумма в месяце
        даты, в следующем месяце 0."""
        journal = parse_journal(
            [
                jline(
                    id_="SYN-1",
                    day="2027-01-20",
                    type_="RARE",
                    category="syncare",
                    eff="Уход",
                    amount="1500.00",
                    period="",
                    comment="расходник [provisional-period]",
                ),
            ]
        )
        jan, marks_jan = rollover.month_fact(journal, MODEL, 2027, 1)
        feb, marks_feb = rollover.month_fact(journal, MODEL, 2027, 2)
        self.assertEqual(jan["COMP_CARE"], Decimal("1500.00"))
        self.assertEqual(marks_jan, ["COMP_CARE"])
        self.assertEqual(feb["COMP_CARE"], ZERO)
        self.assertEqual(marks_feb, [])


class ReclassFactTest(unittest.TestCase):
    """spec:scn-reclass-by-id-keeps-bank-moves-category: RECLASS переносит факт в другой компонент."""

    def test_reclass_moves_stock_fact(self):
        journal = parse_journal(
            [
                jline(
                    id_="SYN-1",
                    day="2027-01-01",
                    type_="STOCK",
                    category="synfood",
                    eff="Еда",
                    amount="3100.00",
                    period="31d",
                    start="2027-01-01",
                    comment="закупка",
                ),
                jline(
                    id_="SYN-R1",
                    day="2027-01-02",
                    sign="",
                    type_="RECLASS",
                    category="synfood→synhouse",
                    eff="Хозяйство",
                    amount="0.00",
                    ref="SYN-1",
                    comment="переклассификация",
                ),
            ]
        )
        facts, _marks = rollover.month_fact(journal, MODEL, 2027, 1)
        self.assertEqual(facts["COMP_FOOD"], ZERO)
        self.assertEqual(facts["COMP_HOUSEHOLD"], Decimal("3100.00"))


class CorrectionChangesPeriodTest(unittest.TestCase):
    """Единственная дорога ошибки до нормы: отмена + новая строка с
    другим периодом. Из расчета исключены обе - исходная [цель отмены]
    и сама отмена [spec:error-corrections]: тянет только новая строка 1500/60d.
    Без исключения отмен январь дал бы 3775; исключение только
    отменяющей строки - 2275; верно - 775."""

    def setUp(self):
        self.journal = parse_journal(
            [
                jline(
                    id_="SYN-1",
                    day="2027-01-01",
                    type_="STOCK",
                    category="synhouse",
                    eff="Хозяйство",
                    amount="1500.00",
                    period="30d",
                    start="2027-01-01",
                    comment="закупка",
                ),
                jline(
                    id_="SYN-2",
                    day="2027-01-05",
                    sign="+",
                    type_="STOCK",
                    category="synhouse",
                    eff="Хозяйство",
                    amount="1500.00",
                    period="30d",
                    start="2027-01-01",
                    ref="SYN-1",
                    comment="отмена: неверный период",
                ),
                jline(
                    id_="SYN-3",
                    day="2027-01-05",
                    type_="STOCK",
                    category="synhouse",
                    eff="Хозяйство",
                    amount="1500.00",
                    period="60d",
                    start="2027-01-01",
                    comment="корректная запись",
                ),
            ]
        )

    def test_january_gets_new_row_only(self):
        jan, marks = rollover.month_fact(self.journal, MODEL, 2027, 1)
        self.assertEqual(jan["COMP_HOUSEHOLD"], Decimal("775.00"))
        self.assertEqual(marks, [])

    def test_february_and_march_shares(self):
        feb, _ = rollover.month_fact(self.journal, MODEL, 2027, 2)
        mar, _ = rollover.month_fact(self.journal, MODEL, 2027, 3)
        self.assertEqual(feb["COMP_HOUSEHOLD"], Decimal("700.00"))
        self.assertEqual(mar["COMP_HOUSEHOLD"], Decimal("25.00"))


class EmptyJournalTest(unittest.TestCase):
    """Пустой вход - норма поведения: нули по всем корзинам, пометок нет.
    Гарантия из аудита стыков: пустые данные не роняют расчет."""

    def test_empty_journal_zeros(self):
        facts, marks = rollover.month_fact([], MODEL, 2027, 1)
        self.assertEqual(
            facts,
            {
                "COMP_FOOD": ZERO,
                "COMP_HOUSEHOLD": ZERO,
                "COMP_HEALTH": ZERO,
                "COMP_CARE": ZERO,
            },
        )
        self.assertEqual(marks, [])


class ProvisionalRareWithPeriodTest(unittest.TestCase):
    """Третья комбинация: оценочный RARE с указанным периодом -
    тянется помесячно [по 1/3 в месяц], пометка стоит каждый месяц."""

    def test_provisional_rare_with_period(self):
        journal = parse_journal(
            [
                jline(
                    id_="SYN-1",
                    day="2027-01-20",
                    type_="RARE",
                    category="syncare",
                    eff="Уход",
                    amount="1500.00",
                    period="3m",
                    comment="расходник [provisional-period]",
                ),
            ]
        )
        jan, marks_jan = rollover.month_fact(journal, MODEL, 2027, 1)
        feb, marks_feb = rollover.month_fact(journal, MODEL, 2027, 2)
        mar, marks_mar = rollover.month_fact(journal, MODEL, 2027, 3)
        self.assertEqual(jan["COMP_CARE"], Decimal("500.00"))
        self.assertEqual(feb["COMP_CARE"], Decimal("500.00"))
        self.assertEqual(mar["COMP_CARE"], Decimal("500.00"))
        self.assertEqual(marks_jan, ["COMP_CARE"])
        self.assertEqual(marks_feb, ["COMP_CARE"])
        self.assertEqual(marks_mar, ["COMP_CARE"])

    def test_provisional_rare_service_300_0_0(self):
        journal = parse_journal(
            [
                jline(
                    id_="SYN-1",
                    day="2027-01-15",
                    type_="RARE",
                    category="syndoctor",
                    eff="Здоровье",
                    amount="300.00",
                    period="3m",
                    comment="прием [provisional-period]",
                ),
            ]
        )
        jan, _marks_jan = rollover.month_fact(journal, MODEL, 2027, 1)
        feb, _marks_feb = rollover.month_fact(journal, MODEL, 2027, 2)
        mar, _marks_mar = rollover.month_fact(journal, MODEL, 2027, 3)
        got = (
            jan["COMP_HEALTH"],
            feb["COMP_HEALTH"],
            mar["COMP_HEALTH"],
        )
        self.assertEqual(got, (Decimal("300.00"), ZERO, ZERO))


class ClosePlanDeltaTest(unittest.TestCase):
    """spec:monthly-rollover: первая дельта очереди от нормы MODEL до закрытия."""

    def test_first_delta_uses_stored_norm(self):
        """Старая норма 1000, факты 100/200/300, текущий факт 500.
        Пересчитанная норма 200 дала бы -300; по spec:monthly-rollover первая дельта
        должна быть 1000 - 500 = 500."""
        model = dict(MODEL)
        model["l_norm_food"] = "1000"
        model["lnorm_completed_full_months"] = "2027-01,2027-02,2027-03"
        journal = parse_journal(
            [
                jline(
                    id_="SYN-JAN",
                    day="2027-01-31",
                    amount="100.00",
                    balance="900.00",
                ),
                jline(
                    id_="SYN-FEB",
                    day="2027-02-28",
                    amount="200.00",
                    balance="700.00",
                ),
                jline(
                    id_="SYN-MAR",
                    day="2027-03-31",
                    amount="300.00",
                    balance="400.00",
                ),
                jline(
                    id_="SYN-APR",
                    day="2027-04-30",
                    amount="500.00",
                    balance="0.00",
                ),
            ]
        )
        plan = rollover.close_plan(journal, [], model, date(2027, 5, 2))
        self.assertEqual(plan.stop, [])
        self.assertEqual(len(plan.closures), 1)
        closure = plan.closures[0]
        self.assertEqual(closure.ym, "2027-04")
        self.assertEqual(closure.delta["COMP_FOOD"], Decimal("500.00"))


class ClosePlanGarbageMonthsTest(unittest.TestCase):
    """Мусор в списке полных месяцев останавливает закрытие."""

    def test_invalid_completed_month_refuses(self):
        """spec:lnorm-full-month: LnormCompletedFullMonths - авторитетный список; мусорную
        ячейку нельзя молча удалять вместе с записью."""
        model = dict(MODEL)
        model["lnorm_completed_full_months"] = "2026-11,NOT-A-MONTH,2026-12"
        journal = parse_journal(
            [
                jline(
                    id_="SYN-JAN-END",
                    day="2027-01-31",
                    amount="50.00",
                    balance="950.00",
                )
            ]
        )
        plan = rollover.close_plan(journal, [], model, date(2027, 2, 2))
        self.assertEqual(plan.closures, [])
        self.assertTrue(plan.stop)
        self.assertIn("NOT-A-MONTH", " ".join(plan.stop))


class ClosePlanDeviationTest(unittest.TestCase):
    """Отклонения каждого закрытого месяца сохраняются в плане."""

    def test_first_closure_keeps_warning_after_second_closure(self):
        """Норма еды 100; январь 200 дал предупреждение, февраль 100 - нет.
        После февраля итоговая калибровка по еде чистая, но январское
        предупреждение не должно исчезать из январского закрытия."""
        model = dict(MODEL)
        model["l_norm_food"] = "100"
        model["l_norm_household"] = "0"
        model["l_norm_health"] = "0"
        model["l_norm_care"] = "0"
        journal = parse_journal(
            [
                jline(
                    id_="SYN-JAN",
                    day="2027-01-31",
                    amount="200.00",
                    balance="800.00",
                ),
                jline(
                    id_="SYN-FEB",
                    day="2027-02-28",
                    amount="100.00",
                    balance="700.00",
                ),
            ]
        )
        plan = rollover.close_plan(journal, [], model, date(2027, 3, 2))
        self.assertEqual(plan.stop, [])
        self.assertEqual(
            [closure.ym for closure in plan.closures],
            ["2027-01", "2027-02"],
        )
        self.assertEqual(plan.calibration.warnings, [])
        self.assertIn("deviations", plan.closures[0]._fields)
        january_deviations = [
            (dev.month, dev.component, dev.fact, dev.norm)
            for dev in plan.closures[0].deviations
        ]
        self.assertEqual(
            january_deviations,
            [("2027-01", "COMP_FOOD", Decimal("200.00"), Decimal("100.00"))],
        )
        self.assertEqual(plan.closures[1].deviations, [])


class ClosePlanProvisionalMarksTest(unittest.TestCase):
    """D-065 (provisional входит в L_fact): план сохраняет пометки компонентов."""

    def test_calibrated_closure_keeps_provisional_marks(self):
        """Общий статус calibrated не отменяет low-confidence компонента."""
        model = dict(MODEL)
        model["lnorm_completed_full_months"] = "2027-01,2027-02,2027-03"
        journal = parse_journal(
            [
                jline(
                    id_="SYN-JAN",
                    day="2027-01-31",
                    amount="100.00",
                    balance="2900.00",
                ),
                jline(
                    id_="SYN-FEB",
                    day="2027-02-28",
                    amount="100.00",
                    balance="2800.00",
                ),
                jline(
                    id_="SYN-MAR",
                    day="2027-03-31",
                    amount="100.00",
                    balance="2700.00",
                ),
                jline(
                    id_="SYN-PROVISIONAL",
                    day="2027-04-01",
                    type_="STOCK",
                    category="synfood",
                    eff="Еда",
                    amount="3000.00",
                    period="30d",
                    start="2027-04-01",
                    comment="закупка [provisional-period]",
                ),
                jline(
                    id_="SYN-APR-END",
                    day="2027-04-30",
                    amount="0.00",
                    balance="900.00",
                ),
            ]
        )

        plan = rollover.close_plan(journal, [], model, date(2027, 5, 2))

        self.assertEqual(plan.stop, [])
        self.assertEqual(len(plan.closures), 1)
        closure = plan.closures[0]
        self.assertEqual(closure.ym, "2027-04")
        self.assertEqual(closure.status, "calibrated")
        self.assertEqual(closure.marks, ["COMP_FOOD"])


class MonthCloseGuardTest(unittest.TestCase):
    """В.1.2: страж полноты месяца [spec:lnorm-full-month, D-063 (закрытие периода), D-068 (открытая HIGH блокирует полноту)].

    Страж получает журнал и открытые проблемы аргументами - один
    разбор файла на оба вызова [договор команды закрытия]."""

    def test_complete_month_passes(self):
        journal = parse_journal(
            [
                jline(id_="SYN-1", day="2027-01-10", amount="100.00"),
                jline(id_="SYN-2", day="2027-01-31", amount="50.00", balance="950.00"),
            ]
        )
        ok, reasons = rollover.month_close_guard(
            journal, [], MODEL, 2027, 1, date(2027, 2, 2)
        )
        self.assertTrue(ok)
        self.assertEqual(reasons, [])

    def test_month_not_ended_refuses(self):
        journal = parse_journal([jline(id_="SYN-1", day="2027-01-10")])
        ok, reasons = rollover.month_close_guard(
            journal, [], MODEL, 2027, 1, date(2027, 1, 20)
        )
        self.assertFalse(ok)
        self.assertTrue(any("срез" in r for r in reasons), reasons)

    def test_unconfirmed_last_day_refuses(self):
        journal = parse_journal(
            [jline(id_="SYN-1", day="2027-01-29", balance="900.00")]
        )
        ok, reasons = rollover.month_close_guard(
            journal, [], MODEL, 2027, 1, date(2027, 2, 2)
        )
        self.assertFalse(ok)
        self.assertTrue(any("2027-01-31" in r for r in reasons), reasons)

    def test_conf_range_covers_last_day(self):
        """CONF декабря накрывает хвост ноября [D-063 (закрытие периода)]."""
        journal = parse_journal(
            [
                jline(id_="SYN-1", day="2026-11-28", balance="900.00"),
                jline(
                    id_="SYN-CONF",
                    day="2026-12-02",
                    type_="INFO",
                    category="balance_confirmation",
                    eff="-",
                    amount="0.00",
                    balance="",
                    comment=(
                        "NO_TRANSACTIONS_FROM=2026-11-29 TO=2026-12-02; "
                        "BALANCE_UNCHANGED=2026-12-02"
                    ),
                ),
            ]
        )
        ok, reasons = rollover.month_close_guard(
            journal, [], MODEL, 2026, 11, date(2026, 12, 3)
        )
        self.assertTrue(ok)
        self.assertEqual(reasons, [])

    def test_conf_range_not_covering_last_day_refuses(self):
        journal = parse_journal(
            [
                jline(id_="SYN-1", day="2026-11-28", balance="900.00"),
                jline(
                    id_="SYN-CONF",
                    day="2026-12-02",
                    type_="INFO",
                    category="balance_confirmation",
                    eff="-",
                    amount="0.00",
                    balance="",
                    comment=(
                        "NO_TRANSACTIONS_FROM=2026-12-01 TO=2026-12-02; "
                        "BALANCE_UNCHANGED=2026-12-02"
                    ),
                ),
            ]
        )
        ok, _ = rollover.month_close_guard(
            journal, [], MODEL, 2026, 11, date(2026, 12, 3)
        )
        self.assertFalse(ok)

    def test_cancelled_unresolved_rows_do_not_block(self):
        """D-021 (цепочке корректировок): отмененная исходная строка и
        строка отмены исключены из L_fact - месяц не блокируют."""
        journal = parse_journal(
            [
                jline(
                    id_="SYN-BAD",
                    day="2027-01-10",
                    category="неизвестно",
                    eff="неизвестно",
                    amount="100.00",
                ),
                jline(
                    id_="SYN-CANCEL",
                    day="2027-01-10",
                    sign="+",
                    category="неизвестно",
                    eff="неизвестно",
                    amount="100.00",
                    ref="SYN-BAD",
                    comment="отмена ошибочной записи",
                ),
                jline(
                    id_="SYN-END",
                    day="2027-01-31",
                    amount="50.00",
                    balance="950.00",
                ),
            ]
        )
        ok, reasons = rollover.month_close_guard(
            journal, [], MODEL, 2027, 1, date(2027, 2, 2)
        )
        self.assertTrue(ok, reasons)
        self.assertEqual(reasons, [])

    def test_active_unknown_row_still_blocks(self):
        """Исключение цепочек корректировок не снимает блок с действующей
        неопознанной строки."""
        journal = parse_journal(
            [
                jline(
                    id_="SYN-BAD",
                    day="2027-01-10",
                    category="неизвестно",
                    eff="неизвестно",
                    amount="100.00",
                ),
                jline(
                    id_="SYN-CANCEL",
                    day="2027-01-10",
                    sign="+",
                    category="неизвестно",
                    eff="неизвестно",
                    amount="100.00",
                    ref="SYN-BAD",
                    comment="отмена ошибочной записи",
                ),
                jline(
                    id_="SYN-ACTIVE",
                    day="2027-01-11",
                    category="неизвестно",
                    eff="неизвестно",
                    amount="20.00",
                ),
                jline(
                    id_="SYN-END",
                    day="2027-01-31",
                    amount="50.00",
                    balance="950.00",
                ),
            ]
        )
        ok, reasons = rollover.month_close_guard(
            journal, [], MODEL, 2027, 1, date(2027, 2, 2)
        )
        self.assertFalse(ok)
        joined = " ".join(reasons)
        self.assertIn("SYN-ACTIVE", joined)
        self.assertNotIn("SYN-BAD", joined)
        self.assertNotIn("SYN-CANCEL", joined)

    def test_unresolved_refuses_with_address(self):
        journal = parse_journal(
            [
                jline(
                    id_="SYN-1",
                    day="2027-01-10",
                    category="неизвестно",
                    eff="неизвестно",
                ),
                jline(id_="SYN-2", day="2027-01-31", balance="900.00"),
            ]
        )
        ok, reasons = rollover.month_close_guard(
            journal, [], MODEL, 2027, 1, date(2027, 2, 2)
        )
        self.assertFalse(ok)
        joined = " ".join(reasons)
        self.assertIn("SYN-1", joined)
        self.assertIn("2027-01-10", joined)

    def test_unresolved_rare_blocks_only_covered_months(self):
        """spec:lnorm-full-month: RARE относится ко всем месяцам покрытия,
        а не только к месяцу даты покупки."""
        journal = parse_journal(
            [
                jline(
                    id_="SYN-UNKNOWN",
                    day="2027-01-20",
                    type_="RARE",
                    category="неизвестно",
                    eff="неизвестно",
                    amount="900.00",
                    period="3m",
                ),
                jline(
                    id_="SYN-FEB-END",
                    day="2027-02-28",
                    amount="50.00",
                    balance="900.00",
                ),
                jline(
                    id_="SYN-APR-END",
                    day="2027-04-30",
                    amount="50.00",
                    balance="850.00",
                ),
            ]
        )

        feb_ok, feb_reasons = rollover.month_close_guard(
            journal, [], MODEL, 2027, 2, date(2027, 3, 2)
        )
        self.assertFalse(feb_ok)
        joined = " ".join(feb_reasons)
        self.assertIn("SYN-UNKNOWN", joined)
        self.assertIn("2027-01-20", joined)

        apr_ok, apr_reasons = rollover.month_close_guard(
            journal, [], MODEL, 2027, 4, date(2027, 5, 2)
        )
        self.assertTrue(apr_ok, apr_reasons)

    def test_open_high_refuses_with_id(self):
        journal = parse_journal(
            [jline(id_="SYN-1", day="2027-01-31", balance="900.00")]
        )
        open_d = [
            {
                "id": "D-001",
                "status": "OPEN",
                "severity": "HIGH",
                "event": "расхождение кассы",
            }
        ]
        ok, reasons = rollover.month_close_guard(
            journal, open_d, MODEL, 2027, 1, date(2027, 2, 2)
        )
        self.assertFalse(ok)
        self.assertTrue(any("D-001" in r for r in reasons), reasons)

    def test_medium_open_does_not_block(self):
        journal = parse_journal(
            [jline(id_="SYN-1", day="2027-01-31", balance="900.00")]
        )
        open_d = [
            {
                "id": "D-002",
                "status": "OPEN",
                "severity": "MEDIUM",
                "event": "мелочь",
            }
        ]
        ok, _ = rollover.month_close_guard(
            journal, open_d, MODEL, 2027, 1, date(2027, 2, 2)
        )
        self.assertTrue(ok)

    def test_in_progress_high_also_refuses(self):
        journal = parse_journal(
            [jline(id_="SYN-1", day="2027-01-31", balance="900.00")]
        )
        open_d = [
            {
                "id": "D-003",
                "status": "IN_PROGRESS",
                "severity": "HIGH",
                "event": "в работе",
            }
        ]
        ok, reasons = rollover.month_close_guard(
            journal, open_d, MODEL, 2027, 1, date(2027, 2, 2)
        )
        self.assertFalse(ok)
        self.assertTrue(any("D-003" in r for r in reasons), reasons)


if __name__ == "__main__":
    unittest.main()
