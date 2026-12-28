"""Команда 'запись': интерактивное добавление операции (Шаги 8.1–8.3, Фаза А.1).

Типы: расход REG, доход INCOME, закупка впрок STOCK/RARE,
обязательное ESSENT, разовая ONEOFF, снимок бонусов INFO (А.2–А.3).
Расход и закупка: категория опознается по алиасам MODEL (consumption);
для закупки дополнительно спрашиваются период (21d/12m) и дата начала.
ESSENT/ONEOFF - свободный текст; INFO: Amount=0, баланс не меняется,
новое значение бонусного счета - в колонку Cashback (spec:cashback-rules).
Строка дописывается в data/user_data.md, затем данные публикуются.

Фаза А.1: сборка строки вынесена в чистые функции build_line / next_balance /
parse_econ_date - их покрывают тесты tests/test_entry.py. Поведение CLI
не изменилось (D-008 (чистые функции): ввод-вывод только на краях).
"""

import json
from datetime import date
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

import cli
import confirm
import consumption
import dates
import debt
import messages
import publication
import storage

SOURCE_NAME = "user_data.md"


def build_line(
    row_id,
    day,
    sign,
    op_type,
    category,
    eff_category,
    amount,
    period="",
    start="",
    balance="",
    cashback="",
    ref="",
    comment="",
):
    """Собрать строку JOURNAL в каноническом формате spec:journal-columns (чистая функция).

    Вход - значения колонок, выход - готовая строка таблицы.
    Без ввода-вывода и обращений к диску: тестируется напрямую.
    """
    return (
        f"| {row_id} | {day} | {sign} | {op_type} | {category} "
        f"| {eff_category} | {amount} | {period} | {start} | {balance} "
        f"| {cashback} | {ref} | {comment} |"
    )


def next_balance(last_balance, sign, amount):
    """Баланс после операции: последний баланс + сумма со знаком (D-002 (Decimal из строк))."""
    return Decimal(last_balance) + (amount if sign == "+" else -amount)


def parse_econ_date(raw, today):
    """Экономическая дата операции из строки; None - невалидна или в будущем.

    Формат ISO YYYY-MM-DD. Будущие даты отклоняются: операция не может
    случиться позже дня внесения. Пока не подключена к диалогу (Фаза А.2).
    """
    try:
        day = date.fromisoformat(raw.strip())
    except ValueError:
        return None
    if day > today:
        return None
    return day


START_MONTHS = {
    "январь": 1,
    "февраль": 2,
    "март": 3,
    "апрель": 4,
    "май": 5,
    "июнь": 6,
    "июль": 7,
    "август": 8,
    "сентябрь": 9,
    "октябрь": 10,
    "ноябрь": 11,
    "декабрь": 12,
}


def parse_start(raw, unit, today):
    """Каноническая дата начала покрытия из ввода; None - невалидна.

    unit 'd' [STOCK]: ГГГГ-ММ-ДД, ДД.ММ.ГГГГ, ДД/ММ/ГГГГ, ДД ММ ГГГГ,
    ГГГГ ММ ДД; пусто - сегодня. unit 'm' [RARE]: ГГГГ-ММ, полная дата
    (день отбрасывается - покрытие помесячное), название месяца
    (ближайший вперед); пусто - текущий месяц. Будущее начало разрешено:
    покрытие - экономическая дата потребления, не списания. Чистая
    функция: today - параметр (D-008 (чистые функции)).
    """
    raw = raw.strip()
    if not raw:
        return today.isoformat() if unit == "d" else f"{today:%Y-%m}"
    month_no = START_MONTHS.get(raw.lower())
    if month_no is not None:
        if unit == "d":
            return None
        year = today.year + (1 if month_no < today.month else 0)
        return f"{year:04d}-{month_no:02d}"
    try:
        if unit == "m" and raw.count("-") == 1:
            year, month = (int(x) for x in raw.split("-"))
            return f"{date(year, month, 1):%Y-%m}"
        for sep in (".", "/", " "):
            if sep in raw:
                parts = [int(p) for p in raw.split(sep)]
                break
        else:
            parts = None
        if parts is None:
            parsed = date.fromisoformat(raw)
        else:
            if len(parts) != 3:
                return None
            if len(str(parts[0])) == 4:
                year, month, day = parts
            else:
                day, month, year = parts
            parsed = date(year, month, day)
        return parsed.isoformat() if unit == "d" else f"{parsed:%Y-%m}"
    except ValueError:
        return None

    """A-ГГГГММДД-NN: NN = максимальный номер для этой даты + 1."""
    prefix = f"A-{today:%Y%m%d}-"
    numbers = []
    for line in rows:
        cell = confirm.fields(line)[0]
        if cell.startswith(prefix):
            tail = cell[len(prefix) :]
            if tail.isdigit():
                numbers.append(int(tail))
    return f"{prefix}{(max(numbers) if numbers else 0) + 1:02d}"


