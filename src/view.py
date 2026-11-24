"""Просмотр списков (пролог фазы В, 24.11): трансляция CSV-сборки в таблицы
пользовательского слоя. Чистое ядро (day_ru, money_ru, parse_range,
build_table, три вида) тестируется без печати; ввод-вывод только в run_*
(D-008 (чистые функции)). Обрезки текста нет (решение 24.11): колонки
ровные по естественной ширине, поле показывается целиком."""

import csv
import shutil
import textwrap
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path

import messages
from schema import (
    CALENDAR_FILE_NAME,
    CREDITS_FILE_NAME,
    JOURNAL_FILE_NAME,
)

MONTHS_REVERSE = {name: num for num, name in enumerate(messages.MONTHS) if name}

DATA = Path(__file__).resolve().parents[1] / "data"


def day_ru(day):
    """date -> 'дд.мм.гггг'."""
    return f"{day:%d.%m.%Y}"


def _day_cell(raw):
    """Ячейка с датой; не ISO - как есть (просмотр не валидатор)."""
    try:
        return day_ru(date.fromisoformat(str(raw).strip()))
    except ValueError:
        return str(raw)


def parse_day(raw, year):
    """Строку даты -> date: ГГГГ-ММ-ДД, ДД.ММ.ГГГГ или ДД.ММ. (год - year).
    Не распознано -> None."""
    raw = raw.strip()
    try:
        return date.fromisoformat(raw)
    except ValueError:
        pass
    try:
        return datetime.strptime(raw, "%d.%m.%Y").date()
    except ValueError:
        pass
    parts = raw.rstrip(".").split(".")
    if len(parts) == 2 and all(part.isdigit() for part in parts):
        try:
            return date(year, int(parts[1]), int(parts[0]))
        except ValueError:
            return None
    return None


def parse_range(raw, today):
    """'декабрь' -> месяц текущего года; 'дд.мм дд.мм' -> две даты.
    -> (start, end) или None."""
    words = raw.strip().lower().split()
    if len(words) == 1 and words[0] in MONTHS_REVERSE:
        month = MONTHS_REVERSE[words[0]]
        start = date(today.year, month, 1)
        if month == 12:
            end = date(today.year, 12, 31)
        else:
            end = date(today.year, month + 1, 1) - timedelta(days=1)
        return start, end
    if len(words) == 2:
        first = parse_day(words[0], today.year)
        second = parse_day(words[1], today.year)
        if first and second:
            return (first, second) if first <= second else (second, first)
    return None


def money_ru(raw):
    """Строку суммы -> '1 234.50 ₽'; минус - юникодным знаком, как в данных."""
    try:
        amount = Decimal(str(raw).strip())
    except InvalidOperation:
        return str(raw)
    quantized = amount.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return f"{quantized:,.2f} ₽".replace(",", " ").replace("-", "−")


def _wrap_cell(text, width):
    """Перенос по словам внутри ячейки; слово целиком, обрезки нет."""
    if not text:
        return [""]
    return textwrap.wrap(
        text,
        width=max(width, 1),
        break_long_words=False,
        break_on_hyphens=False,
    ) or [""]


def build_table(header, rows, width=None):
    """Таблица с рамками и заполнением ячеек (решение 24.11): длинные
    значения переносятся по словам внутри ячейки, запись многострочная,
    таблица не разрывается. Обрезки текста нет: слово не делится и не
    теряется. width - ширина окна (по умолчанию shutil.get_terminal_size,
    fallback 80); колонки сжимаются до суммы минимумов, дальше без обрезки."""
    if width is None:
        width = shutil.get_terminal_size((80, 24)).columns
    table = [list(header)] + [[str(cell) for cell in row] for row in rows]
    money_col = [
        any(str(row[i]).endswith(" ₽") for row in table[1:]) for i in range(len(header))
    ]
    widths = [max(len(str(row[i])) for row in table) for i in range(len(header))]
    # минимум колонки - самое длинное слово в ней (заголовок тоже слово)
    mins = [
        max(
            max(len(word) for word in row[i].split()) if row[i].strip() else 1
            for row in table
        )
        for i in range(len(header))
    ]

    def total(ws):
        return sum(ws) + 3 * len(ws) + 1

    while total(widths) > width:
        # сжимаем самую широкую колонку, у которой есть запас
        candidates = [i for i in range(len(widths)) if widths[i] > mins[i]]
        if not candidates:
            break  # все на минимумах - таблица шире окна, но целостна
        i = max(candidates, key=lambda k: widths[k] - mins[k])
        widths[i] -= 1

    wrapped = [
        [_wrap_cell(row[i], widths[i]) for i in range(len(header))] for row in table
    ]
    border_top = "┌" + "┬".join("─" * (w + 2) for w in widths) + "┐"
    border_mid = "├" + "┼".join("─" * (w + 2) for w in widths) + "┤"
    border_bottom = "└" + "┴".join("─" * (w + 2) for w in widths) + "┘"

    def physical(lines_group):
        """Склеить многострочные ячейки одной записи в физические строки."""
        height = max(len(cell) for cell in lines_group)
        out = []
        for n in range(height):
            cells = []
            for i, cell_lines in enumerate(lines_group):
                piece = cell_lines[n] if n < len(cell_lines) else ""
                if money_col[i]:
                    cells.append(piece.rjust(widths[i]))
                else:
                    cells.append(piece.ljust(widths[i]))
            out.append("│ " + " │ ".join(cells) + " │")
        return out

    lines = [border_top]
    lines += physical(wrapped[0])
    lines.append(border_mid)
    for row_lines in wrapped[1:]:
        lines += physical(row_lines)
    lines.append(border_bottom)
    return lines


