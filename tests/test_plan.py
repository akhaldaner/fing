"""Тесты Фазы Б.3 для src/plan.py: ввод календаря и удаление планов."""

import json
import contextlib
import io
import sys
import unittest
import tempfile
from pathlib import Path
from datetime import date
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import plan  # noqa: E402  (импорт ниже sys.path - норма для тестов)


def cells_of(line):
    return [c.strip() for c in line.strip().strip("|").split("|")]


class ResolveCalendarTypeTest(unittest.TestCase):
    """Алиасы типов: по каждому виду услуг и платежей."""

    def test_income_aliases(self):
        for raw in ("доход", "Зарплата", " премия ", "поступление"):
            self.assertEqual(plan.resolve_calendar_type(raw), "INCOME")

    def test_essent_service_aliases(self):
        for raw in (
            "ЖКХ",
            "коммуналка",
            "интернет",
            "домашний интернет",
            "связь",
            "телефон",
            "подписка",
            "услуга",
            "услуги",
            "страховка",
            "обязательство",
            "обязательный",
        ):
            self.assertEqual(plan.resolve_calendar_type(raw), "ESSENT")

    def test_debt_aliases(self):
        for raw in ("кредит", "платеж по кредиту", "платеж по кредиту", "долг"):
            self.assertEqual(plan.resolve_calendar_type(raw), "DEBT")

    def test_oneoff_aliases(self):
        for raw in ("разовая", "разовое", "покупка"):
            self.assertEqual(plan.resolve_calendar_type(raw), "ONEOFF")

    def test_unknown_is_none(self):
        self.assertIsNone(plan.resolve_calendar_type("лотерея"))


class ResolveLifecycleTest(unittest.TestCase):
    """Lifecycle: подтверждаю / планируется / ориентировочно."""

    def test_default_is_planned(self):
        self.assertEqual(plan.resolve_lifecycle(""), "PLANNED")
        self.assertEqual(plan.resolve_lifecycle("планируется"), "PLANNED")

    def test_confirmed(self):
        self.assertEqual(plan.resolve_lifecycle("подтверждаю"), "CONFIRMED")
        self.assertEqual(plan.resolve_lifecycle("точно"), "CONFIRMED")

    def test_tentative(self):
        self.assertEqual(plan.resolve_lifecycle("ориентировочно"), "TENTATIVE")

    def test_unknown_is_none(self):
        self.assertIsNone(plan.resolve_lifecycle("наверное"))

    def test_cancelled(self):
        self.assertEqual(plan.resolve_lifecycle("отменено"), "CANCELLED")


class ResolveFlagTest(unittest.TestCase):
    """Внутридневной порядок -> колонка Flag [spec:intraday-order]."""

    def test_empty_is_default(self):
        self.assertEqual(plan.resolve_flag(""), "")

    def test_after_income(self):
        self.assertEqual(plan.resolve_flag("после дохода"), "pay_after_income=true")
        self.assertEqual(plan.resolve_flag("После"), "pay_after_income=true")

    def test_pay_after_bad_date(self):
        self.assertIsNone(plan.resolve_flag("не раньше завтра"))

    def test_unknown_is_none(self):
        self.assertIsNone(plan.resolve_flag("пока не знаю"))


class BuildCalendarLineTest(unittest.TestCase):
    """Формат строки CALENDAR: 8 ячеек строго по порядку колонок."""

    def test_line_format(self):
        line = plan.build_calendar_line(
            "2027-01-15",
            "домашний интернет",
            "500.00",
            "ESSENT",
            "CONFIRMED",
            flag="pay_after_income=true",
            comment="месяц",
        )
        self.assertEqual(
            cells_of(line),
            [
                "2027-01-15",
                "домашний интернет",
                "500.00",
                "ESSENT",
                "CONFIRMED",
                "pay_after_income=true",
                "",
                "месяц",
            ],
        )

    def test_defaults_empty(self):
        line = plan.build_calendar_line(
            "2027-01-15", "премия", "30000.00", "INCOME", "PLANNED"
        )
        self.assertEqual(cells_of(line)[5:], ["", "", ""])


class IsDeletableTest(unittest.TestCase):
    """D-039 (удаление только живых планов): CONSUMED - доказательство, удалить нельзя."""

    def test_consumed_not_deletable(self):
        cells = [
            "2027-01-10",
            "кредит",
            "5000.00",
            "DEBT",
            "CONSUMED",
            "",
            "A-20270110-01",
            "",
        ]
        self.assertFalse(plan.is_deletable(cells))

    def test_planned_deletable(self):
        cells = ["2027-01-10", "ЖКХ", "3500.00", "ESSENT", "PLANNED", "", "", ""]
        self.assertTrue(plan.is_deletable(cells))

    def test_cancelled_deletable(self):
        cells = ["2027-01-10", "ЖКХ", "3500.00", "ESSENT", "CANCELLED", "", "", ""]
        self.assertTrue(plan.is_deletable(cells))


