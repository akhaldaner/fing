"""Тесты Фазы А.4 для src/validate.py: исправления spec:error-corrections [spec:scn-correction-reverse-new-net-and-ref, spec:scn-reclass-cat-a-to-b-zero-amount-balance]."""

import sys
import unittest
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]  # корень проекта (папка fing)
sys.path.insert(0, str(ROOT / "src"))  # чтобы видеть модули src/

import validate  # noqa: E402  (импорт ниже sys.path - норма для тестов)


def jrow(
    rid,
    type_="REG",
    sign="-",
    amount="100.00",
    eff="Еда",
    ref="",
    balance="",
    dt="2027-01-10",
):
    """Строка журнала-минимум: поля для correction_errors и проверок
    календаря Фазы Б [дата по умолчанию совпадает с crow]."""
    return {
        "id": rid,
        "date": dt,
        "type": type_,
        "sign": sign,
        "amount": amount,
        "eff_category": eff,
        "ref": ref,
        "balance": balance,
    }


class ReclassRulesTest(unittest.TestCase):
    """spec:scn-reclass-cat-a-to-b-zero-amount-balance: RECLASS CAT_A→CAT_B - EffCategory = COMP_B, Amount = 0,
    Balance не меняется. Формат строки по spec:error-corrections."""

    def test_valid_reclass_passes(self):
        """Канонический RECLASS [пример spec:error-corrections]: пустой Sign, Amount 0.00,
        пустой Balance, EffCategory и Ref на месте - без ошибок."""
        rows = [
            jrow("SYN-001"),
            jrow(
                "SYN-R1",
                type_="RECLASS",
                sign="",
                amount="0.00",
                eff="Хозяйство",
                ref="SYN-001",
            ),
        ]
        ids = {"SYN-001", "SYN-R1"}
        self.assertEqual(validate.correction_errors(rows, ids), [])

    def test_reclass_sign_must_be_empty(self):
        """Sign у RECLASS заполнен - ошибка [пример spec:error-corrections: пустой]."""
        rows = [
            jrow("SYN-001"),
            jrow(
                "SYN-R1",
                type_="RECLASS",
                sign="-",
                amount="0.00",
                eff="Хозяйство",
                ref="SYN-001",
            ),
        ]
        problems = validate.correction_errors(rows, {"SYN-001", "SYN-R1"})
        self.assertTrue(any("Sign" in p for p in problems))

    def test_reclass_amount_must_be_zero(self):
        """spec:scn-reclass-cat-a-to-b-zero-amount-balance: Amount у RECLASS должен быть 0.00."""
        rows = [
            jrow("SYN-001"),
            jrow(
                "SYN-R1",
                type_="RECLASS",
                sign="",
                amount="50.00",
                eff="Хозяйство",
                ref="SYN-001",
            ),
        ]
        problems = validate.correction_errors(rows, {"SYN-001", "SYN-R1"})
        self.assertTrue(any("Amount" in p for p in problems))

    def test_reclass_requires_eff_category(self):
        """spec:error-corrections: RECLASS обязан заполнять EffCategory новым значением."""
        rows = [
            jrow("SYN-001"),
            jrow(
                "SYN-R1", type_="RECLASS", sign="", amount="0.00", eff="", ref="SYN-001"
            ),
        ]
        problems = validate.correction_errors(rows, {"SYN-001", "SYN-R1"})
        self.assertTrue(any("EffCategory" in p for p in problems))

    def test_reclass_requires_ref(self):
        """R-JOURNAL-03: RECLASS без Ref - ошибка."""
        rows = [
            jrow("SYN-001"),
            jrow("SYN-R1", type_="RECLASS", sign="", amount="0.00", eff="Хозяйство"),
        ]
        problems = validate.correction_errors(rows, {"SYN-001", "SYN-R1"})
        self.assertTrue(any("Ref" in p for p in problems))


