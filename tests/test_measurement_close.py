"""Тесты закрытия замера и разбора месяца начала: шаг Д.3а."""

import sys
import unittest
from datetime import date
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import confirm  # noqa: E402
import consumption  # noqa: E402
import correct  # noqa: E402
import rollover  # noqa: E402
import schema  # noqa: E402
import view  # noqa: E402

TAG = consumption.PROVISIONAL_TAG


def make_orig(**over):
    cells = [
        "A-20261210-01",
        "2026-12-10",
        "-",
        "STOCK",
        "крем",
        "Уход",
        "1500.00",
        "",
        "",
        "",
        "",
        "",
        f"покупка {TAG}",
    ]
    index = {
        "id": 0,
        "date": 1,
        "sign": 2,
        "type": 3,
        "category": 4,
        "eff_category": 5,
        "amount": 6,
        "period": 7,
        "start": 8,
        "balance": 9,
        "cashback": 10,
        "ref": 11,
        "comment": 12,
    }
    for key, value in over.items():
        cells[index[key]] = value
    return cells


def as_dict(line):
    return dict(zip(schema.JOURNAL_COLUMNS, confirm.fields(line)))


class ResolveStartMonthTest(unittest.TestCase):
    def test_today_month_by_letter_and_words(self):
        today = date(2027, 1, 15)
        for raw in ("т", "Т", " текущий месяц ", "Текущий Месяц"):
            with self.subTest(raw=raw):
                self.assertEqual(correct.resolve_start_month(raw, today), "2027-01")

    def test_year_month_dash_or_dot(self):
        today = date(2027, 1, 15)
        for raw in ("2027-02", "2027.02", "2027-2", "2027.2"):
            with self.subTest(raw=raw):
                self.assertEqual(correct.resolve_start_month(raw, today), "2027-02")

    def test_month_dot_or_dash_year(self):
        today = date(2027, 1, 15)
        for raw in ("02.2027", "2.2027", "02-2027"):
            with self.subTest(raw=raw):
                self.assertEqual(correct.resolve_start_month(raw, today), "2027-02")

    def test_month_name_with_year(self):
        today = date(2027, 1, 15)
        cases = {
            "февраль 2027": "2027-02",
            "февраля 2027": "2027-02",
            "ФЕВРАЛЬ 2027": "2027-02",
            "май 2027": "2027-05",
            "марта 2027": "2027-03",
            "2027 декабрь": "2027-12",
        }
        for raw, expected in cases.items():
            with self.subTest(raw=raw):
                self.assertEqual(correct.resolve_start_month(raw, today), expected)

    def test_full_iso_date_takes_month(self):
        today = date(2027, 1, 15)
        self.assertEqual(correct.resolve_start_month("2027-02-15", today), "2027-02")
        self.assertIsNone(correct.resolve_start_month("2027-02-30", today))

    def test_bare_month_without_year_rejected(self):
        today = date(2027, 1, 15)
        for raw in ("", "   ", "2", "02", "12", "февраль", "февраля", None):
            with self.subTest(raw=raw):
                self.assertIsNone(correct.resolve_start_month(raw, today))

    def test_invalid_month_or_year_shape_rejected(self):
        today = date(2027, 1, 15)
        for raw in (
            "2027-13",
            "2027-00",
            "13.2027",
            "0.2027",
            "02.27",
            "27-02",
            "майся 2027",
            "февраль 27",
        ):
            with self.subTest(raw=raw):
                self.assertIsNone(correct.resolve_start_month(raw, today))


class ResolveMeasureDateTest(unittest.TestCase):
    def test_today_by_letter_and_word(self):
        today = date(2026, 12, 23)
        for raw in ("с", "С", " сегодня "):
            with self.subTest(raw=raw):
                self.assertEqual(correct.resolve_measure_date(raw, today), today)

    def test_exact_iso_date(self):
        self.assertEqual(
            correct.resolve_measure_date("2026-12-10", date(2026, 12, 23)),
            date(2026, 12, 10),
        )

    def test_bad_calendar_day_rejected(self):
        today = date(2026, 12, 23)
        for raw in ("2027-02-30", "2026-13-01", "2026-00-10"):
            with self.subTest(raw=raw):
                self.assertIsNone(correct.resolve_measure_date(raw, today))

    def test_non_iso_rejected(self):
        today = date(2026, 12, 23)
        for raw in ("", "abc", "10.12.2026", "2026-12-1", None):
            with self.subTest(raw=raw):
                self.assertIsNone(correct.resolve_measure_date(raw, today))


