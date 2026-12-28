"""Команды исправлений spec:error-corrections: 'исправь' (reverse+new) и 'перекласс' (RECLASS).

Фаза А.4.3. Исходная строка не трогается - в конец журнала дописываются:
- исправь: пара reverse ('отмена ошибочной записи') + new ('корректная
  запись'), обе со ссылкой Ref на ID исходной, с экономической датой
  исходной и пустым Balance (D-019 (всегда с пустым Balance)). Нетто-эффект = корректная запись;
- перекласс: RECLASS - Sign пустой, Amount 0.00, новый EffCategory,
  пустой Balance; последний RECLASS на строку побеждает (spec:error-corrections).

Исправлять можно только исходные операции (Ref пуст). Публикация общая
с 'записью'. Сборка строк - чистые
функции (reverse_line/corrected_line/reclass_line), диалог - на краях.
"""

import re
from datetime import date
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

import cli
import confirm
import consumption
import dates
import entry
import messages
import publication
import storage

SOURCE_NAME = "user_data.md"
TWOPLACES = Decimal("0.01")


def find_row(rows, rid):
    """Ячейки строки с ID rid; None - не найдена (ищем исходную, spec:error-corrections)."""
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


def _comment_with_provisional(orig, comment):
    """Сохранить тег неизвестного периода при замене комментария."""
    tag = consumption.PROVISIONAL_TAG
    if len(orig) > 12 and tag in orig[12]:
        return f"{comment} {tag}"
    return comment


def reverse_line(orig, row_id):
    """Строка reverse: тот же тип/категории/сумма, противоположный знак,
    экономическая дата исходной, пустой Balance, Ref на исходную (spec:error-corrections)."""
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
        comment=_comment_with_provisional(orig, "отмена ошибочной записи"),
    )


