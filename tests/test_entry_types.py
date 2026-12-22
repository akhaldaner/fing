"""Тесты выбора типа покупки по сущности потребления и проверки периода."""

import contextlib
import io
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]  # корень проекта (папка fing)
sys.path.insert(0, str(ROOT / "src"))  # чтобы видеть модули src/

import confirm  # noqa: E402
import entry  # noqa: E402
import messages  # noqa: E402


class ResolveUnitPeriodTest(unittest.TestCase):
    def test_bare_number_and_matching_suffix_accepted(self):
        self.assertEqual(entry.resolve_unit_period("45", "d", 4), "45d")
        self.assertEqual(entry.resolve_unit_period("45д", "d", 4), "45d")
        self.assertEqual(entry.resolve_unit_period("45d", "d", 4), "45d")
        self.assertEqual(entry.resolve_unit_period("3м", "m", 1, 60), "3m")
        self.assertEqual(entry.resolve_unit_period("3", "m", 1, 60), "3m")

    def test_wrong_unit_rejected(self):
        self.assertIsNone(entry.resolve_unit_period("3м", "d", 4))
        self.assertIsNone(entry.resolve_unit_period("45m", "d", 4))
        self.assertIsNone(entry.resolve_unit_period("21д", "m", 1, 60))

    def test_min_days_bound_enforced(self):
        self.assertIsNone(entry.resolve_unit_period("3", "d", 4))
        self.assertIsNone(entry.resolve_unit_period("0", "d", 4))
        self.assertEqual(entry.resolve_unit_period("4", "d", 4), "4d")

    def test_max_months_bound_enforced(self):
        self.assertIsNone(entry.resolve_unit_period("61", "m", 1, 60))
        self.assertIsNone(entry.resolve_unit_period("0", "m", 1, 60))
        self.assertEqual(entry.resolve_unit_period("60", "m", 1, 60), "60m")

    def test_long_days_have_no_cap_and_no_rounding(self):
        self.assertEqual(entry.resolve_unit_period("75", "d", 4), "75d")
        self.assertEqual(entry.resolve_unit_period("100", "d", 4), "100d")

    def test_fraction_garbage_empty_rejected(self):
        for bad in ("4.5", "abc", "", "  "):
            self.assertIsNone(entry.resolve_unit_period(bad, "d", 4))


class TypeMenuByEntityTest(unittest.TestCase):
    def test_menu_first_four_labels_and_values(self):
        self.assertEqual(
            [label for _a, label, _v in entry.TYPE_MENU[:4]],
            [
                "Повседневные расходы",
                "Постепенное потребление",
                "Месячные контракты",
                "Разовая особая трата",
            ],
        )
        self.assertEqual(
            [value for _a, _l, value in entry.TYPE_MENU[:4]],
            ["REG", "STOCK", "RARE", "ONEOFF"],
        )
        self.assertNotIn("PREPAID", [v for _a, _l, v in entry.TYPE_MENU])
        self.assertNotIn("PREPAID", entry.TYPE_ALIASES.values())
        self.assertNotIn("ESSENT", [v for _a, _l, v in entry.TYPE_MENU])
        income_labels = [label for _a, label, v in entry.TYPE_MENU if v == "INCOME"]
        self.assertEqual(income_labels, ["Внеплановый доход"])
        self.assertEqual(messages.ENTRY_TYPE_INCOME, "Доход")

    def test_ask_type_numbers_one_to_four(self):
        out = io.StringIO()
        got = []
        for key in ("1", "2", "3", "4"):
            with mock.patch(
                "builtins.input", return_value=key
            ), contextlib.redirect_stdout(out):
                got.append(entry.ask_type())
        self.assertEqual(got, ["REG", "STOCK", "RARE", "ONEOFF"])

    def test_resolve_type_aliases_consistent(self):
        self.assertEqual(entry.resolve_type("расход"), "REG")
        self.assertEqual(entry.resolve_type("постепенное"), "STOCK")
        self.assertEqual(entry.resolve_type("закупка"), "STOCK")
        self.assertEqual(entry.resolve_type("месячные"), "RARE")
        self.assertEqual(entry.resolve_type("контракты"), "RARE")
        self.assertEqual(entry.resolve_type("разовая"), "ONEOFF")
        self.assertIsNone(entry.resolve_type("спам"))