def closed_months_from_value(raw):
    """Строка LnormCompletedFullMonths -> set закрытых месяцев YYYY-MM."""
    if not raw:
        return set()
    return {part.strip() for part in str(raw).split(",") if part.strip()}


def resolve_operation_date(raw, last_date, today, closed_months=()):
    """Экономическая дата операции (D-078 (экономическая дата операции)): (iso, problem).

    Пустой ввод - сегодня. Проблемы: bad (iso ""), future, closed_month
    (приоритет над before_last), before_last. При распознанной дате iso -
    ее канонический вид, в том числе при проблеме.
    """
    raw = (raw or "").strip()
    if not raw:
        return today.isoformat(), None
    iso = parse_start(raw, "d", today)
    if iso is None:
        return "", "bad"
    parsed = date.fromisoformat(iso)
    if parsed > today:
        return iso, "future"
    ym = f"{parsed.year:04d}-{parsed.month:02d}"
    if ym in set(closed_months or ()):
        return iso, "closed_month"
    if parsed < last_date:
        return iso, "before_last"
    return iso, None


def ask_operation_date(last_date, today, closed_months=()):
    """Диалог даты операции: Enter - сегодня, выход - None, иначе переспрос с причиной."""
    while True:
        raw = input(messages.ECON_DATE_PROMPT).strip()
        if raw and cli.is_back(raw):
            return None
        iso, problem = resolve_operation_date(raw, last_date, today, closed_months)
        if problem is None:
            return date.fromisoformat(iso)
        if problem == "bad":
            print(messages.ECON_DATE_BAD)
        elif problem == "future":
            print(messages.ECON_DATE_FUTURE.format(today=today.isoformat()))
        elif problem == "before_last":
            print(
                messages.ECON_DATE_BEFORE_LAST.format(last_date=last_date.isoformat())
            )
        else:
            print(messages.ECON_DATE_CLOSED.format(ym=iso[:7]))


def next_id(rows, today):
    """A-ГГГГММДД-NN: NN = максимальный номер для этой даты + 1."""
    prefix = f"A-{today:%Y%m%d}-"
    numbers = []
    for line in rows:
        cell = confirm.fields(line)[0]
        if cell.startswith(prefix):
            tail = cell[len(prefix) :]
            if tail.isdigit():
                numbers.append(int(tail))
    return f"{prefix}{(max(numbers) if numbers else 0) + 1:02d}"


def last_journal_date(rows):
    """Максимальная экономическая Date среди строк журнала; None если пусто."""
    days = []
    for row in rows:
        cells = confirm.fields(row)
        if len(cells) > 1:
            try:
                days.append(date.fromisoformat(cells[1].strip()))
            except ValueError:
                continue
    return max(days) if days else None


def last_balance(rows):
    """Эффективный остаток журнала строкой через dates.effective_balance."""
    journal_dicts = []
    for r in rows:
        cells = confirm.fields(r)
        journal_dicts.append(
            {"balance": cells[9], "sign": cells[2], "amount": cells[6]}
        )
    value = dates.effective_balance(journal_dicts)
    return "" if value is None else str(value)