def corrected_line(orig, row_id, amount):
    """Строка new: исправленная сумма (2 знака на выводе, spec:money-rounding), остальное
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
        comment=_comment_with_provisional(orig, "корректная запись"),
    )


def reclass_line(orig, row_id, new_eff):
    """Строка RECLASS (spec:error-corrections, spec:scn-reclass-cat-a-to-b-zero-amount-balance): Sign пустой, Amount 0.00, дата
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
    """Пара reverse+new для правки периода STOCK (D-021 (правка периода STOCK), spec:error-corrections).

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
    """Строка rid уже отменена или заменена денежной корректировкой (spec:error-corrections).

    RECLASS не считается денежной правкой и исправления суммы не блокирует.
    """
    if not rid:
        return False
    for line in rows:
        cells = confirm.fields(line)
        if (
            len(cells) > 11
            and cells[3].strip().upper() != "RECLASS"
            and cells[11].strip() == rid
        ):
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


def _money2(value):
    """Формат суммы для вывода: пробел тысяч и два знака после точки."""
    quantized = value.quantize(TWOPLACES, rounding=ROUND_HALF_UP)
    return f"{quantized:,.2f}".replace(",", " ")


def resolve_fix_target(raw):
    """Разбор ответа об объекте правки: operation, balance или None."""
    if raw is None:
        return None
    low = raw.strip().lower()
    if low in ("з", "запись", "запись операции", "операция", "1"):
        return "operation"
    if low in ("о", "остаток", "остаток на счете", "баланс", "2"):
        return "balance"
    return None


def ask_fix_target():
    """Первый вопрос исправь: запись операции или остаток на счете."""
    while True:
        raw = input(messages.FIX_TARGET_PROMPT)
        if cli.is_back(raw):
            return None
        target = resolve_fix_target(raw)
        if target is not None:
            return target
        print(messages.FIX_TARGET_BAD)


def recon_line(row_id, day, current_cash, bank_amount):
    """Строка RECON: новый Balance банка и модуль дельты со знаком направления."""
    bank = Decimal(str(bank_amount).strip().replace(",", ".")).quantize(
        TWOPLACES, rounding=ROUND_HALF_UP
    )
    current = Decimal(str(current_cash)).quantize(TWOPLACES, rounding=ROUND_HALF_UP)
    delta = bank - current
    sign = "-" if delta < 0 else "+"
    return entry.build_line(
        row_id=row_id,
        day=day,
        sign=sign,
        op_type="RECON",
        category="сверка с банком",
        eff_category="-",
        amount=str(abs(delta)),
        period="",
        start="",
        balance=str(bank),
        cashback="",
        ref="",
        comment="сверка остатка с банком",
    )


def fix_candidates(rows, limit=15, date_from=None, date_to=None):
    """Доступные для правки исходные записи: новые сверху, срез до limit."""
    ref_ids = set()
    parsed = []
    for pos, row in enumerate(rows):
        cells = confirm.fields(row)
        if (
            len(cells) > 11
            and cells[3] != "RECLASS"
            and cells[11].strip()
        ):
            ref_ids.add(cells[11].strip())
        parsed.append((pos, cells))
    result = []
    for pos, cells in parsed:
        if cells[3] in ("INFO", "RECLASS", "RECON"):
            continue
        if is_correction(cells) or cells[0] in ref_ids:
            continue
        try:
            day = date.fromisoformat(cells[1])
        except ValueError:
            continue
        if date_from is not None and day < date_from:
            continue
        if date_to is not None and day > date_to:
            continue
        result.append((day, pos, cells))
    result.sort(key=lambda item: (item[0], item[1]), reverse=True)
    picked = [item[2] for item in result]
    return picked[:limit] if limit is not None else picked


def _show_fix_candidates(current):
    """Печать пронумерованного списка записей: дата, категория, тип, сумма."""
    for index, cells in enumerate(current, 1):
        day_text = cells[1]
        try:
            day_text = date.fromisoformat(cells[1]).strftime("%d.%m.%Y")
        except ValueError:
            pass
        try:
            amount_text = _money2(Decimal(cells[6]))
        except InvalidOperation:
            amount_text = cells[6]
        print(
            f"  {index}. {day_text} | {cells[4]} | {cells[3]} | {cells[2]}{amount_text}"
        )


def choose_fix_row(rows, today):
    """Выбор записи цифрой из списка, по периоду дат (П) или полному ID."""
    current = fix_candidates(rows, limit=15)
    print(messages.FIX_PICK_HINT)
    while True:
        if not current:
            print(messages.FIX_PICK_EMPTY)
        _show_fix_candidates(current)
        raw = input(messages.FIX_PICK_PROMPT)
        if cli.is_back(raw):
            return None
        low = raw.strip().lower()
        if low in ("п", "p", "период", "показать", "показать за период дат"):
            raw_from = input(messages.FIX_RANGE_FROM_PROMPT)
            if cli.is_back(raw_from):
                return None
            raw_to = input(messages.FIX_RANGE_TO_PROMPT)
            if cli.is_back(raw_to):
                return None
            date_from = resolve_measure_date(raw_from, today)
            date_to = resolve_measure_date(raw_to, today)
            if date_from is None or date_to is None or date_from > date_to:
                print(messages.FIX_RANGE_BAD)
                continue
            current = fix_candidates(
                rows, limit=None, date_from=date_from, date_to=date_to
            )
            continue
        if raw.strip().isdigit():
            number = int(raw.strip())
            if 1 <= number <= len(current):
                return current[number - 1]
        found = find_row(rows, raw.strip())
        if found is not None:
            return found
        print(messages.FIX_PICK_BAD)


def _ask_bank_amount():
    """Запрос остатка банка с переспросом на мусоре; None - отмена."""
    while True:
        raw = input(messages.RECON_BANK_PROMPT)
        if cli.is_back(raw):
            return None
        text = raw.strip().replace(",", ".")
        try:
            value = Decimal(text)
        except InvalidOperation:
            print(messages.NOT_A_NUMBER.format(raw=raw.strip()))
            continue
        if not value.is_finite():
            print(messages.NOT_A_NUMBER.format(raw=raw.strip()))
            continue
        return value.quantize(TWOPLACES, rounding=ROUND_HALF_UP)


def _fix_balance(root, src, lines, rows, today):
    """Сверка остатка идет через общий разбор, без быстрого RECON."""
    import problem_solver

    return problem_solver.run_balance_check(root, src=src, lines=lines, rows=rows)


def record_open_balance_gap(root, src, lines, rows, current, bank):
    """Ответ Н: дельта не пишется в журнал, открытая задача CASH MEDIUM в слой D."""
    cur_s = current.quantize(TWOPLACES, rounding=ROUND_HALF_UP)
    bank_s = Decimal(bank).quantize(TWOPLACES, rounding=ROUND_HALF_UP)
    diff_s = bank_s - cur_s
    record = {
        "Opened": date.today().isoformat(),
        "Event": f"bank-balance-rejected; computed={cur_s}; bank={bank_s}; difference={diff_s}",
        "Class": "CASH",
        "Severity": "MEDIUM",
        "Status": "OPEN",
        "Action": messages.RECON_GAP_ACTION,
        "Due": "",
        "Resolution": "",
    }
    new_lines = confirm.add_d_record(lines, record, notify=print)
    storage.write_atomic(src, new_lines)
    print(messages.RECON_GAP_ADDED)
    return publication.publish(root)


def run_fix(root):
    """'исправь': правка записи reverse+new или сверка остатка с банком (spec:error-corrections, spec:cash-confirmation)."""
    src, data = _load(root)
    if src is None:
        return 1
    lines, rows = data
    today = date.today()

    target = ask_fix_target()
    if target is None:
        return 1
    if target == "balance":
        return _fix_balance(root, src, lines, rows, today)

    orig = choose_fix_row(rows, today)
    if orig is None:
        return 1
    rid = orig[0]
    if is_correction(orig):
        print(messages.CORRECT_IS_CORRECTION.format(rid=rid))
        return 1
    if orig[3] in ("INFO", "RECLASS", "RECON"):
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


def _chain_root_cells(rows, cells):
    """Корневая строка цепочки по Ref; для строки без Ref - она сама."""
    current = cells
    seen = set()
    while (
        current[3] != "RECLASS"
        and is_correction(current)
        and current[0] not in seen
    ):
        seen.add(current[0])
        parent = find_row(rows, current[11].strip())
        if parent is None:
            break
        current = parent
    return current


def run_reclass(root):
    """'перекласс': RECLASS для ошибки категории (spec:error-corrections, spec:scn-reclass-by-id-keeps-bank-moves-category, spec:scn-reclass-cat-a-to-b-zero-amount-balance)."""
    src, data = _load(root)
    if src is None:
        return 1
    lines, rows = data
    today = date.today()

    rid = input(messages.RECLASS_ID_PROMPT).strip()
    found = find_row(rows, rid)
    if found is None:
        print(messages.CORRECT_NOT_FOUND.format(rid=rid))
        return 1
    if is_correction(found):
        parent = find_row(rows, found[11].strip())
        if parent is None or found[2] != parent[2]:
            print(messages.CORRECT_IS_CORRECTION.format(rid=found[0]))
            return 1
    orig = _chain_root_cells(rows, found)
    if orig[3] not in ("REG", "STOCK", "RARE"):
        print(messages.RECLASS_BAD_TYPE.format(typ=orig[3]))
        return 1

    options = "/".join(consumption.LABELS.values())
    labels = list(consumption.LABELS.values())
    idx = cli.choose(tuple(((label.lower(),), label) for label in labels))
    if idx is None:
        return 1
    new_eff = labels[idx]
    current_eff = orig[5]
    for line in rows:
        cells = confirm.fields(line)
        if (
            len(cells) > 11
            and cells[3] == "RECLASS"
            and cells[11].strip() == orig[0]
            and cells[5]
        ):
            current_eff = cells[5]
    if new_eff == current_eff:
        print(messages.RECLASS_SAME_EFF)
        return 1

    row_id = entry.next_id(rows, today)
    print(messages.RECLASS_ADDED)
    return _publish(root, src, lines, rows, [reclass_line(orig, row_id, new_eff)])
