"""Команды исправлений §9.7: 'исправь' (reverse+new) и 'перекласс' (RECLASS).

Фаза А.4.3. Исходная строка не трогается - в конец журнала дописываются:
- исправь: пара reverse ('отмена ошибочной записи') + new ('корректная
  запись'), обе со ссылкой Ref на ID исходной, с экономической датой
  исходной и пустым Balance (D-019 (всегда с пустым Balance)). Нетто-эффект = корректная запись;
- перекласс: RECLASS - Sign пустой, Amount 0.00, новый EffCategory,
  пустой Balance; последний RECLASS на строку побеждает (§9.7).

Исправлять можно только исходные операции (Ref пуст). Публикация - та же
цепочка convert -> validate, что у 'записи'. Сборка строк - чистые
функции (reverse_line/corrected_line/reclass_line), диалог - на краях.
"""

import re
from datetime import date
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

import cli
import confirm
import consumption
import entry
import messages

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


def has_correction(rows, rid):
    """На строку rid уже ссылается корректировка (Ref == rid, §9.7) -
    повторная правка запрещена: исправляем только исходные операции."""
    for line in rows:
        cells = confirm.fields(line)
        if len(cells) > 11 and cells[11].strip() == rid:
            return True
    return False


def _publish(root, src, lines, rows, new_lines):
    """Дописать строки после последней записи журнала, затем convert+validate."""
    anchor = lines.index(rows[-1]) + 1
    for offset, new_line in enumerate(new_lines):
        lines.insert(anchor + offset, new_line)
    src.write_text("\n".join(lines) + "\n", encoding="utf-8")
    for new_line in new_lines:
        print(f"  {new_line.strip()}")
    return confirm.convert_and_validate(root)


def _load(root):
    """Исходник и строки журнала; (None, None) - исходник не найден."""
    src = root / "data" / SOURCE_NAME
    if not src.exists():
        print(messages.SOURCE_NOT_FOUND)
        return None, None
    lines = src.read_text(encoding="utf-8").splitlines()
    return src, (lines, confirm.journal_rows(lines))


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
    if orig[3] == "STOCK":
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
    """Правка периода покрытия STOCK (Б.6, D-021 (правка периода STOCK)): диалог и публикация."""
    period_raw = (orig[7] or "").strip()
    if not re.fullmatch(r"\d+d", period_raw):
        print(messages.CORRECT_PERIOD_BAD_STOCK.format(raw=period_raw))
        return 1
    if has_correction(rows, orig[0]):
        print(messages.CORRECT_ALREADY_FIXED.format(rid=orig[0]))
        return 1

    raw = input(messages.CORRECT_PERIOD_PROMPT).strip().lower()
    m = re.fullmatch(r"(\d+)d", raw)
    if not m or int(m.group(1)) <= 0:
        print(messages.PERIOD_INVALID.format(raw=raw))
        return 1
    new_total = int(m.group(1))
    if new_total == int(period_raw.rstrip("d")):
        print(messages.CORRECT_PERIOD_SAME)
        return 1

    rev_id = entry.next_id(rows, today)
    new_id = entry.next_id(rows + [reverse_line(orig, rev_id)], today)
    pair = stock_period_fix_pair(orig, rev_id, new_id, new_total)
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
