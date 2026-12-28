"""Г.2 'досрочка': контроль безопасного максимума, строка DEBT-факта,
райтер CONF-замены."""

import io
import unittest
from datetime import date
from decimal import Decimal
from unittest import mock
from contextlib import redirect_stdout

import confirm
import prepay


class CheckPrepayTest(unittest.TestCase):
    """spec:prepay-plan: сумма в пределах максимума - без предупреждения;
    превышение - предупреждение с переспросом [D-048 (переспрос "записать?")]."""

    def test_below_max_ok(self):
        self.assertTrue(prepay.check_prepay(Decimal("100"), Decimal("500")))

    def test_equal_max_ok(self):
        self.assertTrue(prepay.check_prepay(Decimal("500"), Decimal("500")))

    def test_above_max_warns(self):
        self.assertFalse(prepay.check_prepay(Decimal("501"), Decimal("500")))


class BuildPrepayLineTest(unittest.TestCase):
    """Строка досрочки - тот же формат spec:journal-columns, что у платежа через 'исполнено'."""

    def test_line_format(self):
        line = prepay.build_prepay_line(
            "A-20261118-01", "2026-11-18", Decimal("1000.00"), "7141.88"
        )
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        self.assertEqual(cells[0], "A-20261118-01")
        self.assertEqual(cells[2], "-")
        self.assertEqual(cells[3], "DEBT")
        self.assertEqual(cells[4], "Кредиты")
        self.assertEqual(cells[6], "1000.00")
        self.assertEqual(cells[9], "6141.88")
        self.assertEqual(cells[12], "досрочное погашение")

    def test_balance_math(self):
        line = prepay.build_prepay_line(
            "A-20261118-02", "2026-11-18", Decimal("100.00"), "150.00"
        )
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        self.assertEqual(cells[9], "50.00")


class RemoveTodayConfTest(unittest.TestCase):
    """Писарь CONF-замены: сегодняшний CONF изымается, остальное цело."""

    def test_conf_removed(self):
        conf = (
            "| A-20261118-CONF | 2026-11-18 | + | INFO | balance_confirmation "
            "| - | 0.00 | | | 100.00 | | | x |"
        )
        lines = ["## 1.", conf, "## 2."]
        journal = confirm.journal_rows(lines)
        result, removed = confirm.remove_today_conf(lines, journal, date(2026, 11, 18))
        self.assertEqual(removed, conf)
        self.assertNotIn(conf, result)

    def test_no_conf_keeps_lines(self):
        row = (
            "| A-20261118-01 | 2026-11-18 | - | REG | еда | - | 50.00 "
            "| | | 50.00 | | | |"
        )
        lines = ["## 1.", row, "## 2."]
        journal = confirm.journal_rows(lines)
        result, removed = confirm.remove_today_conf(lines, journal, date(2026, 11, 18))
        self.assertIsNone(removed)
        self.assertEqual(result, lines)


class AskOverMaxTest(unittest.TestCase):
    """Переспрос при превышении [D-038 (переспрос поведением)]: [да] пишет, [нет] и
    [выход] отменяют, мусор спрашивается снова - из команды не выбрасывает."""

    def test_word_back_means_refusal(self):
        """Страж точки src/prepay.py: подтверждение сверх максимума.
        'отмена' - отказ [False], как и 'нет'; пустой ввод канону
        не принадлежит и по-прежнему идет на переспрос.
        """
        self.assertFalse(self._ask(["отмена"]))

    def _ask(self, inputs):
        with mock.patch("builtins.input", side_effect=inputs), redirect_stdout(
            io.StringIO()
        ):
            return prepay.ask_over_max(Decimal("1000"), Decimal("500"))

    def test_yes(self):
        self.assertTrue(self._ask(["да"]))

    def test_no_cancels(self):
        self.assertFalse(self._ask(["нет"]))

    def test_exit_cancels(self):
        self.assertFalse(self._ask(["выход"]))

    def test_garbage_asks_again(self):
        self.assertTrue(self._ask(["мусор", "да"]))
