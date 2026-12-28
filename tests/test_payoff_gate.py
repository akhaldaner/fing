"""Подтверждение остатка кредита перед досрочкой [user_data.md MODEL 4.5, R-CREDIT-03,
spec:hard-gates HG-06]: ридер подтверждений, страж затронутых водопадом кредитов,
отказ до записи, запись user_data.md MODEL 4.5 в первом снимке. Синтетика во временном
каталоге, живые data/ не трогаются [D-014 (песочница)].
"""

import contextlib
import io
import sys
import tempfile
import unittest
from datetime import date
from decimal import Decimal
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import dates  # noqa: E402
import debt  # noqa: E402
import prepay  # noqa: E402
import update  # noqa: E402

JOURNAL = [
    "## 1. JOURNAL",
    "| ID|Date|Sign|Type|Category|EffCategory|Amount|Period|Start|Balance|Cashback|Ref|Comment|",
    "| ---|---|---|---|---|---|---|---|---|---|---|---|---|",
    "| A-20261201-01|2026-12-01|-|REG|synfood|Еда|100.00| | |50000.00| | | |",
]
CREDITS = [
    "## 2. CREDITS",
    "| No|Balance|Payment|Rate|NextPaymentDate|EndDate|PrepayEffect|Status|Comment|",
    "| ---|---|---|---|---|---|---|---|---|",
    "| 1 в очереди|8000.00|1000.00|20%|2026-12-16|2027-12-16|TERM_REDUCTION|ACTIVE|-|",
    "| 2 в очереди|5000.00|500.00|15%|2026-12-16|2027-06-16|TERM_REDUCTION|ACTIVE|-|",
]
PAYOFF_HEADER = [
    "",
    "## 4. MODEL",
    "",
    "### 4.1. Параметры",
    "| Parameter|Value|",
    "| ---|---|",
    "| DebtFreshness|FRESH|",
    "| DebtAsOfDate|2026-12-01|",
    "",
    "### 4.5. Per-loan payoff confirmations",
    "| LoanNo|PayoffAmount|EffectiveDate|ConfirmedAt|Source|Status|",
    "| ---|---|---|---|---|---|",
]
TAIL = ["", "=== END USER DATA ==="]


def payoff_row(name, amount, status="CONFIRMED"):
    """Строка подтверждения - формат user_data.md MODEL 4.5."""
    return f"| {name}|{amount}|2026-12-01|2026-12-01|сверка с банком|{status}|"


class PayoffConfirmedTest(unittest.TestCase):
    """Ридер user_data.md MODEL 4.5: только CONFIRMED, суммы Decimal."""

    def test_confirmed_row_read(self):
        lines = PAYOFF_HEADER + [payoff_row("1 в очереди", "8000.00")] + TAIL
        self.assertEqual(
            debt.payoff_confirmed(lines), {"1 в очереди": Decimal("8000.00")}
        )

    def test_other_status_ignored(self):
        lines = PAYOFF_HEADER + [payoff_row("1 в очереди", "8000.00", "PENDING")]
        self.assertEqual(debt.payoff_confirmed(lines), {})

    def test_no_section_returns_empty(self):
        self.assertEqual(debt.payoff_confirmed(CREDITS), {})

    def test_bad_amount_skipped(self):
        lines = PAYOFF_HEADER + [payoff_row("1 в очереди", "мусор")] + TAIL
        self.assertEqual(debt.payoff_confirmed(lines), {})


class UnconfirmedPayoffsTest(unittest.TestCase):
    """HG-06: проверяется каждый кредит, которого коснулся водопад."""

    def test_spillover_to_unconfirmed_named(self):
        lines = CREDITS + PAYOFF_HEADER + [payoff_row("1 в очереди", "8000.00")]
        _after, log = debt.apply_payoff(lines, Decimal("10000.00"))
        self.assertEqual(len(log), 2)
        self.assertEqual(debt.unconfirmed_payoffs(lines, log), ["2 в очереди"])

    def test_all_confirmed_empty(self):
        lines = (
            CREDITS
            + PAYOFF_HEADER
            + [
                payoff_row("1 в очереди", "8000.00"),
                payoff_row("2 в очереди", "5000.00"),
            ]
        )
        _after, log = debt.apply_payoff(lines, Decimal("10000.00"))
        self.assertEqual(debt.unconfirmed_payoffs(lines, log), [])

    def test_zero_paid_ignored(self):
        log = [("1 в очереди", Decimal("0"), Decimal("8000.00"))]
        self.assertEqual(debt.unconfirmed_payoffs(CREDITS, log), [])


