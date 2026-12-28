"""Тесты Фазы А.4 для src/correct.py: reverse+new и RECLASS [spec:scn-correction-reverse-new-net-and-ref, 21, 36]."""

import contextlib
import io
import sys
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]  # корень проекта (папка fing)
sys.path.insert(0, str(ROOT / "src"))  # чтобы видеть модули src/

import confirm  # noqa: E402
import correct  # noqa: E402
import entry  # noqa: E402
from unittest.mock import MagicMock, patch  # noqa: E402

# Исходная операция: REG −1500 ₽ 'Еда' 10.01.2027, баланс после нее 10000.
ORIG = [
    "SYN-001",
    "2027-01-10",
    "-",
    "REG",
    "synfood",
    "Еда",
    "1500.00",
    "",
    "",
    "10000.00",
    "",
    "",
    "покупка",
]


def cells(line):
    """Ячейки собранной строки."""
    return confirm.fields(line)


class ReverseNewTest(unittest.TestCase):
    """spec:scn-correction-reverse-new-net-and-ref: корректировка по ID - reverse+new, нетто корректный, Ref указан."""

    def test_reverse_negates_original(self):
        """reverse: противоположный знак, те же тип/сумма/дата,
        Ref на исходную, Balance пустой."""
        rev = cells(correct.reverse_line(ORIG, "SYN-C1"))
        self.assertEqual(rev[0], "SYN-C1")
        self.assertEqual(rev[1], "2027-01-10")  # экономическая дата исходной
        self.assertEqual(rev[2], "+")  # знак против исходного
        self.assertEqual(rev[3], "REG")
        self.assertEqual(rev[6], "1500.00")
        self.assertEqual(rev[9], "")  # Balance пустой (D-019 (всегда с пустым Balance))
        self.assertEqual(rev[11], "SYN-001")  # Ref на исходную

    def test_new_keeps_structure_with_fixed_amount(self):
        """new: исправленная сумма с 2 знаками, остальное как у исходной."""
        new = cells(correct.corrected_line(ORIG, "SYN-C2", Decimal("800")))
        self.assertEqual(new[2], "-")
        self.assertEqual(new[6], "800.00")
        self.assertEqual(new[9], "")
        self.assertEqual(new[11], "SYN-001")

    def test_pair_net_effect_is_corrected_amount(self):
        """spec:scn-correction-reverse-new-net-and-ref 'нетто корректный': reverse[+1500] + new[−800] = −800."""
        rev = cells(correct.reverse_line(ORIG, "SYN-C1"))
        new = cells(correct.corrected_line(ORIG, "SYN-C2", Decimal("800")))
        net = Decimal(rev[6]) - Decimal(new[6])  # +1500 и −800
        self.assertEqual(net, Decimal("700"))  # отмена ошибки полностью
        self.assertEqual(Decimal(new[6]), Decimal("800.00"))

    def test_income_reverse_flips_to_minus(self):
        """Доход исправляется так же: reverse со знаком '−'."""
        orig = [
            "SYN-002",
            "2027-01-10",
            "+",
            "INCOME",
            "зарплата",
            "-",
            "50000.00",
            "",
            "",
            "60000.00",
            "",
            "",
            "",
        ]
        rev = cells(correct.reverse_line(orig, "SYN-C1"))
        self.assertEqual(rev[2], "-")
        self.assertEqual(rev[6], "50000.00")


class ReclassLineTest(unittest.TestCase):
    """spec:scn-reclass-cat-a-to-b-zero-amount-balance: RECLASS CAT_A→CAT_B - EffCategory = новая, Amount = 0,
    Balance не меняется."""

    def test_reclass_line_format(self):
        line = cells(correct.reclass_line(ORIG, "SYN-R1", "Хозяйство"))
        self.assertEqual(line[1], "2027-01-10")  # дата исходной
        self.assertEqual(line[2], "")  # Sign пустой
        self.assertEqual(line[3], "RECLASS")
        self.assertEqual(line[4], "synfood→Хозяйство")  # было→стало
        self.assertEqual(line[5], "Хозяйство")  # EffCategory = COMP_B
        self.assertEqual(line[6], "0.00")  # Amount = 0
        self.assertEqual(line[9], "")  # Balance не меняется
        self.assertEqual(line[11], "SYN-001")  # Ref на исходную


