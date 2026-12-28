"""Кредитный домен (Фаза Г): свежесть портфеля, true-up, очередь P1.

Г.1: set_freshness - после DEBT-события портфель становится STALE (spec:debt-freshness,
R-CREDIT-01) без ручной правки MODEL (D-005 (user_data.md правит CLI)). Чистые функции (D-008 (чистые функции)):
на вход - данные, на выход - результат; ввода-вывода и диска нет,
тестируются напрямую (tests/test_debt.py).
"""

import re
from collections import namedtuple
import calendar
from datetime import date
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import confirm

FRESHNESS_PARAM = "DebtFreshness"


def _is_separator(cells):
    """Строка-разделитель markdown-таблицы (|---|:--:|)."""
    return bool(cells) and all(re.fullmatch(r":?-+:?", c) for c in cells)


def set_freshness(lines, value):
    """Заменить (или добавить) параметр DebtFreshness в блоке ### 4.1 MODEL.

    На вход - список строк исходника user_data.md; на выход - новый список
    строк (исходный не меняем, D-008 (чистые функции)). Параметр ищется только в ### 4.1:
    первая ячейка строки таблицы == 'DebtFreshness'; одноименное поле в
    других подблоках (### 4.4 и т.п.) не трогаем. Строки нет - добавляем
    в конец таблицы параметров (ручные правки запрещены, D-005 (user_data.md правит CLI)). Подблока
    нет - исходник возвращается без изменений: свежесть все равно станет
    STALE дефолтом конвертера (D-035 (сомнение STALE)), прогноз не исказится.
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


RollForwardResult = namedtuple(
    "RollForwardResult",
    ["expected", "difference", "within_tolerance", "freshness", "tolerance"],
)

BASIS_AFTER_PAYMENT = "AFTER_PAYMENT"
BASIS_BEFORE_PAYMENT = "BEFORE_PAYMENT"
_MIN_TOLERANCE = Decimal("100")  # spec:debt-rollforward: не меньше 100 ₽
_TOLERANCE_RATE = Decimal("0.0005")  # spec:debt-rollforward: и не меньше 0.05 % от остатка


def _money(value):
    """Строка/число → Decimal. Деньги входят строками, без float-шума."""
    return value if isinstance(value, Decimal) else Decimal(str(value))


def roll_forward(
    previous,
    basis,
    last_payment="0.00",
    interest="0.00",
    fees="0.00",
    draws="0.00",
    bank="0.00",
):
    """spec:debt-rollforward DebtRollForwardFunction: вход - строки, выход - результат.

    basis говорит, прошлый снимок до или после последнего платежа:
    AFTER_PAYMENT - платеж уже сидит в остатке, не трогаем;
    BEFORE_PAYMENT - платежа еще не было, вычитаем его из ожидаемого.
    Без basis формулу применять запрещено спекой: expected=None,
    freshness=NEEDS_INPUT - система честно просит данных, не угадывает.
    """
    prev = _money(previous)
    basis = (basis or "").strip().upper()
    if basis not in (BASIS_AFTER_PAYMENT, BASIS_BEFORE_PAYMENT):
        return RollForwardResult(None, None, False, "NEEDS_INPUT", None)

    expected = prev
    if basis == BASIS_BEFORE_PAYMENT:
        expected -= _money(last_payment)
    expected += _money(interest) + _money(fees) + _money(draws)

    difference = abs(expected - _money(bank))
    tolerance = max(_MIN_TOLERANCE, prev * _TOLERANCE_RATE)
    within = difference <= tolerance
    return RollForwardResult(
        expected,
        difference,
        within,
        "FRESH" if within else "STALE",
        tolerance,
    )


def set_rollforward(lines, fields):
    """Записать поля снимка в ### 4.4 DebtRollForward (стиль set_freshness).

    fields - словарь {имя поля: значение}. Существующие поля обновляются
    на месте, отсутствующие добавляются в конец таблицы 4.4. Другие
    подблоки (4.1, 4.5) не трогаем. Чистая функция: входные строки
    не меняем, на выходе - новый список (D-008 (чистые функции)).
    """
    section_start = None  # индекс строки '### 4.4 ...'
    last_row = None  # последняя строка таблицы 4.4
    targets = {}  # имя поля -> индекс существующей строки

    in_section = False
    for i, line in enumerate(lines):
        if line.startswith("### "):
            in_section = line.startswith("### 4.4")
            if in_section:
                section_start = i
            continue
        if line.startswith("## "):
            in_section = False
            continue
        if not in_section or not line.lstrip().startswith("|"):
            continue
        cells = confirm.fields(line)
        if len(cells) < 2 or cells[0].lower() == "field" or _is_separator(cells):
            continue
        last_row = i
        if cells[0] in fields:
            targets[cells[0]] = i

    if section_start is None:
        return lines

    result = lines[:]
    for name, value in fields.items():
        if name in targets:
            cells = confirm.fields(result[targets[name]])
            cells[1] = value
            result[targets[name]] = "| " + " | ".join(cells) + " |"
        else:
            new_line = f"| {name} | {value} |"
            if last_row is not None:
                result.insert(last_row + 1, new_line)
                last_row += 1
            else:
                result.insert(section_start + 1, new_line)
                last_row = section_start + 1
    return result


JournalEntry = namedtuple("JournalEntry", ["date", "typ", "amount"])
WindowPayments = namedtuple("WindowPayments", ["total", "count", "last_date"])

JOURNAL_ID_PREFIX = "A-"  # идентификаторы операций в журнале


def journal_entries(lines):
    """Переводчик строк журнала: (дата, тип, сумма) из каждой строки-факта.

    Знает формат таблицы журнала в одном месте: дата - вторая колонка,
    тип - четвертая, сумма - седьмая (модуль суммы; знак - свойство типа).
    Шапку, разделители и мусор молча пропускает.
    """
    entries = []
    for line in lines:
        if not line.lstrip().startswith("|"):
            continue
        cells = confirm.fields(line)
        if len(cells) < 7 or _is_separator(cells):
            continue
        if not cells[0].startswith(JOURNAL_ID_PREFIX):
            continue
        try:
            amount = _money(cells[6])
        except ArithmeticError:
            continue
        entries.append(JournalEntry(cells[1], cells[3].upper(), amount))
    return entries


def payments_in_window(entries, from_date, to_date):
    """Сумма кредитных платежей в окне: ПОСЛЕ from_date, ДО to_date включительно.

    from_date - прошлый снимок (его платеж уже учтен в том остатке),
    to_date - новый снимок. Несколько платежей в окне суммируются.
    """
    total = Decimal("0.00")
    count = 0
    last_date = None
    for entry in entries:
        if entry.typ != "DEBT":
            continue
        if not (from_date < entry.date <= to_date):
            continue
        total += entry.amount
        count += 1
        if last_date is None or entry.date > last_date:
            last_date = entry.date
    return WindowPayments(total, count, last_date)


def _set_field(lines, section, field, value):
    """Одно поручение Гекаты: в подблоке section переписать поле field.

    Строка поля есть - обновить на месте; нет - добавить в конец таблицы
    подблока. Шапки и разделители стражуются. Чистая функция.
    """
    section_start = None
    header_idx = None
    last_row = None
    target = None

    in_section = False
    for i, line in enumerate(lines):
        if line.startswith("### "):
            in_section = line.startswith(section)
            if in_section:
                section_start = i
            continue
        if line.startswith("## "):
            in_section = False
            continue
        if not in_section or not line.lstrip().startswith("|"):
            continue
        cells = confirm.fields(line)
        if not cells or _is_separator(cells):
            continue
        if cells[0].lower() in ("parameter", "field", "id"):
            header_idx = i
            continue
        last_row = i
        if cells[0] == field:
            target = i

    if section_start is None:
        return lines

    if target is not None:
        cells = confirm.fields(lines[target])
        cells[1] = value
        result = lines[:]
        result[target] = "| " + " | ".join(cells) + " |"
        return result

    new_line = f"| {field} | {value} |"
    result = lines[:]
    anchor = last_row if last_row is not None else header_idx
    result.insert(anchor + 1, new_line)
    return result


def apply_edits(lines, edits):
    """Райтер параметров: список поручений (подблок, поле, значение) - один проход.

    Каждое поручение исполняет _set_field; итог возвращается как новый
    список строк, входные не трогаем.
    """
    result = lines[:]
    for section, field, value in edits:
        result = _set_field(result, section, field, value)
    return result


# Райтер слоя D живет в confirm.py: там же сверка кассы.
# Имя сохранено - старые вызовы (update.py, тесты) не меняем.
add_d_record = confirm.add_d_record


def _credit_rows(lines):
    """Строки-данные таблицы CREDITS: список (индекс, ячейки).

    Знает формат секции ## 2: номер, остаток, платеж, ставка, дата
    следующего платежа, дата конца, эффект досрочки, статус, комментарий.
    Шапку и разделители пропускает. Индексы ячеек см. в active_credit_sum.
    """
    rows = []
    in_section = False
    for i, line in enumerate(lines):
        if line.startswith("## "):
            in_section = line.startswith("## 2.")
            continue
        if not in_section or not line.lstrip().startswith("|"):
            continue
        cells = confirm.fields(line)
        if not cells or _is_separator(cells):
            continue
        if cells[0].strip().lower() == "no":
            continue
        rows.append((i, cells))
    return rows


def active_credit_sum(lines):
    """Сумма остатков активных кредитов (Decimal, без округления).

    Служит двум целям: перекрестная сверка с банковским итогом
    ('сумма по кредитам = итогу банка?') и 'прошлый остаток' для
    следующего roll-forward. Закрытые (CLOSED) кредиты не учитываются.
    """
    total = Decimal("0.00")
    for _, cells in _credit_rows(lines):
        if len(cells) > 7 and cells[7].strip().upper() == "ACTIVE":
            total += _money(cells[1])
    return total


def update_credit(lines, no, balance=None, next_payment_date=None):
    """Картотекарь CREDITS: переписать у кредита no остаток и/или дату
    следующего платежа. None - не трогать. Номер не найден - вернуть
    исходник без изменений. Чистая функция: новый список строк.
    """
    for i, cells in _credit_rows(lines):
        if cells[0] != str(no):
            continue
        new_cells = cells[:]
        if balance is not None:
            new_cells[1] = balance
        if next_payment_date is not None:
            new_cells[4] = next_payment_date
        result = lines[:]
        result[i] = "| " + " | ".join(new_cells) + " |"
        return result
    return lines


def loan_interest_estimate(balance, rate_raw, from_day, to_day):
    """Оценка процентов за дни от сверки долгов до внесения (spec:debt-rollforward).

    Без промежуточного округления: остаток x ставка x дни / 365.
    Дата внесения раньше или равна дате сверки дает ноль процентов."""
    body = Decimal(str(balance))
    rate_text = str(rate_raw or "0").strip().rstrip("%").strip()
    rate = Decimal(rate_text)
    start = date.fromisoformat(from_day) if isinstance(from_day, str) else from_day
    end = date.fromisoformat(to_day) if isinstance(to_day, str) else to_day
    days = (end - start).days
    if days <= 0:
        return Decimal("0")
    return body * (rate / Decimal("100")) * Decimal(days) / Decimal("365")


def payoff_tolerance(balance):
    """Допустимая погрешность цены закрытия по spec:debt-rollforward: max(100, 0.05% тела)."""
    body = Decimal(str(balance))
    return max(_MIN_TOLERANCE, body * _TOLERANCE_RATE)


def estimate_interest(lines, from_date, to_date):
    """Оценка процентов по ставкам CREDITS: сумма по активным кредитам
    'остаток × ставка × дни ÷ 365' (простые проценты по дням окна).

    Подпись 'оценка': банк может считать иначе, но точности достаточно
    для допуска roll-forward. Округления здесь нет - округление только
    на выводе. Закрытые кредиты не считаем.
    """
    days = (date.fromisoformat(to_date) - date.fromisoformat(from_date)).days
    if days <= 0:
        return Decimal("0.00")
    total = Decimal("0.00")
    for _, cells in _credit_rows(lines):
        if len(cells) <= 7 or cells[7].strip().upper() != "ACTIVE":
            continue
        rate = _money(cells[3].strip().rstrip("%")) / Decimal("100")
        total += _money(cells[1]) * rate * days / Decimal("365")
    return total


def next_monthly_date(day_str):
    """Дата ровно через месяц: 16.11 → 16.12, декабрь → январь.

    Если в следующем месяце такого числа нет (31.01 → февраль),
    прижимаем к последнему дню месяца (28.02). Помощник для подсказки
    'дата следующего платежа' в диалоге 'обнови'.
    """
    d = date.fromisoformat(day_str)
    year, month = d.year, d.month + 1
    if month == 13:
        month, year = 1, year + 1
    last_day = calendar.monthrange(year, month)[1]
    return date(year, month, min(d.day, last_day)).isoformat()


def get_param(lines, section, field):
    """Чтец MODEL: значение поля field в подблоке section (### 4.1, 4.4).

    Поля или подблока нет - None: честное 'не знаю', диалог решает,
    спрашивать у человека или нет. Шапки и разделители пропускает.
    """
    in_section = False
    for line in lines:
        if line.startswith("### "):
            in_section = line.startswith(section)
            continue
        if line.startswith("## "):
            in_section = False
            continue
        if not in_section or not line.lstrip().startswith("|"):
            continue
        cells = confirm.fields(line)
        if len(cells) < 2 or _is_separator(cells):
            continue
        if cells[0].lower() in ("parameter", "field"):
            continue
        if cells[0] == field:
            return cells[1]
    return None


ActiveCredit = namedtuple(
    "ActiveCredit", ["no", "balance", "next_payment_date", "comment"]
)


def active_credits(lines):
    """Список активных кредитов: (номер, остаток, дата платежа, комментарий).

    Чем диалог 'обнови' перебирает вопросы по кредитам. Закрытых не видит.
    """
    result = []
    for _, cells in _credit_rows(lines):
        if len(cells) > 7 and cells[7].strip().upper() == "ACTIVE":
            comment = cells[8] if len(cells) > 8 else ""
            result.append(ActiveCredit(cells[0], cells[1], cells[4], comment))
    return result


AggregatePayment = namedtuple("AggregatePayment", ["date", "total"])

# имя сводного плана 'обнови' в календаре - одно на всю систему
AGGREGATE_EVENT = "Кредиты"


def aggregate_payment(lines):
    """Ближайший платеж портфеля (чистая функция): (дата, сумма).

    Дата - минимум из дат следующего платежа активных кредитов; сумма -
    агрегат ежемесячных платежей. Активных кредитов с датами нет -
    (None, 0.00): план не создается."""
    nearest = None
    total = Decimal("0.00")
    for _, cells in _credit_rows(lines):
        if len(cells) <= 7 or cells[7].strip().upper() != "ACTIVE":
            continue
        when = cells[4].strip()
        if not when:
            continue
        if nearest is None or when < nearest:
            nearest = when
        total += _money(cells[2])
    return AggregatePayment(nearest, total)


def parse_rate(raw):
    """Ставка из ячейки: '12%' → Decimal(12); пусто или мусор → None."""
    try:
        return _money(raw.strip().rstrip("%"))
    except (InvalidOperation, AttributeError):
        return None


def parse_priority(no):
    """Первая цифра имени - приоритет очереди. Цифры нет → None."""
    digits = ""
    for ch in no.strip():
        if ch.isdigit():
            digits += ch
        elif digits:
            break
    return int(digits) if digits else None


def _active_credit_cells(lines):
    """Ячейки активных кредитов - общий фильтр функций очереди."""
    return [
        cells
        for _, cells in _credit_rows(lines)
        if len(cells) > 7 and cells[7].strip().upper() == "ACTIVE"
    ]


def suggested_priority_order(lines):
    """Выгодный порядок погашения (чистая функция): ставка по убыванию,
    при равных ставках - меньший остаток первым (раньше освобождается
    платеж). Ставка неизвестна - в конец очереди. Возвращает список
    кортежей (имя, ставка, остаток) в новом порядке."""
    keyed = [
        (cells[0], parse_rate(cells[3]), _money(cells[1]))
        for cells in _active_credit_cells(lines)
    ]
    keyed.sort(key=lambda item: (item[1] is None, -(item[1] or Decimal("0")), item[2]))
    return keyed


def current_priority_order(lines):
    """Текущая очередь: пронумерованные по приоритету, без цифры -
    как в файле, после всех пронумерованных."""
    rows = [
        (cells[0], parse_priority(cells[0])) for cells in _active_credit_cells(lines)
    ]
    numbered = sorted((p, no) for no, p in rows if p is not None)
    tail = [no for no, p in rows if p is None]
    return [no for _, no in numbered] + tail


def apply_priority_order(lines, ordered_names):
    """Переписать No кредитов очередью: первому - приоритет 1 (райтер).
    Чистая функция: новый список строк, исходник не тронут (D-008 (чистые функции))."""
    result = lines[:]
    positions = {cells[0]: i for i, cells in _credit_rows(lines)}
    for n, name in enumerate(ordered_names, start=1):
        i = positions.get(name)
        if i is None:
            continue
        cells = confirm.fields(result[i])
        cells[0] = f"{n} приоритет в очереди на досрочное погашение"
        result[i] = "| " + " | ".join(cells) + " |"
    return result


PAYOFF_SOURCE = "сверка с банком"


def payoff_confirmations_edit(lines, snap):
    """Переписать таблицу user_data.md MODEL 4.5 подтверждениями per-loan payoff из сверки
    (spec:debt-true-up): по строке на активный кредит, остаток = подтвержденный payoff.
    Чистая функция: новый список строк, исходник не тронут (D-008 (чистые функции)).
    Подблока user_data.md MODEL 4.5 нет - исходник возвращается без изменений, как в
    set_freshness: писарь не падает на файле без подблока."""
    start = next((i for i, l in enumerate(lines) if l.startswith("### 4.5")), None)
    if start is None:
        return lines
    stop = next(
        (
            i
            for i in range(start + 1, len(lines))
            if lines[i].startswith("## ") or lines[i].startswith("=== END")
        ),
        len(lines),
    )
    block = lines[start:stop]
    result_block = []
    table_rows = 0
    for line in block:
        result_block.append(line)
        if line.startswith("|"):
            table_rows += 1
            if table_rows == 2:  # шапка + разделитель собраны
                break
    for cells in _active_credit_cells(lines):
        result_block.append(
            "| {name} | {balance} | {snap} | {snap} | {src} | CONFIRMED |".format(
                name=cells[0], balance=cells[1], snap=snap, src=PAYOFF_SOURCE
            )
        )
    result_block.append("")
    return lines[:start] + result_block + lines[stop:]


def apply_payoff(lines, amount):
    """Водопад досрочки по очереди (чистая функция): сумма гасит кредиты
    по порядку приоритета, переплата перетекает на следующий; кредит не
    уходит в минус - остаток переплаты журнал фиксирует целиком, CREDITS
    ждут сверки. Возвращает (новые строки, журнал списаний):
    [(имя, списано, новый остаток), ...]."""
    result = lines[:]
    positions = {cells[0]: i for i, cells in _credit_rows(result)}
    log = []
    remaining = amount
    for name in current_priority_order(lines):
        if remaining <= 0:
            break
        i = positions.get(name)
        if i is None:
            continue
        cells = confirm.fields(result[i])
        balance = _money(cells[1])
        paid = min(balance, remaining)
        new_balance = balance - paid
        cells[1] = str(new_balance.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
        result[i] = "| " + " | ".join(cells) + " |"
        log.append((name, paid, new_balance))
        remaining -= paid
    return result, log


def payoff_confirmed(lines):
    """Подтвержденные банком остатки по кредитам (user_data.md MODEL 4.5, R-CREDIT-03):
    {LoanNo: PayoffAmount} для строк со Status=CONFIRMED. Подблока или
    подтверждений нет - пустой словарь: положительная досрочка конкретного
    кредита тогда запрещена (spec:prepay-plan, LimitByBankPayoff = 0).
    Столбцы берутся из шапки таблицы - формат договор спеки.
    """
    header = None
    result = {}
    in_section = False
    for line in lines:
        if line.startswith("### "):
            in_section = line.startswith("### 4.5")
            header = None
            continue
        if line.startswith("## "):
            in_section = False
            continue
        if not in_section or not line.lstrip().startswith("|"):
            continue
        cells = confirm.fields(line)
        if not cells or _is_separator(cells):
            continue
        if header is None:
            header = cells
            continue
        record = dict(zip(header, cells))
        if record.get("Status", "").strip().upper() != "CONFIRMED":
            continue
        name = record.get("LoanNo", "").strip()
        raw = record.get("PayoffAmount", "").strip()
        if not name or not raw:
            continue
        try:
            result[name] = _money(raw)
        except InvalidOperation:
            continue
    return result


def unconfirmed_payoffs(lines, payoff_log):
    """Кредиты, которых коснулся водопад, без подтвержденного остатка
    (spec:hard-gates HG-06, R-CREDIT-03). payoff_log - журнал списаний apply_payoff:
    проверяется каждый кредит с ненулевым списанием, не только первый
    по очереди - излишек перетекает дальше. Возвращает имена в порядке
    очереди; пусто - все подтверждены.
    """
    confirmed = payoff_confirmed(lines)
    return [
        name
        for name, paid, _new_balance in payoff_log
        if paid > 0 and name not in confirmed
    ]