class CorrectionRefTest(unittest.TestCase):
    """spec:scn-correction-reverse-new-net-and-ref и R-JOURNAL-03: корректировка по ID - Ref указан и существует."""

    def test_reverse_new_pair_passes(self):
        """spec:scn-correction-reverse-new-net-and-ref: reverse+new со ссылками на исходную - без ошибок."""
        rows = [
            jrow("SYN-001"),
            jrow("SYN-C1", sign="+", amount="100.00", ref="SYN-001"),
            jrow("SYN-C2", sign="-", amount="80.00", ref="SYN-001"),
        ]
        ids = {"SYN-001", "SYN-C1", "SYN-C2"}
        self.assertEqual(validate.correction_errors(rows, ids), [])

    def test_dangling_ref_fails(self):
        """R-JOURNAL-03: Ref на несуществующую строку - ошибка."""
        rows = [jrow("SYN-C1", sign="+", amount="100.00", ref="SYN-GHOST")]
        problems = validate.correction_errors(rows, {"SYN-C1"})
        self.assertTrue(any("не найден" in p for p in problems))

    def test_correction_must_not_fix_balance(self):
        """Корректировка с непустым Balance - ошибка: исправления не
        фиксируют остаток, цепочка закрывается CONF [spec:error-corrections, D-021 (цепочке корректировок)]."""
        rows = [
            jrow("SYN-001"),
            jrow("SYN-C1", sign="+", amount="100.00", ref="SYN-001", balance="9900.00"),
        ]
        problems = validate.correction_errors(rows, {"SYN-001", "SYN-C1"})
        self.assertTrue(any("Balance" in p for p in problems))


def crow(
    line=2,
    dt="2027-01-10",
    event="SYN-событие",
    amount="500.00",
    typ="ONEOFF",
    lifecycle="PLANNED",
    journal_ref="",
):
    """Строка календаря-минимум для чистых проверок Фазы Б."""
    return {
        "__line": line,
        "date": dt,
        "event": event,
        "amount": amount,
        "type": typ,
        "lifecycle": lifecycle,
        "journal_ref": journal_ref,
    }


class CalendarFactConflictsTest(unittest.TestCase):
    """VAL-CAL-04 / INV-CAL-03: факт в JOURNAL при живом PLANNED/CONFIRMED."""

    def test_fact_executing_planned_is_conflict(self):
        calendar = [crow()]
        journal = [jrow("SYN-F1", type_="ONEOFF", amount="500.00")]
        problems = validate.calendar_fact_conflicts(calendar, journal)
        self.assertEqual(len(problems), 1)
        self.assertIn("деньги учлись бы дважды", problems[0])

    def test_consumed_calendar_is_clean(self):
        """CONSUMED с journal_ref - проверке VAL-CAL-04 не подлежит."""
        calendar = [crow(lifecycle="CONSUMED", journal_ref="SYN-F1")]
        journal = [jrow("SYN-F1", type_="ONEOFF", amount="500.00")]
        self.assertEqual(validate.calendar_fact_conflicts(calendar, journal), [])

    def test_amount_mismatch_is_clean(self):
        calendar = [crow(amount="500.00")]
        journal = [jrow("SYN-F1", type_="ONEOFF", amount="499.00")]
        self.assertEqual(validate.calendar_fact_conflicts(calendar, journal), [])

    def test_type_mismatch_is_clean(self):
        """REG-факт не исполняет ONEOFF-план, даже при тех же дате и сумме."""
        calendar = [crow()]
        journal = [jrow("SYN-F1", type_="REG", amount="500.00")]
        self.assertEqual(validate.calendar_fact_conflicts(calendar, journal), [])

    def test_income_fact_conflict(self):
        calendar = [crow(typ="INCOME", amount="30000.00")]
        journal = [jrow("SYN-F2", type_="INCOME", sign="+", amount="30000.00")]
        problems = validate.calendar_fact_conflicts(calendar, journal)
        self.assertEqual(len(problems), 1)

    def test_tentative_and_cancelled_excluded(self):
        calendar = [crow(lifecycle="TENTATIVE"), crow(line=3, lifecycle="CANCELLED")]
        journal = [jrow("SYN-F1", type_="ONEOFF", amount="500.00")]
        self.assertEqual(validate.calendar_fact_conflicts(calendar, journal), [])


class OverdueCalendarTest(unittest.TestCase):
    """D-020 (просроченные планы): просроченный план [дата ≤ DataAsOfDate] обязан быть закрыт."""

    def setUp(self):
        self.as_of = date(2027, 1, 5)  # ForecastStartDay = 2027-01-06

    def test_overdue_planned_warns(self):
        problems = validate.overdue_calendar_warnings(
            [crow(dt="2027-01-03")], self.as_of
        )
        self.assertEqual(len(problems), 1)
        self.assertIn("уже должен был случиться", problems[0])

    def test_date_equal_data_as_of_warns(self):
        """Граница входит: дата = DataAsOfDate - уже вне прогноза [≤]."""
        problems = validate.overdue_calendar_warnings(
            [crow(dt="2027-01-05")], self.as_of
        )
        self.assertEqual(len(problems), 1)

    def test_future_plan_is_clean(self):
        problems = validate.overdue_calendar_warnings(
            [crow(dt="2027-01-06")], self.as_of
        )
        self.assertEqual(problems, [])

    def test_overdue_mandatory_marked(self):
        """ESSENT/DEBT - явная пометка 'обязательный платеж'."""
        problems = validate.overdue_calendar_warnings(
            [crow(dt="2027-01-03", typ="ESSENT")], self.as_of
        )
        self.assertIn("обязательный платеж", problems[0])

    def test_consumed_not_overdue(self):
        problems = validate.overdue_calendar_warnings(
            [crow(dt="2027-01-03", lifecycle="CONSUMED", journal_ref="SYN-F1")],
            self.as_of,
        )
        self.assertEqual(problems, [])


