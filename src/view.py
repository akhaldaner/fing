"""Просмотр списков (пролог фазы В, 24.11): трансляция CSV-сборки в таблицы
пользовательского слоя. Чистое ядро (day_ru, money_ru, parse_range,
build_table, три вида) тестируется без печати; ввод-вывод только в run_*
(D-008 (чистые функции)). Обрезки текста нет (решение 24.11): колонки
ровные по естественной ширине, поле показывается целиком."""

import csv
import shutil
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path

import cli
import correct
import consumption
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


def build_table(header, rows, width=None):
    """Список строк таблицы: ровные колонки, запись - одна строка.
    Деньги (оканчиваются на ' ₽') вправо, остальное влево. Обрезки нет.
    width - ширина окна (по умолчанию shutil.get_terminal_size,
    fallback 80): если таблица шире окна - карточный вид, каждая
    запись блоком 'Поле: значение', записи разделены линией. Так
    вывод читабелен при любом размере окна без потери данных."""
    if width is None:
        width = shutil.get_terminal_size((80, 24)).columns
    table = [list(header)] + [[str(cell) for cell in row] for row in rows]
    widths = [max(len(row[i]) for row in table) for i in range(len(header))]

    def render_line(row):
        cells = []
        for i, cell in enumerate(row):
            if cell.endswith(" ₽"):
                cells.append(cell.rjust(widths[i]))
            else:
                cells.append(cell.ljust(widths[i]))
        return "  ".join(cells).rstrip()

    lines = [render_line(table[0])]
    lines.append("  ".join("-" * w for w in widths))
    for row in table[1:]:
        lines.append(render_line(row))

    if max(len(line) for line in lines) <= width:
        return lines

    # узкое окно: карточки. Поле и значение на одной строке,
    # метки выровнены, информация не теряется.
    label_width = max(len(h) for h in header) + 1  # метка + двоеточие
    blocks = []
    for row in table[1:]:
        blocks.append(
            [
                f"{(header[i] + ':'):<{label_width}}{row[i]}".rstrip()
                for i in range(len(header))
            ]
        )
    longest = max(len(line) for block in blocks for line in block)
    out = []
    for pos, block in enumerate(blocks):
        if pos:
            out.append("─" * longest)
        out.extend(block)
    return out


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
    confirmations = 0
    body = []
    for row in rows:
        if (row.get("type") or "").strip().upper() == "INFO" and (
            row.get("category") or ""
        ).strip() == "balance_confirmation":
            confirmations += 1
            continue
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
    lines = build_table(messages.VIEW_JOURNAL_HEADER, body, width=width)
    if confirmations:
        lines = lines + [
            "",
            messages.VIEW_CONFIRMATIONS_COUNT.format(count=confirmations),
        ]
    return lines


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
    None при слове из единого словаря (cli.is_back). Нераспознанный ввод - переспрос, без потери места.
    """
    while True:
        raw = input(messages.VIEW_RANGE_PROMPT.format(default=default_label))
        raw = raw.strip().lower()
        if cli.is_back(raw):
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


def split_period_rows(rows):
    """Действующие STOCK/RARE в две группы: сначала с тегом [provisional-period].

    Отмененные и замененные цепочками корректировок строки исключены
    (consumption.correction_excluded_ids). Обе группы по дате, стабильно.
    """
    excluded = consumption.correction_excluded_ids(rows)
    provisional, confirmed = [], []
    for item in rows:
        if (item.get("type") or "").strip().upper() not in ("STOCK", "RARE"):
            continue
        if (item.get("id") or "") in excluded:
            continue
        target = provisional if consumption.is_provisional(item) else confirmed
        target.append(item)
    key = lambda item: (item.get("date", ""), item.get("id", ""))
    return sorted(provisional, key=key), sorted(confirmed, key=key)


def periods_view(rows):
    """Строки таблицы периодов: пустой период показан пометкой."""
    body = []
    for item in rows:
        period = (item.get("period") or "").strip()
        body.append(
            [
                item.get("id", ""),
                _day_cell(item.get("date", "")),
                _day_cell(item.get("start", "")),
                item.get("category", ""),
                money_ru(item.get("amount", "")),
                period or messages.VIEW_PERIOD_UNKNOWN,
            ]
        )
    return build_table(messages.VIEW_PERIOD_HEADER, body)


def print_periods(root):
    """Чистая печать позиций STOCK/RARE двумя группами без вопросов ввода."""
    rows = read_table(root, JOURNAL_FILE_NAME)
    provisional, confirmed = split_period_rows(rows)
    if not provisional and not confirmed:
        print(messages.VIEW_PERIODS_EMPTY)
        return 0
    print(messages.VIEW_PERIODS_PROVISIONAL_TITLE)
    if provisional:
        print("\n".join(periods_view(provisional)))
    else:
        print(messages.VIEW_PERIODS_GROUP_EMPTY)
    print(messages.VIEW_PERIODS_CONFIRMED_TITLE)
    if confirmed:
        print("\n".join(periods_view(confirmed)))
    else:
        print(messages.VIEW_PERIODS_GROUP_EMPTY)
    return 0


def run_periods(root):
    """Команда период: группы позиций и закрытие замера по выбору (D-079 (период и замер))."""
    print_periods(root)
    rows = read_table(root, JOURNAL_FILE_NAME)
    provisional, _confirmed = split_period_rows(rows)
    if not provisional:
        return 0
    while True:
        raw = input(messages.VIEW_PERIOD_CLOSE_PROMPT)
        if cli.is_back(raw):
            return 1
        answer = cli.resolve_yes_no(raw)
        if answer is None:
            print(messages.YES_NO_BAD)
            continue
        break
    if answer == "no":
        return 0
    ids = {item.get("id", "") for item in provisional}
    while True:
        rid = input(messages.VIEW_PERIOD_ID_PROMPT).strip()
        if cli.is_back(rid):
            return 1
        if rid not in ids:
            print(messages.VIEW_PERIOD_NOT_PROVISIONAL)
            continue
        break
    code = correct.close_measurement_by_id(root, rid)
    print_periods(root)
    return code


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