class RunDeleteCancelTest(unittest.TestCase):
    """D-041 (не выбрасывает пользователя): слово из единого словаря
    отменяет команду целиком. Старая проверка == "exit" пропускала None:
    цикл возвращал к выбору строки, мок ввода умирал StopIteration.
    """

    def _root(self, lines):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        (root / "data").mkdir()
        (root / "data" / plan.SOURCE_NAME).write_text(
            "\n".join(lines) + "\n", encoding="utf-8"
        )
        return root

    def test_canon_word_cancels_command(self):
        root = self._root(
            [
                "## 3. CALENDAR",
                "| Date | Event | Amount | Type | Lifecycle | Flag | JournalRef | Comment |",
                "|---|---|---|---|---|---|---|---|",
                "| 2027-01-15 | домашний интернет | 500.00 | ESSENT | PLANNED | | | |",
            ]
        )
        # Enter - полный список без поиска; "1" - выбор строки;
        # "отмена" - слово канона на подтверждении удаления.
        with mock.patch("builtins.input", side_effect=["", "1", "отмена"]):
            code = plan.run_delete(root)
        self.assertEqual(code, 1)


class RunPlanDupCancelTest(unittest.TestCase):
    """Страж разрыва None-пути развилки дубля дохода [run_plan].
    Слово из единого словаря на развилке 'другой/дубль' обязано прервать
    команду до rename-промпта и до записи: код 1, файл нетронут.
    Шаги визарда глушатся заглушками: их диалоги держат свои стражи.
    """

    ROW = "| 2027-01-15 | зарплата | 80000.00 | INCOME | PLANNED | | | |"

    def _root(self, lines):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        (root / "data").mkdir()
        (root / "data" / plan.SOURCE_NAME).write_text(
            "\n".join(lines) + "\n", encoding="utf-8"
        )
        return root

    def test_canon_word_breaks_before_write(self):
        root = self._root(
            [
                "## 3. CALENDAR",
                "| Date | Event | Amount | Type | Lifecycle | Flag | JournalRef | Comment |",
                "|---|---|---|---|---|---|---|---|",
                self.ROW,
            ]
        )
        src = root / "data" / plan.SOURCE_NAME
        before = src.read_text(encoding="utf-8")
        patches = [
            mock.patch.object(plan, "ask_event", return_value="зарплата"),
            mock.patch.object(plan, "ask_type", return_value="INCOME"),
            mock.patch.object(plan, "data_as_of", return_value="2026-12-15"),
            mock.patch.object(plan, "ask_date", return_value="2027-01-15"),
            mock.patch("plan.entry.ask_amount", return_value="80000.00"),
            mock.patch.object(plan, "ask_lifecycle", return_value="PLANNED"),
            mock.patch.object(plan, "ask_flag", return_value=""),
            mock.patch("plan.entry.ask_comment", return_value=""),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        with mock.patch("builtins.input", side_effect=["отмена"]):
            code = plan.run_plan(root)
        self.assertEqual(code, 1)
        self.assertEqual(src.read_text(encoding="utf-8"), before)


class CalendarRowsParserTest(unittest.TestCase):
    """Выбор строк CALENDAR из текста: шапка и разделитель пропускаются."""

    SAMPLE = [
        "## 1. JOURNAL",
        "| A-20270101-01 | 2027-01-01 |",
        "## 3. CALENDAR",
        "| Date | Event | Amount | Type | Lifecycle | Flag | " "JournalRef | Comment |",
        "|---|---|---|---|---|---|---|---|",
        "| 2027-01-15 | домашний интернет | 500.00 | ESSENT | PLANNED | | | |",
        "| 2027-01-20 | кредит | 5000.00 | DEBT | CONFIRMED | | | |",
        "## 4. MODEL",
        "| Параметр | Значение |",
    ]

    def test_rows_extracted(self):
        rows = plan.calendar_rows(self.SAMPLE)
        self.assertEqual(len(rows), 2)
        self.assertIn("домашний интернет", rows[0])
        self.assertIn("кредит", rows[1])

    def test_stops_at_model(self):
        rows = plan.calendar_rows(self.SAMPLE)
        self.assertFalse(any("Параметр" in r for r in rows))


class FindDuplicateTest(unittest.TestCase):
    """Страж задвоения дохода: точный дубль, живой lifecycle."""

    ROW = "| 2027-01-15 | зарплата | 80000.00 | INCOME | PLANNED | | | |"

    def test_exact_match_found(self):
        found = plan.find_duplicate([self.ROW], "2027-01-15", "зарплата", "INCOME")
        self.assertEqual(found, self.ROW)

    def test_other_date_is_clean(self):
        self.assertIsNone(
            plan.find_duplicate([self.ROW], "2027-01-16", "зарплата", "INCOME")
        )

    def test_other_event_is_clean(self):
        self.assertIsNone(
            plan.find_duplicate([self.ROW], "2027-01-15", "премия", "INCOME")
        )

    def test_other_type_is_clean(self):
        self.assertIsNone(
            plan.find_duplicate([self.ROW], "2027-01-15", "зарплата", "ESSENT")
        )

    def test_consumed_not_a_duplicate(self):
        consumed = self.ROW.replace("PLANNED", "CONSUMED")
        self.assertIsNone(
            plan.find_duplicate([consumed], "2027-01-15", "зарплата", "INCOME")
        )


class SetLifecycleTest(unittest.TestCase):
    """Смена Lifecycle на месте: меняется только ячейка 5, остальное - как было."""

    ROW = "| 2027-01-15 | премия | 30000.00 | INCOME | PLANNED | | | ждем |"

    def test_lifecycle_replaced(self):
        new_line = plan.set_lifecycle(self.ROW, "CONFIRMED")
        self.assertEqual(
            cells_of(new_line),
            cells_of(self.ROW)[:4] + ["CONFIRMED"] + cells_of(self.ROW)[5:],
        )

    def test_other_cells_untouched(self):
        new_line = plan.set_lifecycle(self.ROW, "TENTATIVE")
        self.assertEqual(cells_of(new_line)[5:], ["", "", "ждем"])


class EligibleForConsumeTest(unittest.TestCase):
    """Исполнению подлежат живые планы; CONSUMED/CANCELLED - нет."""

    def test_consumable_lifecycles(self):
        for lifecycle in ("PLANNED", "CONFIRMED", "TENTATIVE"):
            cells = ["2027-01-10", "ЖКХ", "3500.00", "ESSENT", lifecycle, "", "", ""]
            self.assertTrue(plan.eligible_for_consume(cells))

    def test_dead_lifecycles(self):
        for lifecycle in ("CONSUMED", "CANCELLED"):
            cells = ["2027-01-10", "ЖКХ", "3500.00", "ESSENT", lifecycle, "", "", ""]
            self.assertFalse(plan.eligible_for_consume(cells))


class BuildFactLineTest(unittest.TestCase):
    """Факт в JOURNAL из плана: дата сегодня, знак по типу, маркер плана."""

    def test_essent_outflow(self):
        cells = ["2027-02-05", "ЖКХ", "3500.00", "ESSENT", "PLANNED", "", "", ""]
        line = plan.build_fact_line(
            cells, date(2027, 2, 1), "A-20270201-01", "10000.00"
        )
        got = cells_of(line)
        self.assertEqual(got[1], "2027-02-01")  # дата факта - сегодня
        self.assertEqual(got[2], "-")  # расход
        self.assertEqual(got[3], "ESSENT")
        self.assertEqual(got[4], "ЖКХ")  # категория = Event
        self.assertEqual(got[9], "6500.00")  # баланс пересчитан

    def test_income_sign(self):
        cells = ["2027-02-05", "премия", "30000.00", "INCOME", "CONFIRMED", "", "", ""]
        line = plan.build_fact_line(cells, date(2027, 2, 1), "A-20270201-02", "1000.00")
        self.assertEqual(cells_of(line)[2], "+")

    def test_comment_marks_plan(self):
        cells = [
            "2027-02-05",
            "интернет",
            "500.00",
            "ESSENT",
            "PLANNED",
            "",
            "",
            "месяц апрель",
        ]
        line = plan.build_fact_line(cells, date(2027, 2, 1), "A-20270201-03", "1000.00")
        self.assertIn("план 2027-02-05 'интернет'", cells_of(line)[12])
        self.assertIn("месяц апрель", cells_of(line)[12])

    def test_expense_plan_negative_amount_normalized(self):
        # Календарь хранит расход со знаком минус; журнал - сумма всегда
        # положительная + Sign (spec:journal-columns, D-002 (Decimal из строк)): иначе баланс РАСТЕТ на платеже.
        cells = ["2027-02-05", "интернет", "-975.00", "ESSENT", "CONFIRMED", "", "", ""]
        line = plan.build_fact_line(
            cells, date(2027, 2, 1), "A-20270201-09", "10000.00"
        )
        got = cells_of(line)
        self.assertEqual(got[6], "975.00")  # сумма по модулю
        self.assertEqual(got[9], "9025.00")  # 10000 - 975, а не 10975


class ConsumeCalendarLineTest(unittest.TestCase):
    """CALENDAR=CONSUMED + JournalRef: две ячейки, остальное без изменений."""

    ROW = "| 2027-02-05 | ЖКХ | 3500.00 | ESSENT | PLANNED | | | |"

    def test_sets_consumed_and_ref(self):
        new_line = plan.consume_calendar_line(self.ROW, "A-20270201-01")
        cells = cells_of(new_line)
        self.assertEqual(cells[4], "CONSUMED")
        self.assertEqual(cells[6], "A-20270201-01")

    def test_other_cells_kept(self):
        new_line = plan.consume_calendar_line(self.ROW, "A-20270201-01")
        cells = cells_of(new_line)
        self.assertEqual(cells[:4], ["2027-02-05", "ЖКХ", "3500.00", "ESSENT"])
        self.assertEqual(cells[5], "")
        self.assertEqual(cells[7], "")


# --- Б.10: порядок дохода и страж дублей без учета регистра ---


class ResolveFlagIncomeOrderTest(unittest.TestCase):
    def test_income_early(self):
        self.assertEqual(
            plan.resolve_flag("до обязательных"), "income_timing=EARLY_CONFIRMED"
        )

    def test_dead_pay_after_removed(self):
        self.assertIsNone(plan.resolve_flag("не раньше 2026-12-01"))


class FindDuplicateCasefoldTest(unittest.TestCase):
    def test_same_name_other_case_is_dup(self):
        rows = ["| 2026-12-14 | Пенсия | 22800.00 | INCOME | PLANNED | | | |"]
        self.assertIsNotNone(
            plan.find_duplicate(rows, "2026-12-14", "пенсия", "INCOME")
        )


class FilterRowsTest(unittest.TestCase):
    """Б.11: поисковая строка - чистая filter_rows [тип/дата/подстрока, 'и']."""

    def crow(self, dt, event, typ, comment=""):
        return plan.build_calendar_line(
            dt, event, "1000.00", typ, "PLANNED", comment=comment
        )

    @staticmethod
    def cell(row, n):
        return row.split("|")[n].strip()

    def setUp(self):
        self.rows = [
            self.crow("2026-12-05", "Кредит Сбер", "DEBT"),
            self.crow("2026-12-15", "Аренда", "ESSENT", comment="ежемесячно"),
            self.crow("2027-12-15", "Аренда дача", "ESSENT"),
            self.crow("2026-12-01", "Зарплата", "INCOME"),
        ]

    def test_empty_query_returns_all_sorted(self):
        result = plan.filter_rows(list(reversed(self.rows)), "")
        self.assertEqual(
            [self.cell(r, 1) for r in result],
            ["2026-12-01", "2026-12-05", "2026-12-15", "2027-12-15"],
        )

    def test_type_alias(self):
        result = plan.filter_rows(self.rows, "кредит")
        self.assertEqual(len(result), 1)
        self.assertIn("Кредит Сбер", result[0])

    def test_date_dot_any_year(self):
        self.assertEqual(len(plan.filter_rows(self.rows, "15.12")), 2)

    def test_date_iso_prefix(self):
        self.assertEqual(len(plan.filter_rows(self.rows, "2026-12")), 3)

    def test_substring_casefold(self):
        self.assertEqual(len(plan.filter_rows(self.rows, "АРЕН")), 2)

    def test_terms_are_anded(self):
        result = plan.filter_rows(self.rows, "аренда 2026-12")
        self.assertEqual(len(result), 1)
        self.assertIn("2026-12-15", result[0])

    def test_comment_is_searchable(self):
        self.assertEqual(len(plan.filter_rows(self.rows, "ежемесячно")), 1)

    def test_no_match_empty(self):
        self.assertEqual(plan.filter_rows(self.rows, "несуществует"), [])


class PlanAmountQuantizeTest(unittest.TestCase):
    """Плановая сумма попадает в журнал только в копейках (D-002 (Decimal из строк))."""

    def test_build_fact_line_quantizes_plan_amount(self):
        cells = ["2027-02-05", "ЖКХ", "-975.006", "ESSENT", "PLANNED", "", "", ""]
        line = plan.build_fact_line(
            cells, date(2027, 2, 1), "A-20270201-20", "10000.00"
        )
        got = cells_of(line)
        self.assertEqual(got[6], "975.01")
        self.assertEqual(got[9], "9024.99")

    def test_build_fact_line_normalizes_exponent_form(self):
        cells = ["2027-02-05", "премия", "1E+3", "INCOME", "PLANNED", "", "", ""]
        line = plan.build_fact_line(cells, date(2027, 2, 1), "A-20270201-21", "100.00")
        self.assertEqual(cells_of(line)[6], "1000.00")

    def test_resolve_fact_amount_enter_quantizes(self):
        self.assertEqual(plan.resolve_fact_amount("", "779.735"), ("779.74", None))


class ResolveFactAmountTest(unittest.TestCase):
    """П-02/П-03: сумма факта в 'исполнено' - только положительное число."""

    def test_enter_takes_plan_amount(self):
        self.assertEqual(plan.resolve_fact_amount("", "779.73"), ("779.73", None))

    def test_positive_amount_accepted_as_typed(self):
        self.assertEqual(
            plan.resolve_fact_amount(" 800.50 ", "779.73"), ("800.50", None)
        )

    def test_garbage_rejected(self):
        self.assertEqual(plan.resolve_fact_amount("abc", "779.73"), ("", "bad"))

    def test_zero_rejected(self):
        self.assertEqual(plan.resolve_fact_amount("0", "779.73"), ("", "nonpositive"))

    def test_negative_rejected(self):
        self.assertEqual(
            plan.resolve_fact_amount("-500", "779.73"), ("", "nonpositive")
        )

    def test_comma_separator_accepted(self):
        """Г.1.5: запятая-разделитель приводится к точке."""
        self.assertEqual(plan.resolve_fact_amount("777,77", "800.00"), ("777.77", None))

    def test_subkopeck_quantized_half_up(self):
        """Г.1.5: дробь тоньше копейки квантуется ROUND_HALF_UP."""
        self.assertEqual(plan.resolve_fact_amount("0,77777", "1.00"), ("0.78", None))

    def test_subkopeck_fact_amount_refused(self):
        """0.004 квантуется в ноль: нулевая строка журнала не создается."""
        self.assertEqual(
            plan.resolve_fact_amount("0.004", "100.00"), ("", "nonpositive")
        )

    def test_non_finite_fact_amount_refused(self):
        """Не-конечные значения доходят до отказа, а не до обвала."""
        for raw in ("NaN", "Infinity", "-Infinity"):
            with self.subTest(raw=raw):
                self.assertEqual(plan.resolve_fact_amount(raw, "100.00"), ("", "bad"))

    def test_overprecision_amount_refused(self):
        """1e30 не квантуется при prec=28: квантование обязано жить в try."""
        self.assertEqual(plan.resolve_fact_amount("1e30", "100.00"), ("", "bad"))


class MarkFactAmountTest(unittest.TestCase):
    """Г.1.5: пометка о фактической сумме в комментарии календарной строки."""

    def test_empty_comment_gets_mark(self):
        self.assertEqual(
            plan.mark_fact_amount("", "31320.00"), "фактическая сумма: 31320.00"
        )

    def test_nonempty_comment_appends_mark(self):
        self.assertEqual(
            plan.mark_fact_amount("Перенос с 2026-11-15", "31320.00"),
            "Перенос с 2026-11-15; фактическая сумма: 31320.00",
        )


class ResolveFactMenuTest(unittest.TestCase):
    """Г.1.5: развилка источника суммы факта [цифры и слова, как везде в CLI]."""

    def test_one_means_plan(self):
        self.assertEqual(plan.resolve_fact_menu("1"), "plan")
        self.assertEqual(plan.resolve_fact_menu(" да "), "plan")

    def test_two_means_ask(self):
        self.assertEqual(plan.resolve_fact_menu("2"), "ask")
        self.assertEqual(plan.resolve_fact_menu("НЕТ"), "ask")

    def test_zero_or_exit_means_cancel(self):
        self.assertEqual(plan.resolve_fact_menu("0"), "cancel")
        self.assertEqual(plan.resolve_fact_menu("выход"), "cancel")

    def test_unknown_is_none(self):
        self.assertIsNone(plan.resolve_fact_menu("3"))
        self.assertIsNone(plan.resolve_fact_menu(""))


class BuildFactLinePlanNoteTest(unittest.TestCase):
    """Г.1.5: факт-строка журнала несет плановую сумму при расхождении."""

    def test_different_amount_mentions_plan(self):
        cells = [
            "2026-11-13",
            "Зарплата",
            "31320.00",
            "INCOME",
            "CONSUMED",
            "income_timing=EARLY_CONFIRMED",
            "A-1",
            "",
        ]
        line = plan.build_fact_line(
            cells, date(2026, 11, 13), "A-2", "1000.00", plan_amount="34800.00"
        )
        self.assertIn("планировалось 34800.00", line)

    def test_same_amount_no_note(self):
        cells = ["2026-11-13", "Кредит", "25073.27", "DEBT", "CONSUMED", "", "A-1", ""]
        line = plan.build_fact_line(
            cells, date(2026, 11, 13), "A-2", "1000.00", plan_amount="25073.27"
        )
        self.assertNotIn("планировалось", line)


class ResolveRowChoiceTest(unittest.TestCase):
    """D-038 (переспрос поведением): ядро выбора номера строки из списка."""

    def test_valid_number_accepted(self):
        self.assertEqual(plan.resolve_row_choice("1", 3), 1)
        self.assertEqual(plan.resolve_row_choice(" 3 ", 3), 3)

    def test_exit_word_cancels(self):
        self.assertEqual(plan.resolve_row_choice("выход", 3), -1)
        self.assertEqual(plan.resolve_row_choice(" ВЫХОД ", 3), -1)

    def test_not_a_number_reasked(self):
        self.assertIsNone(plan.resolve_row_choice("abc", 3))
        self.assertIsNone(plan.resolve_row_choice("", 3))

    def test_out_of_range_reasked(self):
        self.assertIsNone(plan.resolve_row_choice("0", 3))
        self.assertIsNone(plan.resolve_row_choice("4", 3))

    def test_minus_one_text_is_reask_not_exit(self):
        # введенное '-1' - это не команда 'выход', а промах: переспрос
        self.assertIsNone(plan.resolve_row_choice("-1", 3))


class ApplyEditTest(unittest.TestCase):
    """apply_edit [Г.1.6б]: правка одного поля строки календаря."""

    def setUp(self):
        self.cells = [
            "2026-12-01",
            "Интернет",
            "-975.00",
            "ESSENT",
            "PLANNED",
            "",
            "",
            "комментарий",
        ]

    def test_date(self):
        got = plan.apply_edit(self.cells, "date", "2026-12-03")
        self.assertEqual(got[0], "2026-12-03")

    def test_other_fields_untouched(self):
        got = plan.apply_edit(self.cells, "date", "2026-12-03")
        self.assertEqual(got[1], "Интернет")
        self.assertEqual(got[2], "-975.00")

    def test_event(self):
        got = plan.apply_edit(self.cells, "event", "Домашний интернет")
        self.assertEqual(got[1], "Домашний интернет")

    def test_amount(self):
        got = plan.apply_edit(self.cells, "amount", "-1000.00")
        self.assertEqual(got[2], "-1000.00")

    def test_lifecycle(self):
        got = plan.apply_edit(self.cells, "lifecycle", "CONFIRMED")
        self.assertEqual(got[4], "CONFIRMED")

    def test_flag(self):
        got = plan.apply_edit(self.cells, "flag", "pay_after_income=true")
        self.assertEqual(got[5], "pay_after_income=true")

    def test_comment(self):
        got = plan.apply_edit(self.cells, "comment", "")
        self.assertEqual(got[7], "")

    def test_input_not_mutated(self):
        snapshot = list(self.cells)
        plan.apply_edit(self.cells, "event", "Новое имя")
        self.assertEqual(self.cells, snapshot)

    def test_unknown_field_raises(self):
        with self.assertRaises(ValueError):
            plan.apply_edit(self.cells, "type", "ONEOFF")


class FlagValueTest(unittest.TestCase):
    """flag_value [Г.1.6б]: да/нет -> строка флага, зависит от типа."""

    def test_income_yes(self):
        self.assertEqual(
            plan.flag_value("INCOME", True), "income_timing=EARLY_CONFIRMED"
        )

    def test_income_no(self):
        self.assertEqual(plan.flag_value("INCOME", False), "")

    def test_essent_yes(self):
        self.assertEqual(plan.flag_value("ESSENT", True), "pay_after_income=true")

    def test_debt_yes(self):
        self.assertEqual(plan.flag_value("DEBT", True), "pay_after_income=true")

    def test_expense_no(self):
        self.assertEqual(plan.flag_value("ESSENT", False), "")


class CalendarAmountTest(unittest.TestCase):
    """calendar_amount [Г.1.6б]: ввод положительный, храним по типу."""

    def test_income_stays_positive(self):
        self.assertEqual(plan.calendar_amount("INCOME", "5000.00"), "5000.00")

    def test_expense_becomes_negative(self):
        self.assertEqual(plan.calendar_amount("ESSENT", "975.00"), "-975.00")

    def test_debt_becomes_negative(self):
        self.assertEqual(plan.calendar_amount("DEBT", "25073.27"), "-25073.27")


class BuildPlanLineTest(unittest.TestCase):
    """П-07: 'запланируй' обязан хранить сумму со знаком [календарь -
    со знаком; человек вводит абсолютную, знак - свойство типа]."""

    def test_expense_negative(self):
        line = plan.build_plan_line(
            "2026-11-14", "Водоканал", "1886.61", "ESSENT", "CONFIRMED"
        )
        self.assertIn("| -1886.61 |", line)

    def test_income_positive(self):
        line = plan.build_plan_line(
            "2026-12-01", "Зарплата", "36457.00", "INCOME", "CONFIRMED"
        )
        self.assertIn("| 36457.00 |", line)


class PlanPublishSeamTest(unittest.TestCase):
    """D-073 (публикация после любой пишущей команды): план делегирует публикацию."""

    def test_publish_delegates(self):
        root = object()
        with mock.patch("publication.publish", return_value=0) as publish:
            rc = plan._publish(root)

        self.assertEqual(rc, 0)
        publish.assert_called_once_with(root)


class ProposeNextMonthTest(unittest.TestCase):
    """В.2, D-060 (актуализация календаря): черновик следующего месяца -
    чистое ядро.

    ESSENT/INCOME текущего месяца переносятся [CONSUMED - тоже источник],
    ONEOFF и CANCELLED - нет; день клампится на короткий месяц; lifecycle
    по происхождению; дубль в целевом месяце не предлагается."""

    def _row(self, dt, event, amount, typ="ESSENT", lifecycle="PLANNED", flag=""):
        return plan.build_calendar_line(dt, event, amount, typ, lifecycle, flag=flag)

    @staticmethod
    def _lines(rows):
        return (
            [
                "## 3. CALENDAR",
                "| Date | Event | Amount | Type | Lifecycle | Flag | JournalRef | Comment |",
            ]
            + rows
            + ["## 4."]
        )

    def test_essent_carried(self):
        rows = [self._row("2027-01-05", "жкх", "-3500.00")]
        proposals, skipped = plan.propose_next_month(self._lines(rows), 2027, 2)
        self.assertEqual(len(proposals), 1)
        self.assertEqual(
            cells_of(proposals[0])[:5],
            ["2027-02-05", "жкх", "-3500.00", "ESSENT", "PLANNED"],
        )
        self.assertEqual(skipped, [])

    def test_confirmed_income_stays_confirmed(self):
        rows = [
            self._row(
                "2027-01-15",
                "зарплата",
                "80000.00",
                typ="INCOME",
                lifecycle="CONFIRMED",
            )
        ]
        proposals, _ = plan.propose_next_month(self._lines(rows), 2027, 2)
        self.assertEqual(
            cells_of(proposals[0])[:5],
            ["2027-02-15", "зарплата", "80000.00", "INCOME", "CONFIRMED"],
        )

    def test_consumed_carried_as_planned(self):
        rows = [self._row("2027-01-05", "жкх", "-3500.00", lifecycle="CONSUMED")]
        proposals, _ = plan.propose_next_month(self._lines(rows), 2027, 2)
        self.assertEqual(len(proposals), 1)
        self.assertEqual(cells_of(proposals[0])[4], "PLANNED")

    def test_oneoff_not_carried(self):
        rows = [self._row("2027-01-20", "подарок", "-500.00", typ="ONEOFF")]
        proposals, skipped = plan.propose_next_month(self._lines(rows), 2027, 2)
        self.assertEqual(proposals, [])
        self.assertEqual(skipped, [])

    def test_cancelled_not_carried(self):
        rows = [self._row("2027-01-05", "жкх", "-3500.00", lifecycle="CANCELLED")]
        proposals, _ = plan.propose_next_month(self._lines(rows), 2027, 2)
        self.assertEqual(proposals, [])

    def test_day_clamped_to_short_month(self):
        rows = [self._row("2027-01-31", "жкх", "-3500.00")]
        proposals, _ = plan.propose_next_month(self._lines(rows), 2027, 2)
        self.assertEqual(cells_of(proposals[0])[0], "2027-02-28")

    def test_existing_duplicate_skipped(self):
        rows = [
            self._row("2027-01-05", "жкх", "-3500.00"),
            self._row("2027-02-05", "жкх", "-3500.00"),
        ]
        proposals, skipped = plan.propose_next_month(self._lines(rows), 2027, 2)
        self.assertEqual(proposals, [])
        self.assertEqual(len(skipped), 1)

    def test_flag_preserved(self):
        rows = [
            self._row("2027-01-05", "жкх", "-3500.00", flag="pay_after_income=true")
        ]
        proposals, _ = plan.propose_next_month(self._lines(rows), 2027, 2)
        self.assertEqual(cells_of(proposals[0])[5], "pay_after_income=true")

    def test_fact_mark_dropped_from_comment(self):
        """Пометка фактической суммы - артефакт исполнения источника,
        новому плану не переносится; остальной комментарий сохраняется."""
        line = plan.build_calendar_line(
            "2027-01-05",
            "жкх",
            "-3500.00",
            "ESSENT",
            "CONSUMED",
            comment="квитанция; фактическая сумма: 3400.00",
        )
        proposals, _ = plan.propose_next_month(self._lines([line]), 2027, 2)
        self.assertEqual(len(proposals), 1)
        self.assertEqual(cells_of(proposals[0])[7], "квитанция")

    def test_other_months_ignored(self):
        rows = [self._row("2026-12-05", "жкх", "-3500.00")]
        proposals, _ = plan.propose_next_month(self._lines(rows), 2027, 2)
        self.assertEqual(proposals, [])


class ProlongContractTest(unittest.TestCase):
    """В.2 (D-060 (актуализация календаря)): райтер -> ридер -
    предложения доезжают до календаря
    живыми; повторный прогон видит их же как дубли (идемпотентность)."""

    def _row(self, dt, event, amount, typ="ESSENT", lifecycle="PLANNED", flag=""):
        return plan.build_calendar_line(dt, event, amount, typ, lifecycle, flag=flag)

    @staticmethod
    def _lines(rows):
        return (
            [
                "## 3. CALENDAR",
                "| Date | Event | Amount | Type | Lifecycle | Flag | JournalRef | Comment |",
            ]
            + rows
            + ["## 4."]
        )

    def test_writer_reader_roundtrip_and_idempotency(self):
        rows = [
            self._row("2027-01-05", "жкх", "-3500.00"),
            self._row(
                "2027-01-15",
                "зарплата",
                "80000.00",
                typ="INCOME",
                lifecycle="CONFIRMED",
            ),
        ]
        lines = self._lines(rows)
        proposals, skipped = plan.propose_next_month(lines, 2027, 2)
        self.assertEqual(len(proposals), 2)
        self.assertEqual(skipped, [])
        for line in proposals:
            lines = plan.add_plan_line(lines, line)
        self.assertEqual(len(plan.calendar_rows(lines)), 4)
        again, skipped_again = plan.propose_next_month(lines, 2027, 2)
        self.assertEqual(again, [])
        self.assertEqual(len(skipped_again), 2)


class ProlongDialogTest(unittest.TestCase):
    """Построчный проход run_prolong: записать / не переносить; ONEOFF
    не предлагается; публикация подменена (контракт ее проверяет
    отдельно)."""

    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        (self.root / "data").mkdir()
        (self.root / "data" / "model.json").write_text(
            json.dumps({"data_as_of_date": "2027-01-31"}), encoding="utf-8"
        )
        (self.root / "data" / "user_data.md").write_text(
            "\n".join(
                [
                    "## 3. CALENDAR",
                    "| Date | Event | Amount | Type | Lifecycle | Flag | JournalRef | Comment |",
                    "| 2027-01-05 | жкх | -3500.00 | ESSENT | PLANNED |  |  |  |",
                    "| 2027-01-15 | зарплата | 80000.00 | INCOME | CONFIRMED |  |  |  |",
                    "| 2027-01-20 | подарок | -500.00 | ONEOFF | PLANNED |  |  |  |",
                    "## 4.",
                ]
            ),
            encoding="utf-8",
        )

    def test_write_and_skip_per_row(self):
        with mock.patch("builtins.input", side_effect=["", "не переносить"]):
            with mock.patch("plan._publish", return_value=0):
                code = plan.run_prolong(self.root)
        self.assertEqual(code, 0)
        text = (self.root / "data" / "user_data.md").read_text(encoding="utf-8")
        self.assertIn("| 2027-02-05 | жкх | -3500.00 | ESSENT | PLANNED |", text)
        self.assertNotIn("2027-02-15", text)
        self.assertEqual(text.count("зарплата"), 1)


class ConsumeUserCommentTest(unittest.TestCase):
    """Комментарий при исполнении: вопрос всегда, склейка через '; ' в JOURNAL."""

    def _unit(self, user_comment):
        cells = ["2027-02-05", "ЖКХ", "-3500.00", "ESSENT", "PLANNED", "", "", ""]
        return plan.build_fact_line(
            cells,
            date(2027, 2, 1),
            "A-20270201-30",
            "10000.00",
            plan_amount="3500.00",
            user_comment=user_comment,
        )

    def test_user_comment_appended(self):
        comment = cells_of(self._unit("  чек из банка  "))[12]
        self.assertEqual(comment, "план 2027-02-05 'ЖКХ'; чек из банка")

    def test_blank_comment_keeps_autocomment(self):
        comment = cells_of(self._unit("   "))[12]
        self.assertEqual(comment, "план 2027-02-05 'ЖКХ'")

    def _run(self, inputs):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        (root / "data").mkdir()
        src = root / "data" / "user_data.md"
        text = (
            "\n".join(
                [
                    "## 1. JOURNAL",
                    "| ID | Date | Sign | Type | Category | EffCategory | Amount | Period | Start | Balance | Cashback | Ref | Comment |",
                    "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
                    "| A-20261201-01 | 2026-12-01 | - | REG | syn | Еда | 100.00 | | | 900.00 | | | |",
                    "",
                    "## 3. CALENDAR",
                    "| Date | Event | Amount | Type | Lifecycle | Flag | JournalRef | Comment |",
                    "| --- | --- | --- | --- | --- | --- | --- | --- |",
                    "| 2027-01-05 | ЖКХ | -3500.00 | ESSENT | PLANNED | | | |",
                    "",
                    "## 4. MODEL",
                    "| Параметр | Значение |",
                    "| --- | --- |",
                    "",
                ]
            )
            + "\n"
        )
        src.write_text(text, encoding="utf-8")
        before = src.read_bytes()
        out = io.StringIO()
        with mock.patch("builtins.input", side_effect=inputs), mock.patch.object(
            plan, "_publish", return_value=0
        ), contextlib.redirect_stdout(out):
            code = plan.run_consume(root)
        after = src.read_bytes()
        return code, out.getvalue(), before == after, src.read_text(encoding="utf-8")

    def test_dialog_comment_written_to_journal(self):
        code, _out, unchanged, text = self._run(["", "1", "", "1", "квитанция"])
        self.assertEqual(code, 0)
        self.assertFalse(unchanged)
        self.assertIn("квитанция", text)

    def test_exit_word_at_comment_cancels_without_write(self):
        code, _out, unchanged, text = self._run(["", "1", "", "1", "выход"])
        self.assertEqual(code, 1)
        self.assertTrue(unchanged)
        self.assertIn("PLANNED", text)


if __name__ == "__main__":
    unittest.main()
