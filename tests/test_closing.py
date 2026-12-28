"""Команда закрытия месяца: запись норм и решения, отказ до записи,
идемпотентность, журнал не меняется. Синтетика во временном каталоге
[D-014 (песочница)].
"""

import contextlib
import io
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import closing  # noqa: E402
import confirm  # noqa: E402
import consumption  # noqa: E402
import convert_user  # noqa: E402
import dates  # noqa: E402
import messages  # noqa: E402
import rollover  # noqa: E402

JOURNAL_ROWS = [
    "| A-20260910-01|2026-09-10|-|REG|syn|Еда|100.00| | |1000.00| | | |",
    "| A-20260930-01|2026-09-30|+|INFO|balance_confirmation|-|0.00| | |1000.00| | | |",
    "| A-20261010-01|2026-10-10|-|REG|syn|Еда|100.00| | |900.00| | | |",
    "| A-20261031-01|2026-10-31|+|INFO|balance_confirmation|-|0.00| | |900.00| | | |",
    "| A-20261110-01|2026-11-10|-|REG|syn|Еда|100.00| | |800.00| | | |",
    "| A-20261130-01|2026-11-30|+|INFO|balance_confirmation|-|0.00| | |800.00| | | |",
]


def source(months="2026-09,2026-10", high=False, decisions=True):
    lines = [
        "## 1. JOURNAL",
        "| ID|Date|Sign|Type|Category|EffCategory|Amount|Period|Start|Balance|Cashback|Ref|Comment|",
        "| ---|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    lines += JOURNAL_ROWS
    lines += [
        "",
        "## 4. MODEL",
        "",
        "### 4.1. Параметры",
        "| Parameter|Value|",
        "| ---|---|",
        "| DataAsOfDate|2026-12-06|",
        "| L_norm|100|",
        "| L_norm_food|100|",
        "| L_norm_household|0|",
        "| L_norm_health|0|",
        "| L_norm_care|0|",
        f"| LnormCompletedFullMonths|{months}|",
        "",
        "### 4.2. Слой D - открытые проблемы",
        "| ID|Opened|Event|Class|Severity|Status|Action|Due|Resolution|",
        "| ---|---|---|---|---|---|---|---|---|",
    ]
    if high:
        lines.append("| D-001|2026-12-01|расхождение|CASH|HIGH|OPEN|проверить|||")
    if decisions:
        lines += [
            "",
            "### 4.3. Решения модели",
            "| ID|Area|Decision|Effect|",
            "| ---|---|---|---|",
        ]
    lines += [
        "",
        "=== END USER DATA ===",
    ]
    return "\n".join(lines) + "\n"


class CloseMonthCommandTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / "data").mkdir()
        self.src = self.root / "data" / "user_data.md"

    def _run(self, text, answer=True):
        self.src.write_text(text, encoding="utf-8")
        before = self.src.read_bytes()
        out = io.StringIO()
        with mock.patch.object(
            closing.cli, "choose", return_value=answer
        ), mock.patch.object(
            closing.publication, "publish", return_value=0
        ), contextlib.redirect_stdout(
            out
        ):
            code = closing.run_close_month(self.root)
        return code, out.getvalue(), self.src.read_bytes() == before

    def _parsed(self):
        return convert_user.parse_user_data(self.src.read_text(encoding="utf-8"))

    def test_closes_month_and_writes_norm(self):
        code, out, unchanged = self._run(source())
        self.assertEqual(code, 0)
        self.assertFalse(unchanged)
        journal, _c, _cr, params, _rf, _open = self._parsed()
        self.assertEqual(params["LnormCompletedFullMonths"], "2026-09,2026-10,2026-11")
        self.assertEqual(params["L_norm_food"], "100.00")
        self.assertEqual(
            [r["date"] for r in journal],
            [r.split("|")[2].strip() for r in JOURNAL_ROWS],
        )
        self.assertIn("2026-11", out)

    def test_decision_record_written(self):
        self._run(source())
        records = confirm.decision_records(
            self.src.read_text(encoding="utf-8").splitlines()
        )
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["Area"], "L_norm")
        self.assertIn("2026-11", records[0]["Decision"])

    def test_missing_decisions_section_keeps_delta(self):
        """Файл без user_data.md MODEL 4.3 легален [R-DATA-02]: дельта обязана быть записана."""
        code, out, _unchanged = self._run(source(decisions=False))
        self.assertEqual(code, 0)
        self.assertIn("Создан раздел", out)
        records = confirm.decision_records(
            self.src.read_text(encoding="utf-8").splitlines()
        )
        self.assertEqual(len(records), 1)
        self.assertIn("2026-11", records[0]["Decision"])

    def test_open_high_writes_nothing(self):
        code, out, unchanged = self._run(source(high=True))
        self.assertEqual(code, 1)
        self.assertTrue(unchanged)
        self.assertIn("D-001", out)

    def test_nothing_to_close(self):
        code, out, unchanged = self._run(source(months="2026-09,2026-10,2026-11"))
        self.assertEqual(code, 0)
        self.assertTrue(unchanged)
        self.assertIn("Закрывать нечего", out)

    def test_cancel_writes_nothing(self):
        code, _out, unchanged = self._run(source(), answer=False)
        self.assertEqual(code, 1)
        self.assertTrue(unchanged)

    def test_repeat_run_is_idempotent(self):
        self._run(source())
        once = self.src.read_bytes()
        code, out, unchanged = self._run(once.decode("utf-8"))
        self.assertEqual(code, 0)
        self.assertTrue(unchanged)
        self.assertIn("Закрывать нечего", out)

    def test_provisional_component_has_low_confidence_in_plan(self):
        """D-065 (provisional входит в L_fact): оценочный компонент помечен в отчете."""
        text = source().replace(
            "| A-20261110-01|2026-11-10|-|REG|syn|Еда|100.00| | |800.00| | | |",
            (
                "| A-20261110-01|2026-11-10|-|STOCK|syn|Еда|3000.00|30d|"
                "2026-11-10|800.00| | |закупка [provisional-period]|"
            ),
        )

        code, out, _unchanged = self._run(text)

        self.assertEqual(code, 0)
        self.assertTrue(
            any(
                "Еда" in line and "low-confidence" in line for line in out.splitlines()
            ),
            out,
        )