class FindRowTest(unittest.TestCase):
    """Поиск исходной строки и защита от 'исправления исправления'."""

    def test_find_row_by_id(self):
        line = entry.build_line(
            row_id="SYN-001",
            day="2027-01-10",
            sign="-",
            op_type="REG",
            category="synfood",
            eff_category="Еда",
            amount="1500.00",
            balance="10000.00",
            comment="покупка",
        )
        found = correct.find_row([line], "SYN-001")
        self.assertEqual(found, confirm.fields(line))
        self.assertIsNone(correct.find_row([line], "SYN-GHOST"))

    def test_is_correction_guard(self):
        """Строка с Ref - корректировка: guard ловит ее."""
        plain = entry.build_line(
            row_id="SYN-001",
            day="2027-01-10",
            sign="-",
            op_type="REG",
            category="synfood",
            eff_category="Еда",
            amount="1500.00",
        )
        fixed = entry.build_line(
            row_id="SYN-C1",
            day="2027-01-10",
            sign="+",
            op_type="REG",
            category="synfood",
            eff_category="Еда",
            amount="1500.00",
            ref="SYN-001",
            comment="отмена ошибочной записи",
        )
        self.assertFalse(correct.is_correction(confirm.fields(plain)))
        self.assertTrue(correct.is_correction(confirm.fields(fixed)))


# Исходная STOCK: −1500 ₽ 'Уход', 30 дней с 01.11.2027 (подписка).
ORIG_STOCK = [
    "SYN-101",
    "2027-11-01",
    "-",
    "STOCK",
    "synbarber",
    "Уход",
    "1500.00",
    "30d",
    "2027-11-01",
    "10000.00",
    "",
    "",
    "подписка",
]


class StockPeriodFixPairTest(unittest.TestCase):
    """Б.6 / D-021 (правка периода STOCK): пара reverse+new пересчитывает позицию целиком [spec:error-corrections]."""

    def test_restate_pair(self):
        """30d → 60d: new = полная сумма, исходный Start, новый период;
        нетто-таяние 25 ₽/день на всем окне - прошлое не искажается."""
        pair = correct.stock_period_fix_pair(ORIG_STOCK, "SYN-C1", "SYN-C2", 60)
        rev, new = (cells(line) for line in pair)
        self.assertEqual(rev[2], "+")  # знак против исходного
        self.assertEqual(rev[6], "1500.00")  # тот же график отменяется
        self.assertEqual(rev[7], "30d")
        self.assertEqual(rev[11], "SYN-101")  # Ref на исходную
        self.assertEqual(new[6], "1500.00")  # ПОЛНАЯ сумма, не остаток
        self.assertEqual(new[7], "60d")  # новый общий период
        self.assertEqual(new[8], "2027-11-01")  # исходный Start
        self.assertEqual(new[11], "SYN-101")

    def test_same_period_refused(self):
        """Новый период совпадает со старым - None, исправлять нечего."""
        self.assertIsNone(
            correct.stock_period_fix_pair(ORIG_STOCK, "SYN-C1", "SYN-C2", 30)
        )


class HasCorrectionTest(unittest.TestCase):
    """Б.6: одна правка на строку - повтор запрещен [spec:error-corrections]."""

    def test_finds_correction_by_ref(self):
        rev = correct.reverse_line(ORIG_STOCK, "SYN-C1")
        self.assertTrue(correct.has_correction([rev], "SYN-101"))

    def test_no_correction(self):
        self.assertFalse(correct.has_correction([], "SYN-101"))


