"""Команда «подтверди»: авто-CONF «операций не было» (Шаг 7).

1. Дописывает строку A-ГГГГММДД-CONF (balance_confirmation) в data/user_data.md.
2. Вызывает convert_user.py, затем validate.py.

Исходник — data/user_data.md (тот же путь читает convert_user.py).
Формат строки — строго как у A-20261104-CONF в исходнике.
"""

import subprocess
import sys
from datetime import date, timedelta

import messages

SOURCE_NAME = "user_data.md"


def journal_rows(lines):
    """Вернуть строки-записи таблицы JOURNAL из текста исходника.

    Секция JOURNAL — от заголовка '## 1.' до '## 2.';
    записи — строки, начинающиеся с '| A-' (пропускаем шапку и |---|).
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


def convert_and_validate(root):
    """Запустить convert_user.py, затем validate.py; вернуть код возврата."""
    for script in ("convert_user.py", "validate.py"):
        result = subprocess.run([sys.executable, str(root / "src" / script)])
        if result.returncode != 0:
            return result.returncode
    return 0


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
    last_date = date.fromisoformat(last[1])  # колонка Date — вторая
    if last_date >= today:
        print(messages.NOTHING_TO_CONFIRM)
        return 1

    row_id = f"A-{today:%Y%m%d}-CONF"
    if any(fields(r)[0] == row_id for r in rows):
        print(messages.ALREADY_CONFIRMED.format(row_id=row_id))
        return 1

    # последний непустой баланс — как dates.latest_balance_row (R-DEF-01/DD-04)
    balance = ""
    for r in rows:
        b = fields(r)[9]  # колонка Balance — десятая
        if b:
            balance = b

    from_day = (last_date + timedelta(days=1)).isoformat()
    today_s = today.isoformat()
    new_line = (
        f"| {row_id} | {today_s} | + | INFO | balance_confirmation | — | 0.00 "
        f"| | | {balance} | | | "
        f"NO_TRANSACTIONS_FROM={from_day} TO={today_s}; BALANCE_UNCHANGED={today_s} |"
    )

    lines.insert(lines.index(rows[-1]) + 1, new_line)
    src.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(messages.CONFIRM_ADDED)
    print(f"  {new_line.strip()}")

    # цепочка: исходник -> convert_user.py -> validate.py
    return convert_and_validate(root)
