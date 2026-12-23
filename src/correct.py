"""Команды исправлений §9.7: 'исправь' (reverse+new) и 'перекласс' (RECLASS).

Фаза А.4.3. Исходная строка не трогается - в конец журнала дописываются:
- исправь: пара reverse ('отмена ошибочной записи') + new ('корректная
  запись'), обе со ссылкой Ref на ID исходной, с экономической датой
  исходной и пустым Balance (D-019 (всегда с пустым Balance)). Нетто-эффект = корректная запись;
- перекласс: RECLASS - Sign пустой, Amount 0.00, новый EffCategory,
  пустой Balance; последний RECLASS на строку побеждает (§9.7).

Исправлять можно только исходные операции (Ref пуст). Публикация общая
с 'записью'. Сборка строк - чистые
функции (reverse_line/corrected_line/reclass_line), диалог - на краях.
"""

import re
from datetime import date
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

import cli
import confirm
import cli
import consumption
import correct
import entry
import messages
import publication
import storage

SOURCE_NAME = "user_data.md"
TWOPLACES = Decimal("0.01")


def find_row(rows, rid):
    """Ячейки строки с ID rid; None - не найдена (ищем исходную, §9.7)."""
    for line in rows:
        cells = confirm.fields(line)
        if cells[0] == rid:
            return cells
    return None


def is_correction(cells):
    """Строка - сама корректировка (Ref непуст): исправлять ее нельзя.
    '-' - пустой заполнитель, не ссылка."""
    ref = cells[11].strip()
    return bool(ref) and ref != "-"


def reverse_line(orig, row_id):
    """Строка reverse: тот же тип/категории/сумма, противоположный знак,
    экономическая дата исходной, пустой Balance, Ref на исходную (§9.7)."""
    sign = "+" if orig[2] == "-" else "-"
    return entry.build_line(
        row_id=row_id,
        day=orig[1],
        sign=sign,
        op_type=orig[3],
        category=orig[4],
        eff_category=orig[5],
        amount=orig[6],
        period=orig[7],
        start=orig[8],
        ref=orig[0],
        comment="отмена ошибочной записи",
    )


def corrected_line(orig, row_id, amount):
    """Строка new: исправленная сумма (2 знака на выводе, §6.9), остальное
    как у исходной, пустой Balance, Ref на исходную."""
    fixed = Decimal(amount).quantize(TWOPLACES, rounding=ROUND_HALF_UP)
    return entry.build_line(
        row_id=row_id,
        day=orig[1],
        sign=orig[2],
        op_type=orig[3],
        category=orig[4],
        eff_category=orig[5],
        amount=fixed,
        period=orig[7],
        start=orig[8],
        ref=orig[0],
        comment="корректная запись",
    )


def reclass_line(orig, row_id, new_eff):
    """Строка RECLASS (§9.7, §17-36): Sign пустой, Amount 0.00, дата
    исходной, EffCategory = новый компонент, Balance пустой,
    Category 'было→стало', Ref на исходную."""
    return entry.build_line(
        row_id=row_id,
        day=orig[1],
        sign="",
        op_type="RECLASS",
        category=f"{orig[4]}→{new_eff}",
        eff_category=new_eff,
        amount="0.00",
        ref=orig[0],
        comment="переклассификация",
    )


def stock_period_fix_pair(orig, rev_id, new_id, new_total_days):
    """Пара reverse+new для правки периода STOCK (D-021 (правка периода STOCK), §9.7).

    Честный пересчет всей позиции: reverse полностью гасит исходный
    график (прошлое и будущее), new вводит его заново - полная сумма,
    исходный Start, новая общая длительность. Нетто-эффект: таяние
    amount/new_total в день на всем окне - как если бы запись изначально
    была с таким периодом; пересчет факта месяца (L_fact) не стирает
    прошлое потребление. None - новый период совпадает со старым.
    """
    old_period = int(orig[7].strip().rstrip("d"))
    if new_total_days == old_period:
        return None
    fixed = entry.build_line(
        row_id=new_id,
        day=orig[1],
        sign=orig[2],
        op_type=orig[3],
        category=orig[4],
        eff_category=orig[5],
        amount=Decimal(orig[6]).quantize(TWOPLACES, rounding=ROUND_HALF_UP),
        period=f"{new_total_days}d",
        start=orig[8].strip(),
        ref=orig[0],
        comment="корректный период покрытия",
    )
    return reverse_line(orig, rev_id), fixed