class MeasurementFixPairTest(unittest.TestCase):
    def test_stock_pair_dates_period_and_tag_removed(self):
        orig = make_orig()
        rev_line, new_line = correct.measurement_fix_pair(
            orig, "A-20261223-01", "A-20261223-02", "15d", "2026-12-12"
        )
        rev = confirm.fields(rev_line)
        new = confirm.fields(new_line)
        self.assertEqual(rev[2], "+")
        self.assertEqual(rev[6], "1500.00")
        self.assertEqual(rev[7], "")
        self.assertIn(TAG, rev[12])
        self.assertEqual(rev[9], "")
        self.assertEqual(rev[11], "A-20261210-01")
        self.assertEqual(new[2], "-")
        self.assertEqual(new[1], "2026-12-10")
        self.assertEqual(new[6], "1500.00")
        self.assertEqual(new[7], "15d")
        self.assertEqual(new[8], "2026-12-12")
        self.assertEqual(new[9], "")
        self.assertEqual(new[11], "A-20261210-01")
        self.assertNotIn(TAG, new[12])

    def test_rare_pair_month_period_and_start(self):
        orig = make_orig(
            type="RARE", eff_category="Уход", period="", start="", comment=TAG
        )
        _rev_line, new_line = correct.measurement_fix_pair(
            orig, "A-20261223-01", "A-20261223-02", "3m", "2027-02"
        )
        new = confirm.fields(new_line)
        self.assertEqual(new[3], "RARE")
        self.assertEqual(new[7], "3m")
        self.assertEqual(new[8], "2027-02")
        self.assertNotIn(TAG, new[12])

    def test_new_amount_quantized(self):
        orig = make_orig(amount="800")
        _rev_line, new_line = correct.measurement_fix_pair(
            orig, "A-20261223-01", "A-20261223-02", "20d", "2026-12-10"
        )
        self.assertEqual(confirm.fields(new_line)[6], "800.00")

    def test_reverse_keeps_nonempty_old_period(self):
        orig = make_orig(period="45d", start="2026-12-10", comment=f"крем {TAG}")
        rev_line, _new_line = correct.measurement_fix_pair(
            orig, "A-20261223-01", "A-20261223-02", "30d", "2026-12-11"
        )
        rev = confirm.fields(rev_line)
        self.assertEqual(rev[7], "45d")
        self.assertEqual(rev[8], "2026-12-10")


class MeasurementPairKernelTest(unittest.TestCase):
    def test_orig_and_reverse_excluded_new_active(self):
        orig_line = entry_line(make_orig())
        rev_line, new_line = correct.measurement_fix_pair(
            make_orig(), "A-20261223-01", "A-20261223-02", "10d", "2026-12-15"
        )
        dicts = [as_dict(orig_line), as_dict(rev_line), as_dict(new_line)]
        excluded = consumption.correction_excluded_ids(dicts)
        self.assertIn("A-20261210-01", excluded)
        self.assertIn("A-20261223-01", excluded)
        self.assertNotIn("A-20261223-02", excluded)

    def test_view_moves_row_from_provisional_to_confirmed(self):
        orig_dict = as_dict(entry_line(make_orig()))
        _prov_before, conf_before = view.split_period_rows([orig_dict])
        self.assertEqual(len(conf_before), 0)

        rev_line, new_line = correct.measurement_fix_pair(
            make_orig(), "A-20261223-01", "A-20261223-02", "10d", "2026-12-15"
        )
        dicts = [orig_dict, as_dict(rev_line), as_dict(new_line)]
        prov_after, conf_after = view.split_period_rows(dicts)
        self.assertEqual(prov_after, [])
        self.assertEqual([r["id"] for r in conf_after], ["A-20261223-02"])
        self.assertFalse(consumption.is_provisional(conf_after[0]))
        self.assertEqual(
            rollover._provisional_items(
                dicts, {}, consumption.correction_excluded_ids(dicts), {}
            ),
            [],
        )

    def test_official_forecast_drawdown_only_on_new_dates(self):
        orig_dict = as_dict(entry_line(make_orig()))
        rev_line, new_line = correct.measurement_fix_pair(
            make_orig(), "A-20261223-01", "A-20261223-02", "10d", "2026-12-15"
        )
        dicts = [orig_dict, as_dict(rev_line), as_dict(new_line)]
        items = consumption.active_prepaid(
            dicts, {}, date(2026, 12, 10), date(2027, 1, 31)
        )
        self.assertEqual(len(items), 1)
        item = items[0]
        self.assertEqual(item["amount"], Decimal("1500.00"))
        self.assertEqual(item["period"], 10)
        self.assertEqual(item["cover_start"], date(2026, 12, 15))
        self.assertEqual(item["cover_end"], date(2026, 12, 24))

        before = consumption.prepaid_drawdown(items, date(2026, 12, 14))
        inside = consumption.prepaid_drawdown(items, date(2026, 12, 15))
        after = consumption.prepaid_drawdown(items, date(2026, 12, 25))
        self.assertEqual(sum(before.values()), Decimal("0"))
        self.assertEqual(sum(inside.values()), Decimal("150"))
        self.assertEqual(sum(after.values()), Decimal("0"))


def entry_line(cells):
    return (
        f"| {cells[0]} | {cells[1]} | {cells[2]} | {cells[3]} | {cells[4]} "
        f"| {cells[5]} | {cells[6]} | {cells[7]} | {cells[8]} | {cells[9]} "
        f"| {cells[10]} | {cells[11]} | {cells[12]} |"
    )


if __name__ == "__main__":
    unittest.main()