TYPE_ALIASES = {
    "расход": "REG",
    "повседневный": "REG",
    "повседневные": "REG",
    "-": "REG",
    "постепенное": "STOCK",
    "постепенный": "STOCK",
    "закупка": "STOCK",
    "впрок": "STOCK",
    "запас": "STOCK",
    "месячные": "RARE",
    "месячный": "RARE",
    "контракты": "RARE",
    "контракт": "RARE",
    "доход": "INCOME",
    "+": "INCOME",
    "обязательство": "ESSENT",
    "обязательный": "ESSENT",
    "разовая": "ONEOFF",
    "разовое": "ONEOFF",
    "кэшбэк": "INFO",
    "бонус": "INFO",
    "info": "INFO",
}


def resolve_type(raw):
    """Алиас -> канонический тип ('кэшбэк' -> 'INFO'); None - не опознан."""
    return TYPE_ALIASES.get(raw.strip().lower())


TYPE_MENU = [
    (
        ("расход", "повседневные", "повседневный", "-"),
        messages.ENTRY_TYPE_EXPENSE,
        "REG",
    ),
    (
        ("постепенное", "постепенный", "закупка", "впрок", "запас"),
        messages.ENTRY_TYPE_STOCK,
        "STOCK",
    ),
    (
        ("месячные", "месячный", "контракты", "контракт"),
        messages.ENTRY_TYPE_RARE,
        "RARE",
    ),
    (("разовая", "разовое"), messages.ENTRY_TYPE_ONEOFF, "ONEOFF"),
    (("доход", "+"), messages.ENTRY_TYPE_UNPLANNED_INCOME, "INCOME"),
    (("кэшбэк", "бонус", "info"), messages.ENTRY_TYPE_BONUS, "INFO"),
]


def ask_type():
    """Тип операции: цифра из меню или слово; None - отмена
    (пустой Enter или слово из единого словаря, cli.is_back)."""
    return cli.choose(
        TYPE_MENU,
        exit_label=messages.MENU_BACK,
    )


def ask_category(model):
    """Категория расхода/закупки по алиасам MODEL; переспрос в цикле
    (D-038 (переспрос поведением)): неопознанная категория не выбрасывает из команды в меню,
    а спрашивает снова. None - отмена: [выход] или 0."""
    while True:
        raw = input(messages.CATEGORY_PROMPT).strip()
        if cli.is_back(raw) or raw.strip() == "0":
            return None
        component = consumption.resolve_component(
            {"category": raw, "eff_category": raw}, model
        )
        if component is not None:
            return raw, component
        print(messages.CATEGORY_UNKNOWN)


def _calendar_table_rows(lines):
    """Строки таблицы CALENDAR из блока ## 3. ... ## 4. без шапки и разделителей.

    Локальный чтец без импорта plan: plan уже импортирует entry, сверху
    импортировать plan сюда нельзя (замкнутый круг модулей).
    """
    in_calendar = False
    rows = []
    for line in lines:
        if line.startswith("## 3."):
            in_calendar = True
            continue
        if in_calendar and line.startswith("## 4."):
            break
        if in_calendar and line.lstrip().startswith("|"):
            cells = confirm.fields(line)
            if not cells or cells[0] == "Date":
                continue
            if all(c and set(c) <= set("-: ") for c in cells):
                continue
            rows.append(line)
    return rows


def find_calendar_duplicates(lines, op_type, day, amount):
    """Открытые планы календаря того же типа, дня и суммы в копейках (чистая функция)."""
    target = Decimal(amount).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    found = []
    for line in _calendar_table_rows(lines):
        cells = confirm.fields(line)
        if len(cells) < 5:
            continue
        if (cells[3] or "").strip().upper() != op_type:
            continue
        if (cells[4] or "").strip().upper() not in ("PLANNED", "CONFIRMED"):
            continue
        if (cells[0] or "").strip() != day.isoformat():
            continue
        try:
            plan_amount = abs(Decimal(cells[2])).quantize(
                Decimal("0.01"), rounding=ROUND_HALF_UP
            )
        except InvalidOperation:
            continue
        if plan_amount == target:
            found.append(line)
    return found