_month_words = {
    "январь": 1,
    "января": 1,
    "февраль": 2,
    "февраля": 2,
    "март": 3,
    "марта": 3,
    "апрель": 4,
    "апреля": 4,
    "май": 5,
    "мая": 5,
    "июнь": 6,
    "июня": 6,
    "июль": 7,
    "июля": 7,
    "август": 8,
    "августа": 8,
    "сентябрь": 9,
    "сентября": 9,
    "октябрь": 10,
    "октября": 10,
    "ноябрь": 11,
    "ноября": 11,
    "декабрь": 12,
    "декабря": 12,
}


def resolve_start_month(raw, today):
    """месяц начала в формате гггг-мм из текста пользователя; none - неверный ввод.

    принимает букву т и слова текущий месяц, форматы год-месяц, месяц.год и
    месяц словом с годом, а также полную дату гггг-мм-дд (берется ее месяц).
    голый месяц без года отклоняется, чтобы год не угадывался за пользователя.
    """
    text = (raw or "").strip().lower()
    if text in ("т", "текущий месяц"):
        return today.strftime("%Y-%m")
    m_iso_day = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", text)
    if m_iso_day:
        try:
            parsed = date.fromisoformat(text)
        except ValueError:
            return None
        return parsed.strftime("%Y-%m")
    m_year_first = re.fullmatch(r"(\d{4})[-.](\d{1,2})", text)
    if m_year_first:
        year = int(m_year_first.group(1))
        month = int(m_year_first.group(2))
    else:
        m_month_first = re.fullmatch(r"(\d{1,2})[-.](\d{4})", text)
        if m_month_first:
            month = int(m_month_first.group(1))
            year = int(m_month_first.group(2))
        else:
            parts = text.split()
            if (
                len(parts) == 2
                and parts[0] in _month_words
                and re.fullmatch(r"\d{4}", parts[1])
            ):
                month = _month_words[parts[0]]
                year = int(parts[1])
            elif (
                len(parts) == 2
                and parts[1] in _month_words
                and re.fullmatch(r"\d{4}", parts[0])
            ):
                month = _month_words[parts[1]]
                year = int(parts[0])
            else:
                return None
    if not 1 <= month <= 12:
        return None
    return f"{year:04d}-{month:02d}"


def resolve_measure_date(raw, today):
    """дата пользования из ввода (гггг-мм-дд, с или слово сегодня); none - неверно."""
    text = (raw or "").strip().lower()
    if text in ("с", "сегодня"):
        return today
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
        return None
    try:
        return date.fromisoformat(text)
    except ValueError:
        return None


def measurement_fix_pair(orig, rev_id, new_id, period, start):
    """пара reverse+new для закрытия замера: точные period и start, без тега.

    исходная строка и reverse выводятся из расчетов через
    correction_excluded_ids, new участвует как подтвержденная позиция.
    если у исходной пустой period, в комментарий reverse ставится тег
    [provisional-period], иначе валидатор отклонит пустой период без метки.
    """
    rev_comment = "отмена ошибочной записи"
    if not (orig[7] or "").strip():
        rev_comment = f"{rev_comment} {consumption.PROVISIONAL_TAG}"
    rev = entry.build_line(
        row_id=rev_id,
        day=orig[1],
        sign="+" if orig[2] == "-" else "-",
        op_type=orig[3],
        category=orig[4],
        eff_category=orig[5],
        amount=orig[6],
        period=orig[7],
        start=orig[8],
        ref=orig[0],
        comment=rev_comment,
    )
    fixed = entry.build_line(
        row_id=new_id,
        day=orig[1],
        sign=orig[2],
        op_type=orig[3],
        category=orig[4],
        eff_category=orig[5],
        amount=Decimal(orig[6]).quantize(TWOPLACES, rounding=ROUND_HALF_UP),
        period=period,
        start=start,
        ref=orig[0],
        comment="подтвержденный период",
    )
    return rev, fixed


def has_correction(rows, rid):
    """На строку rid уже ссылается корректировка (Ref == rid, §9.7) -
    повторная правка запрещена: исправляем только исходные операции."""
    for line in rows:
        cells = confirm.fields(line)
        if len(cells) > 11 and cells[11].strip() == rid:
            return True
    return False


def _publish(root, src, lines, rows, new_lines):
    """Дописать строки после последней записи журнала, затем опубликовать."""
    anchor = lines.index(rows[-1]) + 1
    for offset, new_line in enumerate(new_lines):
        lines.insert(anchor + offset, new_line)
    storage.write_atomic(src, lines)
    for new_line in new_lines:
        print(f"  {new_line.strip()}")
    return publication.publish(root)


