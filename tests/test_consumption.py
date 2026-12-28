"""Тесты Фазы А0 для src/consumption.py: сценарии spec:scn-stock-cross-month-day-amortization, 3, 4, 60, 66."""

import sys
import unittest
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]  # корень проекта (папка fing)
sys.path.insert(0, str(ROOT / "src"))  # чтобы видеть модули src/

import consumption  # noqa: E402
import convert_user  # noqa: E402

ZERO = Decimal("0")

# Минимальная модель-минимум: нормы и алиасы, достаточные для consumption.py.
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


def jrow(
    type_, category, eff, amount, period="", start="", day="2027-01-20", comment=""
):
    """Одна строка журнала-минимум: только поля, нужные consumption.py."""
    return {
        "id": "SYN-X",
        "date": day,
        "sign": "-",
        "type": type_,
        "category": category,
        "eff_category": eff,
        "amount": amount,
        "period": period,
        "start": start,
        "balance": "",
        "cashback": "",
        "ref": "",
        "comment": comment,
    }


def month_drawdown_sum(items, component, year, month):
    """Сумма дневного таяния компонента за целый месяц."""
    total = ZERO
    day = date(year, month, 1)
    while day.month == month:
        total += consumption.prepaid_drawdown(items, day)[component]
        day += timedelta(days=1)
    return total


class ProvisionalTest(unittest.TestCase):
    """spec:scn-provisional-stock-zero-prepaid: provisional-STOCK не создает официальный prepaid."""

    def test_provisional_stock_excluded(self):
        """STOCK с [provisional-period] отсутствует в active_prepaid."""
        journal = [
            jrow(
                "STOCK",
                "synfood",
                "Еда",
                "4000.00",
                period="10d",
                start="2027-04-01",
                comment="[provisional-period]",
            )
        ]
        items = consumption.active_prepaid(
            journal, MODEL, date(2027, 4, 1), date(2027, 4, 30)
        )
        self.assertEqual(items, [])

    def test_fixture_provisional_excluded_stock_kept(self):
        """Фикстура: SYN-006 [provisional] исключен, SYN-003 [обычный STOCK]
        и SYN-005 [RARE] на месте."""
        text = (ROOT / "tests" / "fixtures" / "user_data.md").read_text(
            encoding="utf-8"
        )
        journal = convert_user.parse_user_data(text)[0]
        items = consumption.active_prepaid(
            journal,
            convert_user.build_model_json({}, {}),
            date(2027, 1, 26),
            date(2027, 3, 31),
        )
        self.assertEqual(len(items), 2)
        kinds = {item["kind"] for item in items}
        self.assertEqual(kinds, {"STOCK", "RARE"})


class ComponentIsolationTest(unittest.TestCase):
    """spec:scn-prepaid-component-isolation: prepaid одного компонента не покрывает другой."""

    def test_food_prepaid_does_not_cover_household(self):
        """Апрель [30 дней]: норма еды 100 ₽/день, хозяйства 50 ₽/день.
        Едовый STOCK тает ровно на 100 ₽/день → потребность по еде 0,
        по хозяйству - полная [50 ₽]."""
        journal = [
            jrow(
                "STOCK",
                "synfood",
                "Еда",
                "3100.00",
                period="31d",
                start="2027-04-01",
                day="2027-04-01",
            )
        ]
        items = consumption.active_prepaid(
            journal, MODEL, date(2027, 4, 1), date(2027, 4, 30)
        )
        l_norm = consumption.l_norm_from_model(MODEL)
        need, total = consumption.living_need(l_norm, items, date(2027, 4, 10), ZERO)
        self.assertEqual(need["COMP_FOOD"], ZERO)
        self.assertEqual(need["COMP_HOUSEHOLD"], Decimal("50"))
        self.assertEqual(total, Decimal("50"))