def ask_income_duplicate():
    """Подтверждение записи при подозрении на дубль: True - писать, False - отмена."""
    while True:
        raw = input(messages.INCOME_DUPLICATE_PROMPT).strip()
        if cli.is_back(raw):
            return False
        choice = cli.resolve_yes_no(raw)
        if choice == "yes":
            return True
        if choice == "no":
            return False
        print(messages.INCOME_DUPLICATE_BAD)


def ask_amount(prompt):
    """Спросить сумму по подсказке prompt; None - ввод невалиден."""
    raw = input(prompt).strip().replace(",", ".")
    try:
        amount = Decimal(raw)
        if not amount.is_finite():
            raise InvalidOperation
        amount = amount.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    except InvalidOperation:
        print(messages.NOT_A_NUMBER.format(raw=raw))
        return None
    if amount <= 0:
        print(messages.AMOUNT_NOT_POSITIVE)
        return None
    return amount


def ask_cashback():
    """Снимок бонусного счета (spec:cashback-rules); None - ввод невалиден.

    Нуль допустим: банк вправе показать пустой бонусный счет -
    это валидный снимок. Отрицательное отвергаем.
    """
    raw = input(messages.CASHBACK_PROMPT).strip().replace(",", ".")
    try:
        value = Decimal(raw)
    except InvalidOperation:
        print(messages.NOT_A_NUMBER.format(raw=raw))
        return None
    if value < 0:
        print(messages.CASHBACK_NEGATIVE)
        return None
    return raw


def resolve_unit_period(raw, unit, min_value=1, max_value=None):
    """Срок в единице unit: число или число+суффикс -> канонический текст или None.

    Единицу выбирает сервис по пункту меню; пересчет единиц не делается.
    Принимается только целое число в пределах min_value..max_value.
    """
    raw = (raw or "").strip().lower()
    if not raw or unit not in ("d", "m"):
        return None
    suffixes = ("d", "д") if unit == "d" else ("m", "м")
    if raw[-1] in ("d", "д", "m", "м"):
        if raw[-1] not in suffixes:
            return None
        digits = raw[:-1]
    else:
        digits = raw
    if not digits.isdigit():
        return None
    n = int(digits)
    if n < min_value:
        return None
    if max_value is not None and n > max_value:
        return None
    return f"{n}{unit}"


def build_provisional_comment(user_comment):
    """Комментарий с тегом provisional-period без повтора тега (чистая функция)."""
    tag = consumption.PROVISIONAL_TAG
    text = (user_comment or "").strip()
    if tag.lower() in text.lower():
        return text
    return f"{text} {tag}".strip()


def resolve_period_choice(raw, unit, start_iso, today):
    """Разбор второго вопроса срока -> (period, problem) (чистая функция).

    Пустой raw дает bad: пустой Enter - только подтверждение ввода.
    Клавиша Н или фраза не определен дают ("", None) - срок пока не определен.
    Для STOCK дата окончания считается в днях с включением дня старта.
    Проблемы: bad, need_start, before_start. Для RARE принимаются только месяцы.
    """
    text = (raw or "").strip().lower()
    if text in ("н", "не определен", "не определено"):
        return "", None
    if unit == "d":
        days_period = resolve_unit_period(text, "d", 1, None)
        if days_period is not None:
            return days_period, None
        if not text:
            return "", "bad"
        parsed = parse_start(text, "d", today)
        if parsed is None:
            return "", "bad"
        if not start_iso:
            return "", "need_start"
        start_day = date.fromisoformat(start_iso)
        end_day = date.fromisoformat(parsed)
        if end_day < start_day:
            return "", "before_start"
        days = (end_day - start_day).days + 1
        return f"{days}d", None
    if unit == "m":
        months_period = resolve_unit_period(text, "m", 1, 60)
        if months_period is not None:
            return months_period, None
        return "", "bad"
    return "", "bad"


def _print_period_problem(unit, problem):
    """Печать причины отказа периода строкой из messages."""
    if problem == "before_start":
        print(messages.PERIOD_END_BEFORE_START)
    elif problem == "need_start":
        print(messages.PERIOD_NEED_START)
    elif unit == "d":
        print(messages.PERIOD_DAYS_BAD)
    else:
        print(messages.PERIOD_MONTHS_BAD)


