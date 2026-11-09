"""Команда «запись»: интерактивное добавление операции (Шаги 8.1–8.3).

Типы: расход REG, доход INCOME, закупка впрок STOCK/RARE.
Расход и закупка: категория опознаётся по алиасам MODEL (consumption);
для закупки дополнительно спрашиваются период (21d/12m) и дата начала.
Строка дописывается в data/user_data.md, затем convert -> validate.
"""

import json
from datetime import date
from decimal import Decimal, InvalidOperation

import confirm
import consumption
import messages

SOURCE_NAME = "user_data.md"


def next_id(rows, today):
    """A-ГГГГММДД-NN: NN = максимальный номер для этой даты + 1."""
    prefix = f"A-{today:%Y%m%d}-"
    numbers = []
    for line in rows:
        cell = confirm.fields(line)[0]
        if cell.startswith(prefix):
            numbers.append(int(cell[len(prefix) :]))
    return f"{prefix}{(max(numbers) if numbers else 0) + 1:02d}"


def last_balance(rows):
    """Последний непустой баланс в журнале (строка)."""
    balance = ""
    for r in rows:
        b = confirm.fields(r)[9]
        if b:
            balance = b
    return balance


def ask_type():
    """'расход' -> 'REG', 'доход' -> 'INCOME', 'закупка' -> 'PREPAID'."""
    raw = input(messages.TYPE_PROMPT).strip().lower()
    if raw in ("расход", "-"):
        return "REG"
    if raw in ("доход", "+"):
        return "INCOME"
    if raw in ("закупка", "впрок"):
        return "PREPAID"
    print(messages.TYPE_UNKNOWN.format(raw=raw))
    return None


def ask_amount(prompt):
    """Спросить сумму по подсказке prompt; None — ввод невалиден."""
    raw = input(prompt).strip().replace(",", ".")
    try:
        amount = Decimal(raw)
    except InvalidOperation:
        print(messages.NOT_A_NUMBER.format(raw=raw))
        return None
    if amount <= 0:
        print(messages.AMOUNT_NOT_POSITIVE)
        return None
    return amount


def ask_period():
    """Спросить период потребления; None — формат неверен.

    Возвращает (текст, единица, число): ('21d', 'd', 21).
    Единица 'd' — STOCK (покрытие в днях), 'm' — RARE (в месяцах).
    """
    raw = input(messages.PERIOD_PROMPT).strip().lower()
    parsed = consumption.parse_period(raw)
    if parsed is None:
        print(messages.PERIOD_INVALID.format(raw=raw))
        return None
    unit, n = parsed
    return raw, unit, n


def ask_start(unit, today):
    """Дата начала покрытия; Enter — умолчание (сегодня / текущий месяц)."""
    prompt = messages.STOCK_START_PROMPT if unit == "d" else messages.RARE_START_PROMPT
    raw = input(prompt).strip()
    if not raw:
        return today.isoformat() if unit == "d" else f"{today:%Y-%m}"
    try:
        if unit == "d":
            date.fromisoformat(raw)
        else:
            year, month = (int(x) for x in raw.split("-"))
            if not 1 <= month <= 12:
                raise ValueError
    except ValueError:
        print(messages.START_INVALID.format(raw=raw))
        return None
    return raw


def ask_comment():
    """Комментарий; None — содержит запрещённый символ |."""
    comment = input(messages.COMMENT_PROMPT).strip()
    if "|" in comment:
        print(messages.BAD_COMMENT)
        return None
    return comment


def append_and_publish(root, src, lines, rows, new_line):
    """Дописать строку в исходник и прогнать цепочку convert -> validate."""
    lines.insert(lines.index(rows[-1]) + 1, new_line)
    src.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(messages.ENTRY_ADDED)
    print(f"  {new_line.strip()}")
    return confirm.convert_and_validate(root)


def run(root):
    src = root / "data" / SOURCE_NAME
    if not src.exists():
        print(messages.SOURCE_NOT_FOUND)
        return 1

    lines = src.read_text(encoding="utf-8").splitlines()
    rows = confirm.journal_rows(lines)
    today = date.today()

    # сегодня уже подтверждено «операций не было» — запись противоречит CONF
    conf_id = f"A-{today:%Y%m%d}-CONF"
    if any(confirm.fields(r)[0] == conf_id for r in rows):
        print(messages.ENTRY_REFUSE_AFTER_CONF)
        return 1

    op_type = ask_type()
    if op_type is None:
        return 1

    model = json.loads((root / "data" / "model.json").read_text(encoding="utf-8"))

    sign = "+"
    period, start = "", ""
    if op_type == "INCOME":
        category = input(messages.INCOME_CATEGORY_PROMPT).strip()
        eff_category = "—"
        amount = ask_amount(messages.AMOUNT_INCOME_PROMPT)
    else:
        category = input(messages.CATEGORY_PROMPT).strip()
        component = consumption.resolve_component({"category": category}, model)
        if component is None:
            print(messages.CATEGORY_UNKNOWN)
            return 1
        eff_category = consumption.LABELS[component]
        sign = "-"
        amount = ask_amount(messages.AMOUNT_PROMPT)
        if op_type == "PREPAID":
            parsed = ask_period()
            if parsed is None:
                return 1
            period, unit, _n = parsed
            op_type = "STOCK" if unit == "d" else "RARE"
            start = ask_start(unit, today)
            if start is None:
                return 1
    if amount is None:
        return 1

    comment = ask_comment()
    if comment is None:
        return 1

    # сервисные RARE не создают prepaid (DD-14) — предупреждаем, но пишем
    if op_type == "RARE" and consumption.is_rare_service(
        {"type": "RARE", "category": category, "comment": comment}, model
    ):
        print(messages.SERVICE_NO_PREPAID)

    signed = amount if sign == "+" else -amount
    new_balance = Decimal(last_balance(rows)) + signed

    new_line = (
        f"| {next_id(rows, today)} | {today.isoformat()} | {sign} | {op_type} "
        f"| {category} | {eff_category} | {amount} | {period} | {start} "
        f"| {new_balance} | | | {comment} |"
    )
    return append_and_publish(root, src, lines, rows, new_line)