class EntryPeriodDialogTest(unittest.TestCase):
    def _make_root(self):
        from datetime import date, timedelta

        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        data = root / "data"
        data.mkdir(parents=True)
        last_day = (date.today() - timedelta(days=5)).isoformat()
        last_id = f"A-{last_day.replace('-', '')}-01"
        lines = [
            "# Синтетика",
            "",
            "## 1. ЖУРНАЛ",
            "| ID | Date | Sign | Type | Category | EffCategory | Amount | Period | Start | Balance | Cashback | Ref | Comment |",
            "|---|---|---|---|---|---|---|---|---|---|---|---|---|",
            f"| {last_id} | {last_day} | + | INCOME | зарплата | - | 10000.00 |  |  | 10000.00 |  |  |  |",
            "",
            "## 2. КАЛЕНДАРЬ",
            "",
        ]
        (data / "user_data.md").write_text("\n".join(lines), encoding="utf-8")
        (data / "model.json").write_text("{}", encoding="utf-8")
        return root

    def _run(self, inputs, component="COMP_CARE", category="крем"):
        root = self._make_root()
        src = root / "data" / "user_data.md"
        before = src.read_text(encoding="utf-8")
        out = io.StringIO()
        with mock.patch("builtins.input", side_effect=inputs), mock.patch(
            "entry.ask_category", return_value=(category, component)
        ), mock.patch("entry.publication.publish", return_value=0), mock.patch(
            "confirm.ask_cash_check", return_value=(None, None)
        ), contextlib.redirect_stdout(
            out
        ):
            code = entry.run(root)
        return code, before, src.read_text(encoding="utf-8"), out.getvalue()

    def _last_cells(self, text):
        return confirm.fields(confirm.journal_rows(text.splitlines())[-1])

    def test_stock_item_writes_days_exactly_75(self):
        code, _b, text, _o = self._run(["2", "", "5000", "с", "75", "тест"])
        self.assertEqual(code, 0)
        cells = self._last_cells(text)
        self.assertEqual(cells[3], "STOCK")
        self.assertEqual(cells[7], "75d")

    def test_stock_bad_periods_reprompt_without_cancel(self):
        code, _b, text, out = self._run(
            ["2", "", "1000", "с", "0", "abc", "3м", "100", "тест"]
        )
        self.assertEqual(code, 0)
        self.assertEqual(self._last_cells(text)[7], "100d")
        self.assertEqual(out.count(messages.PERIOD_DAYS_BAD), 3)

    def test_rare_item_months_bounds_and_no_days(self):
        code, _b, text, out = self._run(
            ["3", "", "1500", "с", "3д", "61", "0", "3", "тест"]
        )
        self.assertEqual(code, 0)
        cells = self._last_cells(text)
        self.assertEqual(cells[3], "RARE")
        self.assertEqual(cells[7], "3m")
        self.assertEqual(out.count(messages.PERIOD_MONTHS_BAD), 3)

    def test_exit_word_at_period_cancels_without_write(self):
        code, before, after, _o = self._run(["2", "", "1000", "с", "выход"])
        self.assertEqual(code, 1)
        self.assertEqual(after, before)

    def test_cash_check_still_day_to_day_for_stock(self):
        from datetime import date, timedelta

        yesterday = (date.today() - timedelta(days=1)).isoformat()
        inputs = ["2", yesterday, "1000", "с", "100", "тест"]
        with mock.patch("confirm.ask_cash_check", return_value=(None, None)) as cash:
            root = self._make_root()
            out = io.StringIO()
            with mock.patch("builtins.input", side_effect=inputs), mock.patch(
                "entry.ask_category", return_value=("крем", "COMP_CARE")
            ), mock.patch(
                "entry.publication.publish", return_value=0
            ), contextlib.redirect_stdout(out):
                code = entry.run(root)
        self.assertEqual(code, 0)
        self.assertFalse(cash.called)