def ask_period_value(op_type, start_iso, today):
    """Цикл вопроса срока: канонический Period, пустая строка (не определен) или None."""
    unit = "d" if op_type == "STOCK" else "m"
    prompt = (
        messages.PERIOD_DAYS_PROMPT if unit == "d" else messages.PERIOD_MONTHS_PROMPT
    )
    while True:
        raw = input(prompt).strip()
        if cli.is_back(raw):
            return None
        period, problem = resolve_period_choice(raw, unit, start_iso, today)
        if problem is None:
            return period
        _print_period_problem(unit, problem)


def ask_period_details(op_type, op_date, today):
    """Диалог начала и периода -> (period, start, is_provisional) или None.

    Н на начале - сразу неопределенный срок без вопроса периода.
    С на начале - сегодняшний день. Дата начала не раньше даты покупки op_date,
    будущая дата начала разрешена. Для RARE начало приводится к месяцу YYYY-MM.
    """
    unit = "d" if op_type == "STOCK" else "m"
    while True:
        raw = input(messages.PERIOD_START_PROMPT).strip()
        if cli.is_back(raw):
            return None
        low = raw.lower()
        if low in ("н", "не определена"):
            return "", "", True
        if low in ("с", "сегодня"):
            start_day = today
        else:
            iso = parse_start(low, "d", today)
            if iso is None:
                print(messages.ECON_DATE_BAD)
                continue
            start_day = date.fromisoformat(iso)
            if start_day < op_date:
                print(
                    messages.START_BEFORE_PURCHASE.format(
                        purchase_day=op_date.isoformat()
                    )
                )
                continue
        if unit == "m":
            start_out = f"{start_day.year:04d}-{start_day.month:02d}"
        else:
            start_out = start_day.isoformat()
        period = ask_period_value(op_type, start_day.isoformat(), today)
        if period is None:
            return None
        if period == "":
            return "", start_out, True
        return period, start_out, False


def ask_start(unit, today):
    """Дата начала покрытия; Enter - умолчание (сегодня / текущий месяц).

    Разбор - в parse_start (чистая функция); здесь только ввод-вывод:
    переспрос при мусоре (D-038 (переспрос поведением)) и уведомление,
    если из полной даты взят месяц.
    """
    prompt = messages.STOCK_START_PROMPT if unit == "d" else messages.RARE_START_PROMPT
    raw = input(prompt).strip()
    parsed = parse_start(raw, unit, today)
    if parsed is None:
        print(messages.START_INVALID.format(raw=raw))
        return None
    if unit == "m" and _has_day(raw):
        print(messages.RARE_START_FULL_DATE.format(month=parsed))
    return parsed


def _has_day(raw):
    """Ввод содержит день (полная дата), а не только месяц и год."""
    if raw.count("-") == 2 or "." in raw or "/" in raw:
        return True
    return len(raw.split()) == 3


def ask_comment():
    """Комментарий; None - содержит запрещенный символ |."""
    comment = input(messages.COMMENT_PROMPT).strip()
    if "|" in comment:
        print(messages.BAD_COMMENT)
        return None
    return comment


def append_and_publish(root, src, lines, rows, new_line):
    """Дописать строку в исходник и опубликовать свежие данные.

    Сегодняшний CONF ('операций не было') реальная запись заменяет (Б.10):
    новая операция опровергает подтверждение их отсутствия. Цепочка балансов
    не страдает: у CONF баланс тот же, что у предыдущей записи.
    """
    conf_id = f"A-{date.today():%Y%m%d}-CONF"
    conf_row = next((r for r in rows if confirm.fields(r)[0] == conf_id), None)
    if conf_row is not None:
        lines.remove(conf_row)
        rows.remove(conf_row)
        print(messages.CONF_REPLACED)
        print(f"  - {conf_row.strip()}")
    lines.insert(lines.index(rows[-1]) + 1, new_line)
    storage.write_atomic(src, lines)
    print(messages.ENTRY_ADDED)
    print(f"  {new_line.strip()}")
    return publication.publish(root)