class LifecycleAllowedTest(unittest.TestCase):
    """spec:scn-calendar-unknown-lifecycle-validation-fails: Lifecycle=UNKNOWN - валидация календаря падает [VAL-CAL-01]."""

    def test_unknown_lifecycle_is_error(self):
        validate.ERRORS.clear()
        try:
            validate.validate_calendar([crow(lifecycle="UNKNOWN")], set(), [], None)
            self.assertTrue(
                any("UNKNOWN" in e for e in validate.ERRORS),
                "ожидалась ошибка о недопустимом lifecycle",
            )
        finally:
            validate.ERRORS.clear()


class CalendarDuplicateTest(unittest.TestCase):
    """Дубль PLANNED/CONFIRMED-события [включая INCOME] - ошибка валидации."""

    def test_income_duplicate_is_error(self):
        validate.ERRORS.clear()
        try:
            two = [
                crow(),
                crow(line=3, typ="INCOME", amount="80000.00"),
                crow(line=4, typ="INCOME", amount="80000.00"),
            ]
            validate.validate_calendar(two, set(), [], None)
            self.assertTrue(any("дубль" in e for e in validate.ERRORS))
        finally:
            validate.ERRORS.clear()

    def test_distinct_events_are_clean(self):
        validate.ERRORS.clear()
        try:
            two = [
                crow(typ="INCOME", amount="80000.00"),
                crow(line=3, event="премия", typ="INCOME", amount="80000.00"),
            ]
            validate.validate_calendar(two, set(), [], None)
            self.assertFalse(any("дубль" in e for e in validate.ERRORS))
        finally:
            validate.ERRORS.clear()


class EarlyConfirmedFlagTest(unittest.TestCase):
    """Флаг EARLY_CONFIRMED живет только в открытом плане [баг в бою 13.11.2026]."""

    def test_consumed_with_flag_is_clean(self):
        validate.ERRORS.clear()
        try:
            row = crow(typ="INCOME", lifecycle="CONSUMED", journal_ref="SYN-F1")
            row["flag"] = "income_timing=EARLY_CONFIRMED"
            validate.validate_calendar([row], {"SYN-F1"}, [], None)
            self.assertFalse(
                any("EARLY_CONFIRMED" in e for e in validate.ERRORS),
                "CONSUMED-план не должен проверяться на EARLY_CONFIRMED",
            )
        finally:
            validate.ERRORS.clear()

    def test_planned_with_flag_still_errors(self):
        validate.ERRORS.clear()
        try:
            row = crow(typ="INCOME", lifecycle="PLANNED")
            row["flag"] = "income_timing=EARLY_CONFIRMED"
            validate.validate_calendar([row], set(), [], None)
            self.assertTrue(any("EARLY_CONFIRMED" in e for e in validate.ERRORS))
        finally:
            validate.ERRORS.clear()


class SingleDefinitionTest(unittest.TestCase):
    """Двойное определение молча перекрывает прежнее: повторный def -
    ловушка при правках [история 24.11.2026]."""

    def test_calendar_fact_conflicts_defined_once(self):
        src = Path(__file__).resolve().parent.parent / "src" / "validate.py"
        text = src.read_text(encoding="utf-8")
        self.assertEqual(text.count("def calendar_fact_conflicts"), 1)
        self.assertEqual(text.count("CALENDAR_FACT_TYPES ="), 1)


class ModelRequiredLNormTest(unittest.TestCase):
    """VAL-MODEL-01: L_norm и компоненты обязательны в MODEL [история 24.11.2026]."""

    def test_l_norm_keys_required(self):
        validate.ERRORS.clear()
        try:
            validate.validate_model({"currency": "RUB"})
            self.assertTrue(
                any("l_norm" in e for e in validate.ERRORS),
                "валидатор обязан требовать l_norm и компоненты",
            )
        finally:
            validate.ERRORS.clear()


if __name__ == "__main__":
    unittest.main()