def _load(root):
    """Исходник и строки журнала; (None, None) - исходник не найден."""
    src = root / "data" / SOURCE_NAME
    if not src.exists():
        print(messages.SOURCE_NOT_FOUND)
        return None, None
    lines = src.read_text(encoding="utf-8").splitlines()
    return src, (lines, confirm.journal_rows(lines))


def ask_measure_values(orig, today):
    """Вопросы точных значений при закрытии замера; None - отмена вводом выхода."""
    if orig[3] == "STOCK":
        purchase_day = date.fromisoformat(orig[1].strip())
        start_day = None
        while start_day is None:
            raw = input(messages.MEASURE_START_DATE_PROMPT)
            if cli.is_back(raw):
                return None
            start_day = resolve_measure_date(raw, today)
            if start_day is None:
                print(messages.ECON_DATE_BAD)
                continue
            if start_day < purchase_day:
                print(
                    messages.START_BEFORE_PURCHASE.format(
                        purchase_day=purchase_day.isoformat()
                    )
                )
                start_day = None
        end_day = None
        while end_day is None:
            raw = input(messages.MEASURE_END_DATE_PROMPT)
            if cli.is_back(raw):
                return None
            end_day = resolve_measure_date(raw, today)
            if end_day is None:
                print(messages.ECON_DATE_BAD)
                continue
            if end_day < start_day:
                print(messages.PERIOD_END_BEFORE_START)
                end_day = None
        days = (end_day - start_day).days + 1
        return f"{days}d", start_day.isoformat()
    if orig[3] == "RARE":
        start_month = None
        while start_month is None:
            raw = input(messages.MEASURE_START_MONTH_PROMPT)
            if cli.is_back(raw):
                return None
            start_month = resolve_start_month(raw, today)
            if start_month is None:
                print(messages.MEASURE_START_MONTH_BAD)
        period = None
        while period is None:
            raw = input(messages.MEASURE_MONTHS_PROMPT)
            if cli.is_back(raw):
                return None
            period = entry.resolve_unit_period(raw, "m", 1, 60)
            if period is None:
                print(messages.PERIOD_MONTHS_BAD)
        return period, start_month
    return None


def close_measurement(root, src, lines, rows, orig, today):
    """Собрать пару закрытия замера после подтверждения и опубликовать."""
    values = ask_measure_values(orig, today)
    if values is None:
        return 1
    period, start = values
    while True:
        raw = input(messages.MEASURE_CONFIRM_PROMPT)
        if cli.is_back(raw):
            return 1
        answer = cli.resolve_yes_no(raw)
        if answer is None:
            print(messages.YES_NO_BAD)
            continue
        break
    if answer == "no":
        return 1
    rev_id = entry.next_id(rows, today)
    new_id = entry.next_id(rows + [reverse_line(orig, rev_id)], today)
    pair = measurement_fix_pair(orig, rev_id, new_id, period, start)
    print(messages.CORRECT_PERIOD_ADDED)
    return _publish(root, src, lines, rows, list(pair))


def close_measurement_by_id(root, rid, today=None):
    """Закрытие замера по ID действующей provisional-строки; код возврата CLI."""
    if today is None:
        today = date.today()
    src, data = _load(root)
    if src is None:
        return 1
    lines, rows = data
    orig = find_row(rows, rid)
    if orig is None or orig[3] not in ("STOCK", "RARE"):
        print(messages.VIEW_PERIOD_NOT_PROVISIONAL)
        return 1
    if consumption.PROVISIONAL_TAG.lower() not in (orig[12] or "").lower():
        print(messages.VIEW_PERIOD_NOT_PROVISIONAL)
        return 1
    if has_correction(rows, orig[0]):
        print(messages.CORRECT_ALREADY_FIXED.format(rid=orig[0]))
        return 1
    return close_measurement(root, src, lines, rows, orig, today)


