"""Команда 'подтверди': авто-CONF 'операций не было' (Шаг 7).

1. Дописывает строку A-ГГГГММДД-CONF (balance_confirmation) в data/user_data.md.
2. Вызывает convert_user.py, затем validate.py.

Исходник - data/user_data.md (тот же путь читает convert_user.py).
Формат строки - строго как у A-20261104-CONF в исходнике.
"""

import re
import subprocess
import sys
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path

import messages
import storage

SOURCE_NAME = "user_data.md"


def journal_rows(lines):
    """Вернуть строки-записи таблицы JOURNAL из текста исходника.

    Секция JOURNAL - от заголовка '## 1.' до '## 2.';
    записи - строки, начинающиеся с '| A-' (пропускаем шапку и |---|).
    """
    in_journal = False
    rows = []
    for line in lines:
        if line.startswith("## 1."):
            in_journal = True
            continue
        if in_journal and line.startswith("## 2."):
            break
        if in_journal and line.lstrip().startswith("| A-"):
            rows.append(line)
    return rows


def fields(row_line):
    """Разрезать строку таблицы на ячейки и убрать пробелы по краям."""
    return [cell.strip() for cell in row_line.strip().strip("|").split("|")]


def _parse_money(raw):
    """Деньги из свободного ввода: запятая и пробелы простим; None - мусор."""
    try:
        return Decimal(raw.replace(",", ".").replace(" ", ""))
    except InvalidOperation:
        return None


def _is_separator(cells):
    """Строка-разделитель markdown-таблицы (|---|:--:|)."""
    return bool(cells) and all(re.fullmatch(r":?-+:?", c) for c in cells)


def add_d_record(lines, record):
    """Писарь слоя D (### 4.2): дописать запись, номер присвоить самой.

    Переезд из debt.py: слой D теперь пишут двое - 'обнови' и
    сверка кассы; райтер один и живет здесь. Столбцы берутся из шапки
    таблицы - формат договор спеки, не выбираем. record - словарь
    {имя столбца: значение}; 'черный ящик' кладется целиком в одну
    ячейку (через '; ', без вертикальных черт).
    """
    header = None
    header_idx = None
    sep_idx = None
    last_row = None
    max_id = 0

    in_section = False
    for i, line in enumerate(lines):
        if line.startswith("### "):
            in_section = line.startswith("### 4.2")
            continue
        if line.startswith("## "):
            in_section = False
            continue
        if not in_section or not line.lstrip().startswith("|"):
            continue
        cells = fields(line)
        if not cells:
            continue
        if _is_separator(cells):
            sep_idx = i
            continue
        if header is None:
            header = cells
            header_idx = i
            continue
        last_row = i
        if cells[0].startswith("D-"):
            try:
                max_id = max(max_id, int(cells[0][2:]))
            except ValueError:
                pass

    if header is None:
        return lines

    new_id = f"D-{max_id + 1:03d}"
    row_cells = [new_id if name == "ID" else record.get(name, "") for name in header]
    new_line = "| " + " | ".join(row_cells) + " |"

    result = lines[:]
    anchor = last_row
    if anchor is None:
        anchor = sep_idx if sep_idx is not None else header_idx
    result.insert(anchor + 1, new_line)
    return result


def remove_today_conf(lines, journal, today):
    """Убрать сегодняшний CONF ('операций не было'): реальная операция дня
    его заменяет (Б.10). Возвращает (строки, conf-строка или None); входной
    список не меняет - пересобирается копия (D-008 (чистые функции))."""
    conf_id = f"A-{today:%Y%m%d}-CONF"
    conf_row = next((r for r in journal if fields(r)[0] == conf_id), None)
    if conf_row is None:
        return lines, None
    return [line for line in lines if line != conf_row], conf_row


def convert_and_validate(root):
    """Запустить convert_user.py, затем validate.py; вернуть код возврата."""
    for script in ("convert_user.py", "validate.py"):
        result = subprocess.run([sys.executable, str(root / "src" / script)])
        if result.returncode != 0:
            return result.returncode
    return 0


def open_d_records(lines):
    """Читатель слоя D (### 4.2): открытые записи по шапке таблицы.
    Возвращает список словарей {столбец: значение} для Status
    OPEN и IN_PROGRESS (§9.5, В.1.2).
    Зеркало add_d_record: тот же подблок, те же столбцы по договору."""
    header = None
    records = []
    in_section = False
    for line in lines:
        if line.startswith("### "):
            in_section = line.startswith("### 4.2")
            continue
        if line.startswith("## "):
            in_section = False
            continue
        if not in_section or not line.lstrip().startswith("|"):
            continue
        cells = fields(line)
        if not cells or _is_separator(cells):
            continue
        if header is None:
            header = cells
            continue
        record = dict(zip(header, cells))
        # §9.5: в открытом слое остаются OPEN и IN_PROGRESS
        if record.get("Status", "").strip().upper() in {"OPEN", "IN_PROGRESS"}:
            records.append(record)
    return records


