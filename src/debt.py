"""Кредитный домен (Фаза Г): свежесть портфеля, true-up, очередь P1.

Г.1: set_freshness — после DEBT-события портфель становится STALE (§8.1,
R-CREDIT-01) без ручной правки MODEL (D-007). Чистые функции (D-010):
на вход — данные, на выход — результат; ввода-вывода и диска нет,
тестируются напрямую (tests/test_debt.py).
"""

import re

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