def calendar_view(rows, width=None):
    """Календарь: дата, событие, сумма, тип, статус, флаг, комментарий."""
    body = []
    for row in rows:
        body.append(
            [
                _day_cell(row.get("date", "")),
                row.get("event", ""),
                money_ru(row.get("amount", "")),
                messages.VIEW_CALENDAR_TYPE.get(
                    row.get("type", ""), row.get("type", "")
                ),
                messages.VIEW_LIFECYCLE.get(
                    row.get("lifecycle", ""), row.get("lifecycle", "")
                ),
                messages.VIEW_FLAG.get(row.get("flag", ""), ""),
                row.get("comment", ""),
            ]
        )
    return build_table(messages.VIEW_CALENDAR_HEADER, body, width=width)


def journal_view(rows, width=None):
    """Журнал: дата, тип, категория, сумма со знаком, баланс, комментарий."""
    body = []
    for row in rows:
        sign = row.get("sign", "")
        amount = money_ru(row.get("amount", ""))
        if sign == "-":
            amount = "−" + amount
        elif sign == "+":
            amount = "+" + amount
        body.append(
            [
                _day_cell(row.get("date", "")),
                messages.VIEW_JOURNAL_TYPE.get(
                    row.get("type", ""), row.get("type", "")
                ),
                row.get("category", ""),
                amount,
                money_ru(row.get("balance", "")),
                row.get("comment", ""),
            ]
        )
    return build_table(messages.VIEW_JOURNAL_HEADER, body, width=width)


def credits_view(rows, width=None):
    """Кредиты: название, остаток, платеж, ставка, даты, статус, комментарий."""
    body = []
    for row in rows:
        body.append(
            [
                row.get("no", ""),
                money_ru(row.get("balance", "")),
                money_ru(row.get("payment", "")),
                row.get("rate", ""),
                _day_cell(row.get("next_payment_date", "")),
                _day_cell(row.get("end_date", "")),
                messages.VIEW_CREDIT_STATUS.get(
                    row.get("status", ""), row.get("status", "")
                ),
                row.get("comment", ""),
            ]
        )
    return build_table(messages.VIEW_CREDITS_HEADER, body, width=width)


def sort_calendar(rows):
    """По дате; внутри дня порядок файла сохраняется (сортировка стабильная)."""
    return sorted(rows, key=lambda row: row.get("date", ""))


def _id_key(row):
    raw = str(row.get("id", ""))
    return (0, int(raw)) if raw.isdigit() else (1, raw)


def sort_journal(rows):
    """По дате, внутри дня по числовому ID."""
    return sorted(rows, key=lambda row: (row.get("date", ""), _id_key(row)))


def sort_credits(rows):
    """По названию."""
    return sorted(rows, key=lambda row: row.get("no", ""))


def read_table(root, file_name):
    with (Path(root) / "data" / file_name).open(encoding="utf-8") as f:
        return list(csv.DictReader(f))


def ask_range(default_label, empty_result, today):
    """Диалог диапазона. -> (start, end) или empty_result при пустом вводе;
    None при слове 'выход'. Нераспознанный ввод - переспрос, без потери места."""
    while True:
        raw = input(messages.VIEW_RANGE_PROMPT.format(default=default_label))
        raw = raw.strip().lower()
        if raw == "выход":
            return None
        if raw == "":
            return empty_result
        parsed = parse_range(raw, today)
        if parsed is not None:
            return parsed
        print(messages.VIEW_BAD_RANGE)


def _filter_range(rows, rng):
    start, end = rng
    return [
        row
        for row in rows
        if start.isoformat() <= row.get("date", "") <= end.isoformat()
    ]


def run_calendar(root):
    """Просмотр календаря: диапазон (Enter - месяц вперед), таблица."""
    rows = sort_calendar(read_table(root, CALENDAR_FILE_NAME))
    today = date.today()
    rng = ask_range(
        messages.VIEW_CALENDAR_RANGE_DEFAULT, (today, today + timedelta(days=30)), today
    )
    if rng is None:
        return 0
    chosen = _filter_range(rows, rng)
    print(messages.VIEW_CALENDAR_TITLE.format(start=day_ru(rng[0]), end=day_ru(rng[1])))
    if chosen:
        print("\n".join(calendar_view(chosen)))
    return 0


def run_journal(root):
    """Просмотр журнала: диапазон (Enter - весь журнал), таблица."""
    rows = sort_journal(read_table(root, JOURNAL_FILE_NAME))
    today = date.today()
    rng = ask_range(messages.VIEW_JOURNAL_RANGE_DEFAULT, "ALL", today)
    if rng is None:
        return 0
    if rng == "ALL":
        chosen = rows
        title = messages.VIEW_JOURNAL_ALL_TITLE
    else:
        chosen = _filter_range(rows, rng)
        title = messages.VIEW_JOURNAL_TITLE.format(
            start=day_ru(rng[0]), end=day_ru(rng[1])
        )
    print(title)
    if chosen:
        print("\n".join(journal_view(chosen)))
    return 0


def run_credits(root):
    """Просмотр кредитов: весь список."""
    rows = sort_credits(read_table(root, CREDITS_FILE_NAME))
    print(messages.VIEW_CREDITS_TITLE)
    if rows:
        print("\n".join(credits_view(rows)))
    return 0