def ask_cash_check(balance):
    """Сверка кассы с банком (D-055 (сверка кассы с банком)): спросить
    остаток по банку и сравнить с вычисленным. Enter - пропуск;
    расхождение больше 10 ₽ - вернуть находку слоя D, иначе None.
    Печатает результат; не пишет файл - райтер у вызывающей команды."""
    raw = input(messages.BANK_BALANCE_PROMPT).strip()
    if not raw:
        return None
    bank = _parse_money(raw)
    if bank is None:
        print(messages.NOT_A_NUMBER.format(raw=raw))
        return None
    calc = Decimal(balance)
    diff = bank - calc
    if abs(diff) <= Decimal("10.00"):
        print(messages.BANK_MATCH)
        return None
    shown = diff.copy_abs().quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    print(messages.BANK_MISMATCH.format(calc=balance, bank=bank, diff=shown))
    return {
        "Opened": date.today().isoformat(),
        "Event": (
            f"cash-check; computed={balance}; bank={bank}; " f"difference={shown}"
        ),
        "Class": "CASH",
        "Severity": "MEDIUM",
        "Status": "OPEN",
        "Action": (
            "проверить последние записи: [исправь] при опечатке, "
            "[запись] при забытом расходе"
        ),
        "Due": "",
        "Resolution": "",
    }


def run(root):
    """Дописать CONF-строку за сегодня, затем конвертировать и проверить."""
    src = root / "data" / SOURCE_NAME
    if not src.exists():
        print(messages.SOURCE_NOT_FOUND)
        return 1

    lines = src.read_text(encoding="utf-8").splitlines()
    rows = journal_rows(lines)
    today = date.today()

    last = fields(rows[-1])
    last_date = date.fromisoformat(last[1])  # колонка Date - вторая
    if last_date >= today:
        print(messages.NOTHING_TO_CONFIRM)
        return 1

    row_id = f"A-{today:%Y%m%d}-CONF"
    if any(fields(r)[0] == row_id for r in rows):
        print(messages.ALREADY_CONFIRMED.format(row_id=row_id))
        return 1

    # последний непустой баланс - как dates.latest_balance_row (R-DEF-01)
    balance = ""
    for r in rows:
        b = fields(r)[9]  # колонка Balance - десятая
        if b:
            balance = b

    # сверка кассы с банком (D-055 (сверка кассы с банком)): необязательный контроль арифметики
    # журнала. Enter - пропуск; расхождение > 10 ₽ - находка в слое D.
    # Общая функция: тот же контроль после «записи» (D-055 (сверка кассы с банком)).
    d_record = None
    if balance:
        d_record = ask_cash_check(balance)
    from_day = (last_date + timedelta(days=1)).isoformat()
    today_s = today.isoformat()
    new_line = (
        f"| {row_id} | {today_s} | + | INFO | balance_confirmation | - | 0.00 "
        f"| | | {balance} | | | "
        f"NO_TRANSACTIONS_FROM={from_day} TO={today_s}; BALANCE_UNCHANGED={today_s} |"
    )

    lines.insert(lines.index(rows[-1]) + 1, new_line)
    if d_record is not None:
        lines = add_d_record(lines, d_record)
    storage.write_atomic(src, lines)
    print(messages.CONFIRMED_ADDED)
    print(
        messages.CONFIRMED_SUMMARY.format(
            balance=balance,
            from_day=f"{date.fromisoformat(from_day):%d.%m.%Y}",
            today=f"{date.fromisoformat(today_s):%d.%m.%Y}",
        )
    )

    # цепочка: исходник -> convert_user.py -> validate.py
    return convert_and_validate(root)


def read_open_d(root):
    """Открытый слой D из исходника: один разбор файла на краю.
    Основание - D-070 (открытый слой аргументом). Файла нет - пустой вход
    не роняет расчет. Возвращает записи по шапке (open_d_records).
    """
    src = Path(root) / "data" / SOURCE_NAME
    if not src.exists():
        return []
    return open_d_records(src.read_text(encoding="utf-8").splitlines())


def has_open_high(open_d):
    """Есть ли открытая HIGH: Severity HIGH и Status OPEN/IN_PROGRESS
    (§9.5). Принимает записи любого из двух ридеров - конвертерного
    (lowercase) и open_d_records (по шапке). Пустой список - False.
    """
    for item in open_d:
        severity = (item.get("severity") or item.get("Severity") or "").strip()
        status = (item.get("status") or item.get("Status") or "").strip()
        if severity.upper() == "HIGH" and status.upper() in {"OPEN", "IN_PROGRESS"}:
            return True
    return False


def open_high_ids(open_d):
    """Номера открытых HIGH-записей (§9.5) для текста отказа.
    Принимает записи любого из двух ридеров; порядок сохраняется.
    Пустой список - пустой результат.
    """
    ids = []
    for item in open_d:
        severity = (item.get("severity") or item.get("Severity") or "").strip()
        status = (item.get("status") or item.get("Status") or "").strip()
        if severity.upper() != "HIGH":
            continue
        if status.upper() not in {"OPEN", "IN_PROGRESS"}:
            continue
        rid = (item.get("id") or item.get("ID") or "").strip()
        ids.append(rid or "?")
    return ids
