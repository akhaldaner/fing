"""Кредитный домен (Фаза Г): свежесть портфеля, true-up, очередь P1.

Г.1: set_freshness — после DEBT-события портфель становится STALE (§8.1,
R-CREDIT-01) без ручной правки MODEL (D-007). Чистые функции (D-010):
на вход — данные, на выход — результат; ввода-вывода и диска нет,
тестируются напрямую (tests/test_debt.py).
"""

import re
from collections import namedtuple
from decimal import Decimal

import confirm

FRESHNESS_PARAM = "DebtFreshness"


def _is_separator(cells):
    """Строка-разделитель markdown-таблицы (|---|:--:|)."""
    return bool(cells) and all(re.fullmatch(r":?-+:?", c) for c in cells)


def set_freshness(lines, value):
    """Заменить (или добавить) параметр DebtFreshness в блоке ### 4.1 MODEL.

    На вход — список строк исходника user_data.md; на выход — новый список
    строк (исходный не меняем, D-010). Параметр ищется только в ### 4.1:
    первая ячейка строки таблицы == 'DebtFreshness'; одноимённое поле в
    других подблоках (### 4.4 и т.п.) не трогаем. Строки нет — добавляем
    в конец таблицы параметров (ручные правки запрещены, D-007). Подблока
    нет — исходник возвращаем без изменений: свежесть всё равно станет
    STALE дефолтом конвертера (D-037), прогноз не соврёт.
    """
    target = None  # индекс строки с параметром
    section_start = None  # индекс строки '### 4.1 ...'
    last_param_row = None  # последняя строка таблицы параметров

    in_params = False
    for i, line in enumerate(lines):
        if line.startswith("### "):
            in_params = line.startswith("### 4.1")
            if in_params:
                section_start = i
            continue
        if line.startswith("## "):
            in_params = False
            continue
        if not in_params or not line.lstrip().startswith("|"):
            continue

        cells = confirm.fields(line)
        if len(cells) < 2 or cells[0].lower() == "parameter" or _is_separator(cells):
            continue

        last_param_row = i
        if cells[0] == FRESHNESS_PARAM:
            target = i

    if target is not None:
        cells = confirm.fields(lines[target])
        cells[1] = value
        result = lines[:]
        result[target] = "| " + " | ".join(cells) + " |"
        return result

    if section_start is None:
        return lines

    new_line = f"| {FRESHNESS_PARAM} | {value} |"
    result = lines[:]
    if last_param_row is not None:
        result.insert(last_param_row + 1, new_line)
    else:
        result.insert(section_start + 1, new_line)
    return result


RollForwardResult = namedtuple(
    "RollForwardResult",
    ["expected", "difference", "within_tolerance", "freshness"],
)

BASIS_AFTER_PAYMENT = "AFTER_PAYMENT"
BASIS_BEFORE_PAYMENT = "BEFORE_PAYMENT"
_MIN_TOLERANCE = Decimal("100")  # §8.4.1: не меньше 100 ₽
_TOLERANCE_RATE = Decimal("0.0005")  # §8.4.1: и не меньше 0.05 % от остатка


def _money(value):
    """Строка/число → Decimal. Деньги входят строками, без float-шума."""
    return value if isinstance(value, Decimal) else Decimal(str(value))


def roll_forward(
    previous,
    basis,
    last_payment="0.00",
    interest="0.00",
    fees="0.00",
    draws="0.00",
    bank="0.00",
):
    """§8.4.1 DebtRollForwardFunction: вход — строки, выход — результат.

    basis говорит, прошлый снимок до или после последнего платежа:
    AFTER_PAYMENT — платёж уже сидит в остатке, не трогаем;
    BEFORE_PAYMENT — платёжа ещё не было, вычитаем его из ожидаемого.
    Без basis формулу применять запрещено спекой: expected=None,
    freshness=NEEDS_INPUT — система честно просит данных, не угадывает.
    """
    prev = _money(previous)
    basis = (basis or "").strip().upper()
    if basis not in (BASIS_AFTER_PAYMENT, BASIS_BEFORE_PAYMENT):
        return RollForwardResult(None, None, False, "NEEDS_INPUT")

    expected = prev
    if basis == BASIS_BEFORE_PAYMENT:
        expected -= _money(last_payment)
    expected += _money(interest) + _money(fees) + _money(draws)

    difference = abs(expected - _money(bank))
    tolerance = max(_MIN_TOLERANCE, prev * _TOLERANCE_RATE)
    within = difference <= tolerance
    return RollForwardResult(
        expected,
        difference,
        within,
        "FRESH" if within else "STALE",
    )


def set_rollforward(lines, fields):
    """Записать поля снимка в ### 4.4 DebtRollForward (стиль set_freshness).

    fields — словарь {имя поля: значение}. Существующие поля обновляются
    на месте, отсутствующие добавляются в конец таблицы 4.4. Другие
    подблоки (4.1, 4.5) не трогаем. Чистая функция: входные строки
    не меняем, на выходе — новый список (D-010).
    """
    section_start = None  # индекс строки '### 4.4 ...'
    last_row = None  # последняя строка таблицы 4.4
    targets = {}  # имя поля -> индекс существующей строки

    in_section = False
    for i, line in enumerate(lines):
        if line.startswith("### "):
            in_section = line.startswith("### 4.4")
            if in_section:
                section_start = i
            continue
        if line.startswith("## "):
            in_section = False
            continue
        if not in_section or not line.lstrip().startswith("|"):
            continue
        cells = confirm.fields(line)
        if len(cells) < 2 or cells[0].lower() == "field" or _is_separator(cells):
            continue
        last_row = i
        if cells[0] in fields:
            targets[cells[0]] = i

    if section_start is None:
        return lines

    result = lines[:]
    for name, value in fields.items():
        if name in targets:
            cells = confirm.fields(result[targets[name]])
            cells[1] = value
            result[targets[name]] = "| " + " | ".join(cells) + " |"
        else:
            new_line = f"| {name} | {value} |"
            if last_row is not None:
                result.insert(last_row + 1, new_line)
                last_row += 1
            else:
                result.insert(section_start + 1, new_line)
                last_row = section_start + 1
    return result