def run_fix(root):
    """'исправь': reverse+new для ошибки суммы (§9.7, §17-20)."""
    src, data = _load(root)
    if src is None:
        return 1
    lines, rows = data
    today = date.today()

    rid = input(messages.CORRECT_ID_PROMPT).strip()
    orig = find_row(rows, rid)
    if orig is None:
        print(messages.CORRECT_NOT_FOUND.format(rid=rid))
        return 1
    if is_correction(orig):
        print(messages.CORRECT_IS_CORRECTION.format(rid=rid))
        return 1
    if orig[3] == "INFO":
        print(messages.CORRECT_BAD_TYPE.format(typ=orig[3]))
        return 1
    if has_correction(rows, orig[0]):
        print(messages.CORRECT_ALREADY_FIXED.format(rid=orig[0]))
        return 1
    if orig[3] in ("STOCK", "RARE"):
        what = cli.choose(
            [
                (("сумма", "s"), messages.FIX_WHAT_SUM),
                (("период", "p"), messages.FIX_WHAT_PERIOD),
            ],
            default=0,
        )
        if what == 1:
            return _fix_period(root, src, lines, rows, orig, today)

    print(messages.CORRECT_SUM_RULE)
    print(f"  | {' | '.join(orig)} |")
    raw = input(messages.CORRECT_AMOUNT_PROMPT).strip().replace(",", ".")
    try:
        amount = Decimal(raw)
    except InvalidOperation:
        print(messages.NOT_A_NUMBER.format(raw=raw))
        return 1
    if amount <= 0:
        print(messages.AMOUNT_NOT_POSITIVE)
        return 1
    if amount == Decimal(orig[6]):
        print(messages.CORRECT_SAME_AMOUNT)
        return 1

    rev_id = entry.next_id(rows, today)
    new_id = entry.next_id(rows + [reverse_line(orig, rev_id)], today)
    pair = [reverse_line(orig, rev_id), corrected_line(orig, new_id, amount)]
    print(messages.CORRECT_ADDED)
    return _publish(root, src, lines, rows, pair)


def _fix_period(root, src, lines, rows, orig, today):
    """Правка периода покрытия STOCK (в днях) или RARE (в месяцах) с переспросом."""
    if has_correction(rows, orig[0]):
        print(messages.CORRECT_ALREADY_FIXED.format(rid=orig[0]))
        return 1
    period_raw = (orig[7] or "").strip()
    is_stock = orig[3] == "STOCK"
    prompt = (
        messages.FIX_PERIOD_DAYS_PROMPT
        if is_stock
        else messages.FIX_PERIOD_MONTHS_PROMPT
    )
    bad_message = (
        messages.FIX_PERIOD_DAYS_BAD if is_stock else messages.PERIOD_MONTHS_BAD
    )
    max_value = None if is_stock else 60
    unit = "d" if is_stock else "m"

    while True:
        raw = input(prompt)
        if cli.is_back(raw):
            return 1
        period = entry.resolve_unit_period(raw, unit, 1, max_value)
        if period is None:
            print(bad_message)
            continue
        if period == period_raw:
            print(messages.CORRECT_PERIOD_SAME)
            continue
        break

    rev_id = entry.next_id(rows, today)
    new_id = entry.next_id(rows + [reverse_line(orig, rev_id)], today)
    pair = measurement_fix_pair(orig, rev_id, new_id, period, (orig[8] or "").strip())
    print(messages.CORRECT_PERIOD_ADDED)
    return _publish(root, src, lines, rows, list(pair))


def run_reclass(root):
    """'перекласс': RECLASS для ошибки категории (§9.7, §17-21/36)."""
    src, data = _load(root)
    if src is None:
        return 1
    lines, rows = data
    today = date.today()

    rid = input(messages.RECLASS_ID_PROMPT).strip()
    orig = find_row(rows, rid)
    if orig is None:
        print(messages.CORRECT_NOT_FOUND.format(rid=rid))
        return 1
    if is_correction(orig):
        print(messages.CORRECT_IS_CORRECTION.format(rid=rid))
        return 1
    if orig[3] not in ("REG", "STOCK", "RARE"):
        print(messages.RECLASS_BAD_TYPE.format(typ=orig[3]))
        return 1
    if has_correction(rows, orig[0]):
        print(messages.CORRECT_ALREADY_FIXED.format(rid=orig[0]))
        return 1

    options = "/".join(consumption.LABELS.values())
    labels = list(consumption.LABELS.values())
    idx = cli.choose(tuple(((label.lower(),), label) for label in labels))
    if idx is None:
        return 1
    new_eff = labels[idx]
    if new_eff == orig[5]:
        print(messages.RECLASS_SAME_EFF)
        return 1

    row_id = entry.next_id(rows, today)
    print(messages.RECLASS_ADDED)
    return _publish(root, src, lines, rows, [reclass_line(orig, row_id, new_eff)])
