"""Тесты Фазы А.4 для src/validate.py: исправления §9.7 (§17-20, §17-36)."""

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]  # корень проекта (папка fing)
sys.path.insert(0, str(ROOT / "src"))  # чтобы видеть модули src/

import validate  # noqa: E402  (импорт ниже sys.path — норма для тестов)


def jrow(rid, type_="REG", sign="-", amount="100.00", eff="Еда", ref="", balance=""):
    """Строка журнала-минимум: только поля, нужные correction_errors."""
    return {
        "id": rid,
        "type": type_,
        "sign": sign,
        "amount": amount,
        "eff_category": eff,
        "ref": ref,
        "balance": balance,
    }


class ReclassRulesTest(unittest.TestCase):
    """§17-36: RECLASS CAT_A→CAT_B — EffCategory = COMP_B, Amount = 0,
    Balance не меняется. Формат строки по §9.7."""

    def test_valid_reclass_passes(self):
        """Канонический RECLASS (пример §9.7): пустой Sign, Amount 0.00,
        пустой Balance, EffCategory и Ref на месте — без ошибок."""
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
        """Sign у RECLASS заполнен — ошибка (пример §9.7: пустой)."""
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
        """§17-36: Amount у RECLASS должен быть 0.00."""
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
        """§9.7: RECLASS обязан заполнять EffCategory новым значением."""
        rows = [
            jrow("SYN-001"),
            jrow(
                "SYN-R1", type_="RECLASS", sign="", amount="0.00", eff="", ref="SYN-001"
            ),
        ]
        problems = validate.correction_errors(rows, {"SYN-001", "SYN-R1"})
        self.assertTrue(any("EffCategory" in p for p in problems))

    def test_reclass_requires_ref(self):
        """R-JOURNAL-03: RECLASS без Ref — ошибка."""
        rows = [
            jrow("SYN-001"),
            jrow("SYN-R1", type_="RECLASS", sign="", amount="0.00", eff="Хозяйство"),
        ]
        problems = validate.correction_errors(rows, {"SYN-001", "SYN-R1"})
        self.assertTrue(any("Ref" in p for p in problems))


class CorrectionRefTest(unittest.TestCase):
    """§17-20 и R-JOURNAL-03: корректировка по ID — Ref указан и существует."""

    def test_reverse_new_pair_passes(self):
        """§17-20: reverse+new со ссылками на исходную — без ошибок."""
        rows = [
            jrow("SYN-001"),
            jrow("SYN-C1", sign="+", amount="100.00", ref="SYN-001"),
            jrow("SYN-C2", sign="-", amount="80.00", ref="SYN-001"),
        ]
        ids = {"SYN-001", "SYN-C1", "SYN-C2"}
        self.assertEqual(validate.correction_errors(rows, ids), [])

    def test_dangling_ref_fails(self):
        """R-JOURNAL-03: Ref на несуществующую строку — ошибка."""
        rows = [jrow("SYN-C1", sign="+", amount="100.00", ref="SYN-GHOST")]
        problems = validate.correction_errors(rows, {"SYN-C1"})
        self.assertTrue(any("не найден" in p for p in problems))

    def test_correction_must_not_fix_balance(self):
        """Корректировка с непустым Balance — ошибка: исправления не
        фиксируют остаток, цепочка закрывается CONF (§9.7, D-021)."""
        rows = [
            jrow("SYN-001"),
            jrow("SYN-C1", sign="+", amount="100.00", ref="SYN-001", balance="9900.00"),
        ]
        problems = validate.correction_errors(rows, {"SYN-001", "SYN-C1"})
        self.assertTrue(any("Balance" in p for p in problems))


if __name__ == "__main__":
    unittest.main()