class WriterToleranceTest(unittest.TestCase):
    """Писарь user_data.md MODEL 4.5 на файле без подблока: исходник цел, не падение."""

    def test_missing_section_unchanged(self):
        lines = CREDITS + ["", "## 4. MODEL", "### 4.1. Параметры"]
        self.assertEqual(debt.payoff_confirmations_edit(lines, "2026-12-02"), lines)


class PrepayGateTest(unittest.TestCase):
    """Отказ до записи: файл не тронут, назван неподтвержденный кредит."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / "data").mkdir()
        self.src = self.root / "data" / "user_data.md"

    def _run(self, lines, inputs):
        self.src.write_text("\n".join(lines) + "\n", encoding="utf-8")
        before = self.src.read_bytes()
        ctx = {
            "as_of": date(2026, 12, 1),
            "em_active": False,
            "horizon": dates.Horizon(date(2026, 12, 31), date(2026, 12, 31), False),
            "open_d": [],
            "h_emergency": date(2026, 12, 31),
            "worksheet": [{"date": "2026-12-01", "day_min": Decimal("90000")}],
            "pillow_target": Decimal("20000"),
            "credits": [
                {"no": "1 в очереди", "balance": "8000.00", "rate": "20%", "status": "ACTIVE"},
                {"no": "2 в очереди", "balance": "5000.00", "rate": "15%", "status": "ACTIVE"},
            ],
            "has_debts": True,
        }
        model = {
            "debt_freshness": "FRESH",
            "balance_scope": "CONFIRMED",
            "debt_as_of_date": "2026-12-01",
        }
        out = io.StringIO()
        with mock.patch.object(
            prepay, "load_tables", return_value=(model, [], [], [])
        ), mock.patch.object(
            prepay.confirm, "read_open_d", return_value=[]
        ), mock.patch.object(
            prepay.dashboard, "gather", return_value=ctx
        ), mock.patch(
            "builtins.input", side_effect=inputs
        ), mock.patch(
            "publication.publish", return_value=0
        ) as publish, contextlib.redirect_stdout(out):
            code = prepay.run(self.root)
        self.publish = publish
        return code, out.getvalue(), self.src.read_bytes() == before

    def test_refuses_on_decline_and_keeps_file(self):
        lines = (
            JOURNAL
            + CREDITS
            + PAYOFF_HEADER
            + [payoff_row("1 в очереди", "8000.00")]
            + TAIL
        )
        code, out, unchanged = self._run(lines, ["н"])
        self.assertEqual(code, 1)
        self.assertTrue(unchanged)
        self.publish.assert_not_called()
        self.assertIn("План внесения по очереди:", out)

    def test_writes_when_user_confirms_facts(self):
        """Публикация после пишущей команды: факт банка в DEBT, портфель в STALE."""
        lines = JOURNAL + CREDITS + PAYOFF_HEADER + TAIL
        code, _out, unchanged = self._run(lines, ["д", "8100", "5000", "д"])
        self.assertEqual(code, 0)
        self.assertFalse(unchanged)
        text = self.src.read_text(encoding="utf-8")
        self.assertIn("STALE", text)
        self.publish.assert_called_once_with(self.root)
        debt_count = sum(
            1
            for line in text.splitlines()
            if line.strip().startswith("|")
            and len(line.strip().strip("|").split("|")) >= 13
            and line.strip().strip("|").split("|")[3].strip() == "DEBT"
        )
        self.assertEqual(debt_count, 2)


class FirstSnapshotTest(unittest.TestCase):
    """Первый снимок обнови заполняет user_data.md MODEL 4.5 по активным кредитам."""

    def test_first_snapshot_writes_payoff(self):
        lines = (
            JOURNAL
            + CREDITS
            + [
                "",
                "## 4. MODEL",
                "",
                "### 4.1. Параметры",
                "| Parameter|Value|",
                "| ---|---|",
                "| DebtFreshness|STALE|",
                "",
                "### 4.5. Per-loan payoff confirmations",
                "| LoanNo|PayoffAmount|EffectiveDate|ConfirmedAt|Source|Status|",
                "| ---|---|---|---|---|---|",
            ]
            + TAIL
        )
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        (root / "data").mkdir()
        src = root / "data" / "user_data.md"
        src.write_text("\n".join(lines) + "\n", encoding="utf-8")
        with mock.patch(
            "builtins.input", side_effect=["", "8000", "", "5000", "", "1"]
        ), mock.patch(
            "publication.publish", return_value=0
        ), contextlib.redirect_stdout(
            io.StringIO()
        ):
            code = update._run_update(root)
        self.assertEqual(code, 0)
        confirmed = debt.payoff_confirmed(src.read_text(encoding="utf-8").splitlines())
        self.assertEqual(
            confirmed,
            {"1 в очереди": Decimal("8000.00"), "2 в очереди": Decimal("5000.00")},
        )


if __name__ == "__main__":
    unittest.main()
