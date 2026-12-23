"""Тесты подписи жизни и переноса суммы доступного лимита в блок конвертов."""

import io
import sys
import unittest
from contextlib import redirect_stdout
from datetime import date
from decimal import Decimal
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import dashboard  # noqa: E402

EXPECTED_TOTAL = "Доступно до дохода ≈ 2 884 ₽ на 7 дней."


def make_ctx():
    return {
        "available": Decimal("4000.20"),
        "income_date": date(2026, 12, 30),
        "start": date(2026, 12, 24),
        "target_floor": Decimal("1000"),
        "caps": [
            {
                "start": date(2026, 12, 24),
                "end": date(2026, 12, 30),
                "daily_cap_floor": Decimal("412"),
            }
        ],
        "sim": {"passed": True},
        "em_active": True,
    }


def make_plan():
    return {
        "obligations": Decimal("1115.00"),
        "living": Decimal("9642.28"),
    }


def make_model():
    return {"pil_critical": "1000"}


SPLIT_SHORT = {
    "needed": Decimal("10757.28"),
    "left": Decimal("-6757.08"),
    "status": "missing",
    "free": Decimal("0"),
}


class SummaryLabelAndTotalTest(unittest.TestCase):
    def test_living_label_without_brackets(self):
        out = io.StringIO()
        with mock.patch.object(
            dashboard, "envelope_split", return_value=SPLIT_SHORT
        ), redirect_stdout(out):
            dashboard.print_envelope_block(make_ctx(), make_model(), make_plan(), None)
        text = out.getvalue()
        self.assertIn("На жизнь по норме", text)
        self.assertNotIn("На жизнь [", text)

    def test_total_line_once_and_right_after_envelope_rows(self):
        ctx = make_ctx()
        out = io.StringIO()
        with mock.patch.object(
            dashboard, "envelope_split", return_value=SPLIT_SHORT
        ), redirect_stdout(out):
            dashboard.print_envelope_block(ctx, make_model(), make_plan(), None)
            dashboard.print_emergency_instructions(ctx)
        text = out.getvalue()
        self.assertEqual(text.count(EXPECTED_TOTAL), 1)
        self.assertIn("\n  Доступно до дохода ≈ 2 884 ₽ на 7 дней.", text)
        short_pos = text.index("Не хватает")
        total_pos = text.index(EXPECTED_TOTAL)
        daily_limit_pos = text.index("Не больше 412")
        self.assertTrue(short_pos < total_pos < daily_limit_pos)

    def test_total_line_not_shown_when_limit_unavailable(self):
        ctx_fail = make_ctx()
        ctx_fail["sim"]["passed"] = False
        ctx_plain = make_ctx()
        ctx_plain["em_active"] = False

        for ctx in (ctx_fail, ctx_plain):
            out = io.StringIO()
            with mock.patch.object(
                dashboard, "envelope_split", return_value=SPLIT_SHORT
            ), redirect_stdout(out):
                dashboard.print_envelope_block(ctx, make_model(), make_plan(), None)
                if ctx["em_active"]:
                    dashboard.print_emergency_instructions(ctx)
            self.assertNotIn("Доступно до дохода", out.getvalue())


if __name__ == "__main__":
    unittest.main()