class CorrectionGuardsTest(unittest.TestCase):
    """Протокол №1 / С7: страж 'одна правка на строку' и плейсхолдер '-'."""

    def setUp(self):
        # П-04: отказ 'уже есть корректировка' печатается в stdout -
        # прячем, чтобы вывод прогона оставался чистым.
        self._out = contextlib.redirect_stdout(io.StringIO())
        self._out.__enter__()

    def tearDown(self):
        self._out.__exit__(None, None, None)

    def test_dash_ref_is_not_correction(self):
        """Ref '-' - пустой заполнитель, строка исходная [баг С7]."""
        orig = ORIG.copy()
        orig[11] = "-"
        self.assertFalse(correct.is_correction(orig))

    def test_second_fix_refused(self):
        """Повторное 'исправь' той же строки - отказ до ввода суммы [spec:error-corrections]."""
        orig_line = entry.build_line(
            row_id="SYN-001",
            day="2027-01-10",
            sign="-",
            op_type="REG",
            category="synfood",
            eff_category="Еда",
            amount="1500.00",
            ref="-",
            balance="10000.00",
        )
        rev_line = correct.reverse_line(confirm.fields(orig_line), "SYN-C1")
        rows = [orig_line, rev_line]
        src = MagicMock()
        with patch.object(
            correct, "_load", return_value=(src, (rows, rows))
        ), patch.object(correct, "_publish", return_value=0), patch(
            "builtins.input", side_effect=["з", "SYN-001"]
        ):
            rc = correct.run_fix(ROOT)
        self.assertEqual(rc, 1)

    def test_reclass_after_fix_allowed(self):
        """Перекласс после денежного исправления публикуется по Ref корня [spec:error-corrections]."""
        orig_line = entry.build_line(
            row_id="SYN-001",
            day="2027-01-10",
            sign="-",
            op_type="REG",
            category="synfood",
            eff_category="Хозяйство",
            amount="1500.00",
            ref="-",
            balance="10000.00",
        )
        rev_line = correct.reverse_line(confirm.fields(orig_line), "SYN-C1")
        rows = [orig_line, rev_line]
        src = MagicMock()
        with patch.object(
            correct, "_load", return_value=(src, (rows, rows))
        ), patch.object(correct, "_publish", return_value=0) as pub, patch.object(
            correct.cli, "choose", return_value=0
        ), patch(
            "builtins.input", return_value="SYN-001"
        ):
            rc = correct.run_reclass(ROOT)
        self.assertEqual(rc, 0)
        pub.assert_called_once()
        new_lines = pub.call_args.args[4]
        self.assertEqual(len(new_lines), 1)
        cells_new = confirm.fields(new_lines[0])
        self.assertEqual((cells_new[3], cells_new[11]), ("RECLASS", "SYN-001"))


class PublishSeamTest(unittest.TestCase):
    """D-073 (публикация после любой пишущей команды): исправление делегирует публикацию."""

    def test_publish_delegates_to_publication(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / "user_data.md"
            src.write_text(
                "## 1. JOURNAL\n"
                "| A-20270110-01 | 2027-01-10 | - | REG | synfood | Еда "
                "| 1500.00 |  |  | 10000.00 |  |  | покупка |\n"
                "## 2. CREDITS\n",
                encoding="utf-8",
            )
            lines = src.read_text(encoding="utf-8").splitlines()
            rows = confirm.journal_rows(lines)
            new_line = entry.build_line(
                row_id="A-20270110-02",
                day="2027-01-10",
                sign="+",
                op_type="REG",
                category="synfood",
                eff_category="Еда",
                amount=Decimal("1500.00"),
                ref="A-20270110-01",
                comment="отмена ошибочной записи",
            )

            with patch.object(confirm, "convert_and_validate", return_value=0), patch(
                "publication.publish", return_value=0
            ) as publish, contextlib.redirect_stdout(io.StringIO()):
                rc = correct._publish(root, src, lines, rows, [new_line])

        self.assertEqual(rc, 0)
        publish.assert_called_once_with(root)


if __name__ == "__main__":
    unittest.main()
