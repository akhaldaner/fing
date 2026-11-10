"""Команды исправлений §9.7: «исправь» (reverse+new) и «перекласс» (RECLASS).

Фаза А.4.3. Исходная строка не трогается — в конец журнала дописываются:
- исправь: пара reverse («отмена ошибочной записи») + new («корректная
  запись»), обе со ссылкой Ref на ID исходной, с экономической датой
  исходной и пустым Balance (D-021). Нетто-эффект = корректная запись;
- перекласс: RECLASS — Sign пустой, Amount 0.00, новый EffCategory,
  пустой Balance; последний RECLASS на строку побеждает (§9.7).

Исправлять можно только исходные операции (Ref пуст). Публикация — та же
цепочка convert -> validate, что у «записи». Сборка строк — чистые
функции (reverse_line/corrected_line/reclass_line), диалог — на краях.
"""

from datetime import date
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

import confirm
import consumption
import entry
import messages

SOURCE_NAME = "user_data.md"
TWOPLACES = Decimal("0.01")


def find_row(rows, rid):
    """Ячейки строки с ID rid; None — не найдена (ищем исходную, §9.7)."""
    for line in rows:
        cells = confirm.fields(line)
        if cells[0] == rid:
            return cells
    return None


def is_correction(cells):
    """Строка — сама корректировка (Ref непуст): исправлять её нельзя."""
    return bool(cells[11].strip())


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
    Category «было→стало», Ref на исходную."""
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
    """Исходник и строки журнала; (None, None) — исходник не найден."""
    src = root / "data" / SOURCE_NAME
    if not src.exists():
        print(messages.SOURCE_NOT_FOUND)
        return None, None
    lines = src.read_text(encoding="utf-8").splitlines()
    return src, (lines, confirm.journal_rows(lines))


def run_fix(root):
    """«исправь»: reverse+new для ошибки суммы (§9.7, §17-20)."""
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


def run_reclass(root):
    """«перекласс»: RECLASS для ошибки категории (§9.7, §17-21/36)."""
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

    options = "/".join(consumption.LABELS.values())
    raw = input(messages.RECLASS_EFF_PROMPT).strip()
    valid = {label.lower(): label for label in consumption.LABELS.values()}
    new_eff = valid.get(raw.lower())
    if new_eff is None:
        print(messages.RECLASS_EFF_UNKNOWN.format(raw=raw, options=options))
        return 1
    if new_eff == orig[5]:
        print(messages.RECLASS_SAME_EFF)
        return 1

    row_id = entry.next_id(rows, today)
    print(messages.RECLASS_ADDED)
    return _publish(root, src, lines, rows, [reclass_line(orig, row_id, new_eff)])