class StockCoverageTest(unittest.TestCase):
    """spec:scn-stock-cross-month-day-amortization: STOCK на 31 день пересекает январь и февраль."""

    def setUp(self):
        """STOCK 6200 ₽ на 31 день с 12.01.2027: покрытие 12.01–11.02."""
        journal = [
            jrow(
                "STOCK",
                "synhouse",
                "Хозяйство",
                "6200.00",
                period="31d",
                start="2027-01-12",
                day="2027-01-12",
            )
        ]
        self.items = consumption.active_prepaid(
            journal, MODEL, date(2027, 1, 12), date(2027, 2, 11)
        )

    def test_drawdown_constant_in_both_months(self):
        """Дневное таяние одинаково 31 января и 1 февраля: 6200/31 = 200."""
        jan = consumption.prepaid_drawdown(self.items, date(2027, 1, 31))
        feb = consumption.prepaid_drawdown(self.items, date(2027, 2, 1))
        self.assertEqual(jan["COMP_HOUSEHOLD"], Decimal("200"))
        self.assertEqual(feb["COMP_HOUSEHOLD"], Decimal("200"))

    def test_total_drawdown_equals_amount(self):
        """Сумма таяния за все 31 день покрытия = ровно 6200 ₽."""
        total = ZERO
        day = date(2027, 1, 12)
        while day <= date(2027, 2, 11):
            total += consumption.prepaid_drawdown(self.items, day)["COMP_HOUSEHOLD"]
            day += timedelta(days=1)
        self.assertEqual(total, Decimal("6200"))


class RareCoverageTest(unittest.TestCase):
    """spec:scn-rare-cover-months-and-zero-next-month и spec:scn-rare-monthly-days-formula-rejects-mixing: RARE на 3 месяца - покрытие помесячно."""

    def setUp(self):
        """RARE 3000 ₽ на 3m, куплен 20.01.2027: покрытие январь–март."""
        journal = [
            jrow(
                "RARE",
                "synhealth",
                "Здоровье",
                "3000.00",
                period="3m",
                day="2027-01-20",
            )
        ]
        self.items = consumption.active_prepaid(
            journal, MODEL, date(2027, 1, 20), date(2027, 4, 30)
        )

    def test_cover_months_and_zero_after(self):
        """spec:scn-rare-cover-months-and-zero-next-month: покрытие [2027,1]…[2027,3]; в апреле prepaid = 0."""
        item = self.items[0]
        self.assertEqual(item["cover_start_month"], (2027, 1))
        self.assertEqual(item["cover_end_month"], (2027, 3))
        april = consumption.prepaid_drawdown(self.items, date(2027, 4, 10))
        self.assertEqual(april["COMP_HEALTH"], ZERO)

    def test_daily_rate_uses_actual_month_days(self):
        """spec:scn-rare-monthly-days-formula-rejects-mixing: дневная ставка = 3000/3/число дней СВОЕГО месяца:
        январь 31 день, февраль 28, март 31. Смешивание '/31 на все'
        дало бы в феврале ставку 1000/31 - сравнение точное, тест упал бы."""
        jan = consumption.prepaid_drawdown(self.items, date(2027, 1, 15))
        feb = consumption.prepaid_drawdown(self.items, date(2027, 2, 15))
        mar = consumption.prepaid_drawdown(self.items, date(2027, 3, 15))
        self.assertEqual(jan["COMP_HEALTH"], Decimal("3000") / 3 / 31)
        self.assertEqual(feb["COMP_HEALTH"], Decimal("3000") / 3 / 28)
        self.assertEqual(mar["COMP_HEALTH"], Decimal("3000") / 3 / 31)

    def test_monthly_breakdown_sums_converge(self):
        """Суммы таяния за месяцы сходятся к 1000 ₽ с точностью до копейки.

        Точное равенство недостижимо: Decimal считает с 28 значащими
        цифрами, 1000/31 - бесконечная дробь, микроостаток накапливается
        при суммировании. Это не ошибка ядра - округление только на
        выводе [D-002 (округление только на выводе)], накопление остатков гасит допуск spec:forecast-self-check.
        """
        for month in (1, 2, 3):
            with self.subTest(month=month):
                diff = abs(
                    month_drawdown_sum(self.items, "COMP_HEALTH", 2027, month)
                    - Decimal("1000")
                )
                self.assertLess(diff, Decimal("0.01"))


