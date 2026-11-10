"""Тесты Фазы А.4 для src/correct.py: reverse+new и RECLASS (§17-20, 21, 36)."""

import sys
import unittest
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]  # корень проекта (папка fing)
sys.path.insert(0, str(ROOT / "src"))  # чтобы видеть модули src/

import confirm  # noqa: E402
import correct  # noqa: E402
import entry  # noqa: E402

# Исходная операция: REG −1500 ₽ «Еда» 10.01.2027, баланс после неё 10000.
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
    """§17-20: корректировка по ID — reverse+new, нетто корректный, Ref указан."""

    def test_reverse_negates_original(self):
        """reverse: противоположный знак, те же тип/сумма/дата,
        Ref на исходную, Balance пустой."""
        rev = cells(correct.reverse_line(ORIG, "SYN-C1"))
        self.assertEqual(rev[0], "SYN-C1")
        self.assertEqual(rev[1], "2027-01-10")  # экономическая дата исходной
        self.assertEqual(rev[2], "+")  # знак против исходного
        self.assertEqual(rev[3], "REG")
        self.assertEqual(rev[6], "1500.00")
        self.assertEqual(rev[9], "")  # Balance пустой (D-021)
        self.assertEqual(rev[11], "SYN-001")  # Ref на исходную

    def test_new_keeps_structure_with_fixed_amount(self):
        """new: исправленная сумма с 2 знаками, остальное как у исходной."""
        new = cells(correct.corrected_line(ORIG, "SYN-C2", Decimal("800")))
        self.assertEqual(new[2], "-")
        self.assertEqual(new[6], "800.00")
        self.assertEqual(new[9], "")
        self.assertEqual(new[11], "SYN-001")

    def test_pair_net_effect_is_corrected_amount(self):
        """§17-20 «нетто корректный»: reverse(+1500) + new(−800) = −800."""
        rev = cells(correct.reverse_line(ORIG, "SYN-C1"))
        new = cells(correct.corrected_line(ORIG, "SYN-C2", Decimal("800")))
        net = Decimal(rev[6]) - Decimal(new[6])  # +1500 и −800
        self.assertEqual(net, Decimal("700"))  # отмена ошибки полностью
        self.assertEqual(Decimal(new[6]), Decimal("800.00"))

    def test_income_reverse_flips_to_minus(self):
        """Доход исправляется так же: reverse со знаком «−»."""
        orig = [
            "SYN-002",
            "2027-01-10",
            "+",
            "INCOME",
            "зарплата",
            "—",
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
    """§17-36: RECLASS CAT_A→CAT_B — EffCategory = новая, Amount = 0,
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
    """Поиск исходной строки и защита от «исправления исправления»."""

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
        """Строка с Ref — корректировка: guard ловит её."""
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


if __name__ == "__main__":
    unittest.main()