class DeviationReportTest(unittest.TestCase):
    """Экран плана закрытия: сводка отклонений - один блок на весь экран.

    Очередь закрытия идет по месяцам, отклонения факта от нормы считаются
    заново после каждого месяца, а окна калибровки пересекаются. Сводка
    печатается один раз: один заголовок, каждая отклонившаяся корзина -
    одной строкой, разъяснение - один раз и о разбросе, а не об ошибке
    учета.
    """

    JOURNAL_ROWS = [
        "| A-20260910-01|2026-09-10|-|REG|syn|Еда|300.00| | |700.00| | | |",
        "| A-20260930-01|2026-09-30|+|INFO|balance_confirmation|-|0.00| | |700.00| | | |",
        "| A-20261010-01|2026-10-10|-|REG|syn|Еда|500.00| | |200.00| | | |",
        "| A-20261031-01|2026-10-31|+|INFO|balance_confirmation|-|0.00| | |200.00| | | |",
    ]

    def _report(self):
        lines = [
            "## 1. JOURNAL",
            "| ID|Date|Sign|Type|Category|EffCategory|Amount|Period|Start|Balance|Cashback|Ref|Comment|",
            "| ---|---|---|---|---|---|---|---|---|---|---|---|---|",
        ]
        lines += self.JOURNAL_ROWS
        lines += [
            "",
            "## 4. MODEL",
            "",
            "### 4.1. Параметры",
            "| Parameter|Value|",
            "| ---|---|",
            "| DataAsOfDate|2026-11-02|",
            "| L_norm|100|",
            "| L_norm_food|100|",
            "| L_norm_household|0|",
            "| L_norm_health|0|",
            "| L_norm_care|0|",
            "| LnormCompletedFullMonths||",
            "",
            "### 4.2. Слой D - открытые проблемы",
            "| ID|Opened|Event|Class|Severity|Status|Action|Due|Resolution|",
            "| ---|---|---|---|---|---|---|---|---|",
            "",
            "### 4.3. Решения модели",
            "| ID|Area|Decision|Effect|",
            "| ---|---|---|---|",
            "",
            "=== END USER DATA ===",
        ]
        journal, _cal, _cred, params, rollforward, open_d = (
            convert_user.parse_user_data("\n".join(lines) + "\n")
        )
        model = convert_user.build_model_json(params, rollforward)
        as_of = dates.data_as_of_date(model, journal)
        plan = rollover.close_plan(journal, open_d, model, as_of)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            closing._show_plan(plan)
        return out.getvalue()

    def test_report_printed_once(self):
        text = self._report()
        food = consumption.LABELS["COMP_FOOD"]
        self.assertEqual(text.count(messages.CLOSE_DEVIATION_TITLE), 1)
        self.assertEqual(text.count(f"2026-09 {food}: факт"), 1)
        self.assertEqual(text.count(f"2026-10 {food}: факт"), 1)
        self.assertEqual(text.count(messages.CLOSE_DEVIATION_ADVICE), 1)


if __name__ == "__main__":
    unittest.main()