class ReclassLFactTest(unittest.TestCase):
    """spec:scn-reclass-by-id-keeps-bank-moves-category: RECLASS по ID - банк не меняется, эффективная категория меняется."""

    AS_OF = date(2027, 1, 31)

    def test_reclass_moves_reg_to_new_component(self):
        """REG 100 ₽ была 'Едой'; RECLASS → 'Хозяйство': consumed по еде 0,
        по хозяйству 100. Суммарно потребление 100 - RECLASS сам денег
        не добавляет [банк не меняется]."""
        journal = [
            dict(jrow("REG", "synfood", "Еда", "100.00", day="2027-01-10"), id="SYN-1"),
            dict(
                jrow(
                    "RECLASS", "synfood→synhouse", "Хозяйство", "0.00", day="2027-01-20"
                ),
                id="SYN-R1",
                sign="",
                ref="SYN-1",
            ),
        ]
        consumed, _, _ = consumption.remaining_norm(journal, MODEL, self.AS_OF)
        self.assertEqual(consumed["COMP_FOOD"], ZERO)
        self.assertEqual(consumed["COMP_HOUSEHOLD"], Decimal("100"))
        total = sum(consumed.values(), ZERO)
        self.assertEqual(total, Decimal("100"))

    def test_last_reclass_wins(self):
        """spec:error-corrections: два RECLASS на одну строку - действует последний
        по порядку внесения в JOURNAL."""
        journal = [
            dict(jrow("REG", "synfood", "Еда", "100.00", day="2027-01-10"), id="SYN-1"),
            dict(
                jrow("RECLASS", "", "Хозяйство", "0.00", day="2027-01-20"),
                id="SYN-R1",
                sign="",
                ref="SYN-1",
            ),
            dict(
                jrow("RECLASS", "", "Здоровье", "0.00", day="2027-01-21"),
                id="SYN-R2",
                sign="",
                ref="SYN-1",
            ),
        ]
        consumed, _, _ = consumption.remaining_norm(journal, MODEL, self.AS_OF)
        self.assertEqual(consumed["COMP_HEALTH"], Decimal("100"))
        self.assertEqual(consumed["COMP_HOUSEHOLD"], ZERO)

    def test_reclass_moves_prepaid_drawdown(self):
        """RECLASS на STOCK: едовая закупка становится хозяйственной -
        таяние идет уже по новому компоненту [EffCategory для L_fact, spec:error-corrections]."""
        journal = [
            dict(
                jrow(
                    "STOCK",
                    "synfood",
                    "Еда",
                    "3100.00",
                    period="31d",
                    start="2027-01-01",
                    day="2027-01-01",
                ),
                id="SYN-1",
            ),
            dict(
                jrow("RECLASS", "", "Хозяйство", "0.00", day="2027-01-02"),
                id="SYN-R1",
                sign="",
                ref="SYN-1",
            ),
        ]
        items = consumption.active_prepaid(
            journal, MODEL, date(2027, 1, 1), date(2027, 1, 31)
        )
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["component"], "COMP_HOUSEHOLD")


class FullMonthsCountFormatTest(unittest.TestCase):
    """Дубли и мусор в LnormCompletedFullMonths [история 24.11.2026]."""

    def test_dedup_and_format(self):
        model = {"lnorm_completed_full_months": "2026-11, 2026-11, junk, 2026-10"}
        self.assertEqual(consumption.full_months_count(model), 2)


class ParsePeriodCyrillicTest(unittest.TestCase):
    """Ввод кириллицей: толерантный вход, канонический выход единицы.
    Хранение в журнале остается латиницей [формат spec:input-canonical-format заморожен],
    кириллица принимается только на границе ввода."""

    def test_cyrillic_day(self):
        self.assertEqual(consumption.parse_period("21д"), ("d", 21))

    def test_cyrillic_month(self):
        self.assertEqual(consumption.parse_period("3м"), ("m", 3))

    def test_latin_untouched(self):
        self.assertEqual(consumption.parse_period("21d"), ("d", 21))
        self.assertEqual(consumption.parse_period("12m"), ("m", 12))

    def test_garbage_still_none(self):
        self.assertIsNone(consumption.parse_period("21"))
        self.assertIsNone(consumption.parse_period("д"))
        self.assertIsNone(consumption.parse_period(""))


if __name__ == "__main__":
    unittest.main()
