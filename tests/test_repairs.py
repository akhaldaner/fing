"""Воспроизведение дефектов 1-3 [починка consumption.py, В.0.1].

Каждый тест красный на текущем коде, зеленый после правок:
- дефект 1 [починен В.0.1]: remaining_norm суммировал REG без колонки Sign
  [образец нетто - entry.next_balance];
- дефект 2 [починен В.0.1]: active_prepaid держал отмененные позиции и отмененные оригиналы
  [D-021 (цепочке корректировок): эффективная запись - последняя в цепочке, отмененные исключены];
- дефект 3 [починен В.0.1]: неопознанная категория исчезала молча
  [spec:l-norm-alias: молча распределять запрещено].

Строки - синтетика в формате journal.csv [D-014 (песочница: тесты на синтетике)]. Конвенция знаков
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
    """Строка журнала в формате csv.DictReader [13 полей journal.csv]."""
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
    """Дефект 1 [В.0.1]: нетто по знаку в потреблении REG."""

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
    """Дефект 2 [В.0.1]: цепочки корректировок исключены из prepaid [D-021 (цепочке корректировок)]."""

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
    """Дефект 3 [В.0.1]: неопознанная категория возвращается списком, не тонет."""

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


# ==================== стражи входа (spec:stock-period-rules, spec:l-fact-month, spec:consumable-service) ====================
# Группа 2 ревью 23.11: валидатор пускает period без единицы и
# единицу не по типу записи; is_rare_service решает по слову
# 'service' в комментарии (spec:consumable-service - только алиасы категорий).
# Воспроизведение до правок validate.py / consumption.py.

import validate

VAL_MODEL = {
    "discrepancy_rounding": "1",
    "discrepancy_soft_max": "15",
    "discrepancy_medium_max": "50",
}


def vrow(**kw):
    """Строка журнала для валидатора: 13 колонок + служебный __line."""
    base = {
        "id": "T1",
        "date": "2026-11-10",
        "sign": "-",
        "type": "REG",
        "category": "Еда",
        "eff_category": "Еда",
        "amount": "100",
        "period": "",
        "start": "",
        "balance": "",
        "cashback": "",
        "ref": "",
        "comment": "",
    }
    base.update(kw)
    return base


def run_validate_journal(rows):
    """Погнать validate_journal, вернуть [errors, warnings].

    validate хранит находки в модульных списках ERRORS/WARNINGS.
    Сохраняем прежнее содержимое и возвращаем его в finally, чтобы
    наш прогон не поменял состояние для других тестов.
    """
    saved_errors = list(validate.ERRORS)
    saved_warnings = list(validate.WARNINGS)
    try:
        validate.ERRORS.clear()
        validate.WARNINGS.clear()
        validate.validate_journal(rows, VAL_MODEL)
        return list(validate.ERRORS), list(validate.WARNINGS)
    finally:
        validate.ERRORS[:] = saved_errors
        validate.WARNINGS[:] = saved_warnings


class PeriodUnitMandatoryTest(unittest.TestCase):
    """spec:stock-period-rules: у period обязательна единица ['d' или 'm'].

    Сейчас валидатор проверяет только непустоту, а ридер
    [parse_period вернет None] молча пропускает строку - тихая
    потеря, которую запретил аудит стыков.
    """

    def test_period_without_unit_flagged(self):
        errors, _ = run_validate_journal(
            [vrow(id="S1", type="STOCK", period="30", __line=2)]
        )
        self.assertTrue(
            any("period" in e for e in errors),
            f"ожидалась ошибка про period, получено: {errors}",
        )


class PeriodUnitMatchesTypeTest(unittest.TestCase):
    """spec:l-fact-month: ветвление по типу записи, не по букве единицы.

    STOCK живет в днях ['d'], RARE - в месяцах ['m']. Единица не по
    типу - невалидный ввод [NEEDS_INPUT], а не повод молча переложить
    запись в другую ветку расчета.
    """

    def test_stock_with_months_flagged(self):
        errors, _ = run_validate_journal(
            [vrow(id="S2", type="STOCK", period="3m", __line=2)]
        )
        self.assertTrue(
            any("period" in e for e in errors),
            f"STOCK '3m': ожидалась ошибка про period, получено: {errors}",
        )

    def test_rare_with_days_flagged(self):
        errors, _ = run_validate_journal(
            [vrow(id="R2", type="RARE", period="30d", __line=2)]
        )
        self.assertTrue(
            any("period" in e for e in errors),
            f"RARE '30d': ожидалась ошибка про period, получено: {errors}",
        )


class RareServiceAliasesOnlyTest(unittest.TestCase):
    """spec:consumable-service: RARE-service опознается только алиасами
    категорий из MODEL; слово 'service' в комментарии не должно
    решать - иначе запись уйдет из prepaid-покрытия без оснований.
    """

    def test_comment_alone_is_not_service(self):
        model = {"rare_service_categories": ["мойка авто"]}
        row = vrow(
            id="R3", type="RARE", category="Химчистка", comment="service by card"
        )
        self.assertFalse(consumption.is_rare_service(row, model))

    def test_alias_still_detects_service(self):
        model = {"rare_service_categories": ["мойка авто"]}
        row = vrow(id="R4", type="RARE", category="Мойка авто")
        self.assertTrue(consumption.is_rare_service(row, model))


class ProvisionalPeriodExemptionTest(unittest.TestCase):
    """spec:provisional-periods / D-065 (provisional default period): у оценочной записи период может быть пустым -
    тогда работает дефолт по корзине. Пустой период БЕЗ метки
    оценочности - по-прежнему находка."""

    def test_provisional_empty_period_passes(self):
        errors, _ = run_validate_journal(
            [
                vrow(
                    id="P1",
                    type="STOCK",
                    period="",
                    comment="закупка [provisional-period]",
                    __line=2,
                )
            ]
        )
        self.assertFalse(
            any("period" in e for e in errors),
            f"оценочная запись без периода: ошибок быть не должно: {errors}",
        )

    def test_provisional_bad_unit_still_flagged(self):
        errors, _ = run_validate_journal(
            [
                vrow(
                    id="P2",
                    type="STOCK",
                    period="30",
                    comment="закупка [provisional-period]",
                    __line=2,
                )
            ]
        )
        self.assertTrue(
            any("period" in e for e in errors),
            f"оценочная запись с периодом без единицы: ожидалась ошибка: {errors}",
        )

    def test_empty_period_without_provisional_flagged(self):
        errors, _ = run_validate_journal(
            [vrow(id="P3", type="STOCK", period="", __line=2)]
        )
        self.assertTrue(
            any("period" in e for e in errors),
            f"подтвержденная запись без периода: ожидалась ошибка: {errors}",
        )


class FullMonthsListTest(unittest.TestCase):
    """F-12a: список полных месяцев читается строго: формат 'YYYY-MM',
    без дублей, по хронологии; мусор отделяется, а не считается месяцем."""

    def test_dedup_sort_and_garbage(self):
        model = {
            "lnorm_completed_full_months": (
                "2026-09, 2026-07, 2026-09, мусор, 2026-13, 2026-08"
            )
        }
        months, garbage = consumption.full_months_list(model)
        self.assertEqual(months, ["2026-07", "2026-08", "2026-09"])
        self.assertEqual(garbage, ["мусор", "2026-13"])
        self.assertEqual(consumption.full_months_count(model), 3)

    def test_counter_follows_cleaner(self):
        model = {"lnorm_completed_full_months": "2026-09, 2026-09, 2026-09"}
        self.assertEqual(consumption.full_months_count(model), 1)


import confirm  # noqa: E402
import convert_user  # noqa: E402


class OpenDReadersAgreeTest(unittest.TestCase):
    """В.1.2: оба ридера открытого слоя D обязаны дать одинаковый
    список id: открытые = OPEN и IN_PROGRESS [spec:open-problems]. Ридер, который
    выкидывает IN_PROGRESS, прячет нерешенную проблему - с экрана и
    от стража полноты."""

    TEXT = (
        "## 4. MODEL\n"
        "\n"
        "### 4.2. Открытый слой D\n"
        "\n"
        "| ID | Date | Event | Kind | Severity | Status | Comment |\n"
        "|---|---|---|---|---|---|---|\n"
        "| D-001 | 2026-11-20 | расхождение кассы | discrepancy | HIGH | OPEN | ждет сверки |\n"
        "| D-002 | 2026-11-21 | расхождение долга | discrepancy | MEDIUM | IN_PROGRESS | в работе |\n"
        "| D-003 | 2026-11-10 | старая запись | discrepancy | HIGH | RESOLVED | закрыто |\n"
    )

    def _lines(self):
        return self.TEXT.splitlines()

    def test_open_means_open_and_in_progress(self):
        records = confirm.open_d_records(self._lines())
        self.assertEqual([r["ID"] for r in records], ["D-001", "D-002"])

    def test_both_readers_agree(self):
        _j, _c, _cr, _p, _rf, open_layer_d = convert_user.parse_user_data(self.TEXT)
        converter_ids = [item["id"] for item in open_layer_d]
        confirm_ids = [r["ID"] for r in confirm.open_d_records(self._lines())]
        self.assertEqual(converter_ids, confirm_ids)


if __name__ == "__main__":
    unittest.main()