def run_cash_followup(root, new_balance, model, source, lines):
    """После записи: мягкие полосы по-прежнему, крупная находка в разбор."""
    d_record, soft_delta = confirm.ask_cash_check(new_balance, model)
    if d_record is not None and soft_delta is None and d_record.get("_cash_facts"):
        import problem_solver

        return problem_solver.resolve_new_finding(
            root, d_record, model=model, source=source
        )
    if d_record is not None or soft_delta is not None:
        src = root / "data" / SOURCE_NAME
        updated = confirm.apply_cash_result(lines, d_record, soft_delta, model)
        storage.write_atomic(src, updated)
        return publication.publish(root)
    return 0


def run(root):
    src = root / "data" / SOURCE_NAME
    if not src.exists():
        print(messages.SOURCE_NOT_FOUND)
        return 1

    lines = src.read_text(encoding="utf-8").splitlines()
    rows = confirm.journal_rows(lines)
    today = date.today()

    # сегодняшний CONF (если есть) заменится реальной записью при публикации

    op_type = ask_type()
    if op_type is None:
        return 1

    last_date = last_journal_date(rows) or date.min
    closed_raw = debt.get_param(lines, "### 4.1", "LnormCompletedFullMonths")
    op_date = ask_operation_date(
        last_date,
        today,
        closed_months=closed_months_from_value(closed_raw),
    )
    if op_date is None:
        return 1

    model = json.loads((root / "data" / "model.json").read_text(encoding="utf-8"))

    sign = "+"
    period, start, cashback = "", "", ""
    is_provisional = False
    if op_type == "INCOME":
        category = input(messages.INCOME_CATEGORY_PROMPT).strip()
        eff_category = "-"
        amount = ask_amount(messages.AMOUNT_INCOME_PROMPT)
    elif op_type in ("ESSENT", "ONEOFF"):
        # spec:input-canonical-format: категория - свободный текст, по алиасам MODEL не опознается
        category = input(messages.CATEGORY_PROMPT).strip()
        eff_category = "-"
        sign = "-"
        amount = ask_amount(messages.AMOUNT_PROMPT)
    elif op_type == "INFO":
        # spec:cashback-rules: Amount = 0, Balance не меняется, Cashback = новый снимок
        category = "кэшбэк"
        eff_category = "-"
        cashback = ask_cashback()
        if cashback is None:
            return 1
        amount = Decimal("0.00")
    else:
        asked = ask_category(model)
        if asked is None:
            return 1
        category, component = asked
        eff_category = consumption.LABELS[component]
        sign = "-"
        amount = ask_amount(messages.AMOUNT_PROMPT)
        if op_type in ("STOCK", "RARE"):
            details = ask_period_details(op_type, op_date, date.today())
            if details is None:
                return 1
            period, start, is_provisional = details
    if amount is None:
        return 1

    if op_type == "INCOME":
        duplicates = find_calendar_duplicates(lines, op_type, op_date, amount)
        if duplicates:
            first = confirm.fields(duplicates[0])
            print(
                messages.INCOME_DUPLICATE_INFO.format(
                    day=first[0], event=first[1], amount=first[2]
                )
            )
            if not ask_income_duplicate():
                return 1

    comment = ask_comment()
    if comment is None:
        return 1
    if is_provisional:
        comment = build_provisional_comment(comment)

    # сервисные RARE не создают prepaid (spec:consumable-service) - предупреждение выводится,
    # запись все равно пишется
    if op_type == "RARE" and consumption.is_rare_service(
        {"type": "RARE", "category": category, "comment": comment}, model
    ):
        print(messages.SERVICE_NO_PREPAID)

    new_balance = next_balance(last_balance(rows), sign, amount)

    new_line = build_line(
        row_id=next_id(rows, op_date),
        day=op_date.isoformat(),
        sign=sign,
        op_type=op_type,
        category=category,
        eff_category=eff_category,
        amount=amount,
        period=period,
        start=start,
        balance=new_balance,
        cashback=cashback,
        comment=comment,
    )
    code = append_and_publish(root, src, lines, rows, new_line)
    if code != 0:
        return code
    cells = confirm.fields(new_line)
    if op_date == today and len(cells) > 9 and cells[9]:
        return run_cash_followup(root, cells[9], model, None, lines)
    return code
