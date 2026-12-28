"""Команды календаря: 'запланируй' и 'удали' (Фаза Б.3).

Календарь - планы, а не факты: будущий ONEOFF/ESSENT/DEBT/INCOME до
фактического списания живет только здесь (spec:calendar-plans); факт потом закрывает план
через 'исполнено' (Б.4). Строка дописывается в блок ## 3. файла
data/user_data.md; удаление допустимо только пока событие не исполнено
(CONSUMED - доказательство с JournalRef, страж). Публикация после записи
общая; руками файл не правим (D-005 (user_data.md правит CLI)).

Чистые функции (D-008 (чистые функции)): resolve_calendar_type, resolve_lifecycle,
resolve_flag, build_calendar_line, is_deletable, calendar_rows -
покрыты тестами tests/test_plan.py.
"""

import calendar
import csv
import json
import re
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path

import cli
import confirm
import debt
import entry
import messages
import publication
import storage
from consumption import add_months
from dates import data_as_of_date

SOURCE_NAME = "user_data.md"

CALENDAR_TYPE_ALIASES = {
    # INCOME
    "доход": "INCOME",
    "зарплата": "INCOME",
    "премия": "INCOME",
    "поступление": "INCOME",
    # ESSENT - обязательные платежи по видам услуг (алиас на каждый вид)
    "обязательство": "ESSENT",
    "обязательный": "ESSENT",
    "жкх": "ESSENT",
    "коммуналка": "ESSENT",
    "интернет": "ESSENT",
    "домашний интернет": "ESSENT",
    "связь": "ESSENT",
    "телефон": "ESSENT",
    "подписка": "ESSENT",
    "услуга": "ESSENT",
    "услуги": "ESSENT",
    "страховка": "ESSENT",
    # DEBT
    "кредит": "DEBT",
    "платеж по кредиту": "DEBT",
    "платеж по кредиту": "DEBT",
    "долг": "DEBT",
    # ONEOFF
    "разовая": "ONEOFF",
    "разовое": "ONEOFF",
    "покупка": "ONEOFF",
}

CALENDAR_LIFECYCLE_ALIASES = {
    "": "PLANNED",
    "планируется": "PLANNED",
    "план": "PLANNED",
    "подтверждаю": "CONFIRMED",
    "подтверждено": "CONFIRMED",
    "точно": "CONFIRMED",
    "ориентировочно": "TENTATIVE",
    "отменено": "CANCELLED",
    "отмена": "CANCELLED",
}


def resolve_calendar_type(raw):
    """Алиас -> канонический тип календаря; None - не опознан."""
    return CALENDAR_TYPE_ALIASES.get(raw.strip().lower())


def resolve_lifecycle(raw):
    """Степень уверенности -> Lifecycle; None - не опознана."""
    return CALENDAR_LIFECYCLE_ALIASES.get(raw.strip().lower())


def resolve_flag(raw):
    """Внутридневной порядок -> колонка Flag; None - ввод невалиден.

    Пусто - порядок по умолчанию (spec:intraday-order). 'после дохода' - после доходов
    того же дня. 'до обязательных' - доход раньше обязательств дня
    (income_timing=EARLY_CONFIRMED; нужен Lifecycle=CONFIRMED).
    Ветка 'не раньше даты' удалена: флаг никем не читался (Б.10).
    """
    text = raw.strip().lower()
    if not text:
        return ""
    if text in {"после дохода", "после", "pay_after_income"}:
        return "pay_after_income=true"
    if text in {"до обязательных", "до", "раньше обязательных"}:
        return "income_timing=EARLY_CONFIRMED"
    return None


def build_calendar_line(
    dt, event, amount, typ, lifecycle, flag="", journal_ref="", comment=""
):
    """Собрать строку CALENDAR (чистая функция): 8 ячеек по колонкам
    конвертера - Date | Event | Amount | Type | Lifecycle | Flag |
    JournalRef | Comment."""
    return (
        f"| {dt} | {event} | {amount} | {typ} | {lifecycle} "
        f"| {flag} | {journal_ref} | {comment} |"
    )


def is_open(cells):
    """Строка живая (не CONSUMED): исполненное - доказательство с
    JournalRef, его не меняем и не удаляем (D-039 (журнал не удаляется))."""
    lifecycle = cells[4].strip().upper() if len(cells) > 4 else ""
    return lifecycle != "CONSUMED"


def is_deletable(cells):
    """Удалять можно неисполненное; CONSUMED - доказательство, страж."""
    return is_open(cells)


def set_lifecycle(line, lifecycle):
    """Сменить Lifecycle (ячейка 5) строки CALENDAR на месте; остальные
    ячейки - без изменений (правка, а не удаление/новая строка)."""
    cells = confirm.fields(line)
    cells[4] = lifecycle
    return build_calendar_line(*cells)


def apply_edit(cells, field, value):
    """Правка одного поля строки CALENDAR (чистое ядро, Г.1.6б).

    cells - список из 8 ячеек; field - date/event/amount/lifecycle/flag/
    comment (Type и JournalRef не правим: перекласс - отдельная команда).
    Возвращает НОВЫЙ список, входной не меняет. Неизвестное поле - ValueError."""
    index = {
        "date": 0,
        "event": 1,
        "amount": 2,
        "lifecycle": 4,
        "flag": 5,
        "comment": 7,
    }
    if field not in index:
        raise ValueError(f"неизвестное поле: {field}")
    new_cells = list(cells)
    new_cells[index[field]] = value
    return new_cells


def flag_value(typ, yes):
    """Да/нет -> колонка Flag (чистое ядро, Г.1.6б). Зависит от типа:
    доход 'до обязательных' - income_timing=EARLY_CONFIRMED (нужен
    Lifecycle=CONFIRMED, spec:intraday-order); расход 'после дохода' -
    pay_after_income=true. 'Нет' - пустой флаг (порядок по умолчанию)."""
    if not yes:
        return ""
    if typ == "INCOME":
        return "income_timing=EARLY_CONFIRMED"
    return "pay_after_income=true"


def calendar_amount(typ, value):
    """Сумма из диалога -> хранимый формат календаря (чистое ядро, Г.1.6б).
    Ввод всегда положительный (язык журнала); знак - свойство типа:
    доход положительный, расход отрицательный (как 'исполнено', D-040 (знак - свойство типа)).
    """
    amount = Decimal(value)
    if typ == "INCOME":
        return str(amount)
    return str(-amount)


CONSUMABLE_LIFECYCLES = {"PLANNED", "CONFIRMED", "TENTATIVE"}


def eligible_for_consume(cells):
    """Исполнить можно живой план (PLANNED/CONFIRMED/TENTATIVE); CONSUMED -
    доказательство, CANCELLED - отменен, исполнению не подлежит."""
    lifecycle = cells[4].strip().upper() if len(cells) > 4 else ""
    return lifecycle in CONSUMABLE_LIFECYCLES


def build_plan_line(dt, event, amount, typ, lifecycle, flag="", comment=""):
    """строка calendar из диалога 'запланируй': человек вводит абсолютную
    сумму, знак - свойство типа (п-07, ядро calendar_amount)."""
    return build_calendar_line(
        dt,
        event,
        calendar_amount(typ, amount),
        typ,
        lifecycle,
        flag=flag,
        comment=comment,
    )


def build_fact_line(
    cells, today, row_id, last_balance, plan_amount="", user_comment=""
):
    """Факт в JOURNAL из строки CALENDAR (чистая функция, spec:calendar-plans + D-019 (машины времени)):
    дата - сегодня (машины времени нет, даже для просроченного плана),
    категория - Event плана, EffCategory '-' (свободный текст)."""
    dt, event, amount_raw, typ = cells[0], cells[1], cells[2], cells[3].upper()
    sign = "+" if typ == "INCOME" else "-"
    # Журнал хранит сумму всегда положительной (spec:journal-columns); календарь - со
    # знаком: берется модуль, иначе баланс растет на платеже расхода.
    amount = abs(Decimal(amount_raw).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
    balance = entry.next_balance(last_balance, sign, amount)
    comment = f"план {dt} '{event}'"
    # Г.1.5: расхождение факта с планом - ридер журнала видит его сразу.
    # Сравнение - в копейках, как сумма в журнале: третий знак плана не
    # должен превращаться в ложное расхождение.
    if plan_amount:
        plan_value = abs(
            Decimal(plan_amount).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        )
        if amount != plan_value:
            comment = f"{comment}; планировалось {plan_value}"
    if len(cells) > 7 and cells[7]:
        comment = f"{comment}; {cells[7]}"
    clean_comment = user_comment.strip()
    if clean_comment:
        comment = f"{comment}; {clean_comment}"
    return entry.build_line(
        row_id=row_id,
        day=today.isoformat(),
        sign=sign,
        op_type=typ,
        category=event,
        eff_category="-",
        amount=amount,
        balance=balance,
        comment=comment,
    )


def consume_calendar_line(line, journal_ref, fact_amount=""):
    """Строка CALENDAR как исполненная: Lifecycle=CONSUMED + JournalRef (spec:calendar-plans).
    Дата события не сдвигается (VAL-CAL-07) - меняются только ячейки.
    Г.1.5: при расхождении факта с планом в комментарий дописывается пометка
    'фактическая сумма: N' (для человека; после CONSUMED прогноз считается
    из журнала)."""
    cells = confirm.fields(line)
    cells[4] = "CONSUMED"
    cells[6] = journal_ref
    # сравнение по модулю: календарь хранит знак, диалог - абсолютную сумму
    if fact_amount and abs(Decimal(fact_amount)) != abs(Decimal(cells[2])):
        cells[7] = mark_fact_amount(cells[7], fact_amount)
    return build_calendar_line(*cells)


def calendar_rows(lines):
    """Строки-записи таблицы CALENDAR из текста исходника.

    Блок '## 3.' ... '## 4.'; шапка (первой ячейкой 'Date') и разделитель
    пропускаются.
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
            if all(re.fullmatch(r":?-+:?", c) for c in cells):
                continue
            rows.append(line)
    return rows


def has_live_plan(lines, dt, event):
    """Живой план (PLANNED/CONFIRMED) на дату dt с событием event -
    защита от дублей (Г.3): план в календаре один, не плодим."""
    for row in calendar_rows(lines):
        cells = confirm.fields(row)
        if (
            len(cells) > 4
            and cells[0] == dt
            and cells[1].strip().casefold() == event.strip().casefold()
            and cells[3].upper() == "DEBT"
            and cells[4].upper() in ("PLANNED", "CONFIRMED")
        ):
            return True
    return False


def add_plan_line(lines, new_line):
    """Дописать строку плана в календарь: после последней строки блока
    ## 3; пустой блок - перед заголовком ## 4. Чистая функция (D-008 (чистые функции)).
    """
    rows = calendar_rows(lines)
    result = lines[:]
    if rows:
        result.insert(result.index(rows[-1]) + 1, new_line)
    else:
        marker = next((i for i, l in enumerate(result) if l.startswith("## 4.")), None)
        if marker is None:
            return result
        result.insert(marker, new_line)
    return result


def _date_term(term):
    """Слово запроса - префикс даты? Вернуть предикат для ячейки Date.

    '15.12.2026'/'2026-12-15' - точный день; '15.12' - любой год (ДД.ММ);
    '2026-12'/'2026' - календарный префикс. None - слово не дата."""
    m = re.fullmatch(r"(\d{1,2})\.(\d{1,2})(?:\.(\d{4}))?", term)
    if m:
        day, month, year = m.groups()
        if year:
            norm = f"{year}-{int(month):02d}-{int(day):02d}"
            return lambda d: d.startswith(norm)
        tail = f"{int(month):02d}-{int(day):02d}"
        return lambda d: d[5:] == tail
    if re.fullmatch(r"\d{4}(-\d{2}(-\d{2})?)?", term):
        return lambda d: d.startswith(term)
    return None


def _search_term(term):
    """Слово запроса - предикат 'строка подходит' (Б.11).

    Приоритет: алиас типа ('кредит') → дата ('15.12', '2026-12') → подстрока
    названия/комментария без учета регистра."""
    t = term.strip().casefold()
    if not t:
        return lambda cells: True
    typ = resolve_calendar_type(t)
    if typ is None and t.upper() in {"INCOME", "ESSENT", "DEBT", "ONEOFF"}:
        typ = t.upper()
    if typ is not None:
        return lambda cells: len(cells) > 3 and cells[3].strip().upper() == typ
    date_pred = _date_term(t)
    if date_pred is not None:
        return lambda cells: bool(cells) and date_pred(cells[0].strip())
    needle = t
    return (
        lambda cells: needle
        in (
            (cells[1] if len(cells) > 1 else "")
            + " "
            + (cells[7] if len(cells) > 7 else "")
        ).casefold()
    )


def filter_rows(rows, query):
    """Отобрать строки CALENDAR поисковым запросом (чистая, Б.11).

    Слова через пробел - каждое сужает выборку (логика 'и'): тип по алиасу,
    префикс даты, подстрока названия/комментария (без учета регистра).
    Пустой запрос - все строки. Результат отсортирован по дате."""
    preds = [_search_term(t) for t in query.split()]
    matched = [r for r in rows if all(p(confirm.fields(r)) for p in preds)]
    return sorted(matched, key=lambda r: confirm.fields(r)[0])


def resolve_row_choice(raw, count):
    """Чистое ядро (D-008 (чистые функции)): номер строки из списка count штук.

    Возвращает номер (1..count); None - не распознано, переспрос;
    -1 - слово из единого словаря (cli.is_back), команда отменяется без изменений (D-038 (переспрос поведением)).
    """
    if cli.is_back(raw):
        return -1
    try:
        choice = int(raw.strip())
    except ValueError:
        return None
    if not 1 <= choice <= count:
        return None
    return choice


def choose_calendar_row(base_rows, prompt, cancelled):
    """Грязный помощник (D-008 (чистые функции)): поиск → список → выбор номера строки.

    Возвращает выбранную строку; None - отмена (слово из единого словаря), отмена уже
    озвучена сообщением cancelled. Одинаков для всех команд календаря."""
    while True:
        query = input(messages.SEARCH_PROMPT).strip()
        rows = base_rows
        if query:
            rows = filter_rows(base_rows, query)
            print(messages.SEARCH_FOUND.format(n=len(rows)))
            if not rows:
                print(messages.SEARCH_NOTHING)
                continue
        break

    for i, row in enumerate(rows, start=1):
        cells = confirm.fields(row)
        print(
            f"{i}. {cells[0]} | {cells[1]} | {cells[2]} ₽ " f"| {cells[3]} | {cells[4]}"
        )

    current = prompt
    while True:
        raw = input(current)
        row_no = resolve_row_choice(raw, len(rows))
        if row_no == -1:
            print(cancelled)
            return None
        if row_no is not None:
            return rows[row_no - 1]
        current = messages.CHOICE_BAD


def find_duplicate(rows, dt, event, typ):
    """Точный дубль плана: та же дата, название и тип, живой lifecycle
    (PLANNED/CONFIRMED). Возвращает найденную строку или None.

    Защита от задвоения дохода: дубль INCOME опаснее дубля расхода -
    задвоенный расход завышает резерв (консерватизм), а задвоенный доход
    завышает прогноз (оптимизм) - WorstDate выглядит ровнее реальности.
    """
    for row in rows:
        cells = confirm.fields(row)
        if len(cells) < 5:
            continue
        if cells[0] != dt or cells[1].casefold() != event.casefold() or cells[3] != typ:
            continue
        if cells[4].upper() not in {"PLANNED", "CONFIRMED"}:
            continue
        return row
    return None


ROLLOVER_TYPES = {"ESSENT", "INCOME"}


def _carry_comment(comment):
    """Комментарий источника переносим без пометки фактической суммы:
    она - артефакт исполнения источника (Г.1.5); у нового плана
    фактической суммы еще нет, пометка ввела бы в заблуждение.
    Остальной текст сохраняется."""
    prefix = messages.FACT_IN_CALENDAR.split("{")[0]
    return re.sub(rf"\s*;?\s*{re.escape(prefix)}[\d.]+", "", comment).strip()


def propose_next_month(lines, target_year, target_month):
    """Черновик календаря на месяц (target_year, target_month) - чистое
    ядро В.2 (D-060 (актуализация календаря)): перенос ESSENT/INCOME из
    предыдущего месяца; ONEOFF и CANCELLED не переносятся; CONSUMED -
    источник, как и живые; день месяца клампится на длину целевого;
    lifecycle по происхождению (CONFIRMED сохраняется, иначе PLANNED).
    Дубль в целевом месяце - пропуск со слежением (skipped). Возвращает
    (proposals, skipped): готовые строки и отклоненные дубли для отчета
    экрана. Ничего не пишет."""
    rows = calendar_rows(lines)
    first = date(target_year, target_month, 1)
    last_day = calendar.monthrange(target_year, target_month)[1]
    prev = first - timedelta(days=1)
    proposals = []
    skipped = []
    for row in rows:
        cells = confirm.fields(row)
        if len(cells) < 5:
            continue
        typ = cells[3].strip().upper()
        if typ not in ROLLOVER_TYPES:
            continue
        lifecycle = cells[4].strip().upper()
        if lifecycle == "CANCELLED":
            continue
        try:
            when = date.fromisoformat(cells[0].strip())
        except ValueError:
            continue
        if (when.year, when.month) != (prev.year, prev.month):
            continue
        new_dt = date(target_year, target_month, min(when.day, last_day)).isoformat()
        if find_duplicate(rows + proposals, new_dt, cells[1], typ) is not None:
            skipped.append(row)
            continue
        new_lifecycle = "CONFIRMED" if lifecycle == "CONFIRMED" else "PLANNED"
        proposals.append(
            build_calendar_line(
                new_dt,
                cells[1],
                cells[2],
                typ,
                new_lifecycle,
                flag=cells[5].strip() if len(cells) > 5 else "",
                comment=_carry_comment(cells[7]) if len(cells) > 7 else "",
            )
        )
    return proposals, skipped


def data_as_of(root):
    """DataAsOfDate: явная из model.json, иначе авто из journal.csv (R-DEF-03).

    None - вычислить не удалось; страж даты тогда пропускается (валидатор
    все равно отметит просроченный план предупреждением).
    """
    model = json.loads((root / "data" / "model.json").read_text(encoding="utf-8"))
    explicit = str(model.get("data_as_of_date") or "").strip()
    if explicit:
        return date.fromisoformat(explicit)
    journal_csv = root / "data" / "journal.csv"
    if not journal_csv.exists():
        return None
    with journal_csv.open(encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    if not rows:
        return None
    try:
        return data_as_of_date(model, rows)
    except (KeyError, TypeError, ValueError):
        return None


def ask_event():
    """Название события (в Event - дословно); None - пустое или есть '|'."""
    event = input(messages.CALENDAR_EVENT_PROMPT).strip()
    if not event:
        print(messages.CALENDAR_EVENT_EMPTY)
        return None
    if "|" in event:
        print(messages.BAD_COMMENT)
        return None
    return event


PLAN_TYPE_MENU = [
    (
        ("доход", "зарплата", "премия", "поступление"),
        messages.ENTRY_TYPE_INCOME,
        "INCOME",
    ),
    (
        ("обязательство", "обязательный", "жкх", "услуга", "услуги"),
        messages.ENTRY_TYPE_ESSENT,
        "ESSENT",
    ),
    (("кредит", "долг"), messages.PLAN_TYPE_DEBT, "DEBT"),
    (("другое", "разовая", "разовое", "покупка"), messages.PLAN_TYPE_OTHER, "ONEOFF"),
]

LIFECYCLE_MENU = [
    (("планируется", "план"), messages.LIFECYCLE_PLANNED_OPT, "PLANNED"),
    (
        ("подтверждаю", "подтверждено", "точно"),
        messages.LIFECYCLE_CONFIRMED_OPT,
        "CONFIRMED",
    ),
    (("ориентировочно",), messages.LIFECYCLE_TENTATIVE_OPT, "TENTATIVE"),
]

STATUS_LIFECYCLE_MENU = LIFECYCLE_MENU + [
    (("отмена", "отменено"), messages.LIFECYCLE_CANCELLED_OPT, "CANCELLED"),
]

ORDER_EXPENSE_MENU = [
    (("по умолчанию",), messages.ORDER_DEFAULT_EXPENSE, ""),
    (("после дохода", "после"), messages.ORDER_AFTER_INCOME, "pay_after_income=true"),
]

ORDER_INCOME_MENU = [
    (("по умолчанию",), messages.ORDER_DEFAULT_INCOME, ""),
    (
        ("до обязательных", "до"),
        messages.ORDER_BEFORE_DEBTS,
        "income_timing=EARLY_CONFIRMED",
    ),
]

EDIT_FIELD_MENU = [
    (("дату", "дата"), messages.EDIT_OPT_DATE, "date"),
    (("название",), messages.EDIT_OPT_EVENT, "event"),
    (("сумму", "сумма"), messages.EDIT_OPT_AMOUNT, "amount"),
    (("статус",), messages.EDIT_OPT_LIFECYCLE, "lifecycle"),
    (("порядок", "флаг"), messages.EDIT_OPT_FLAG, "flag"),
    (("комментарий",), messages.EDIT_OPT_COMMENT, "comment"),
    (("готово",), messages.EDIT_OPT_DONE, "done"),
]


def ask_type():
    """Тип события: цифра из меню или слово; None - пустой ввод (отмена)."""
    return cli.choose(PLAN_TYPE_MENU)


def ask_date(as_of):
    """Дата события; None - невалидна или ≤ DataAsOfDate (D-020 (календарь и прошлые даты))."""
    raw = input(messages.CALENDAR_DATE_PROMPT).strip()
    try:
        day = date.fromisoformat(raw)
    except ValueError:
        print(messages.START_INVALID.format(raw=raw))
        return None
    if as_of is not None and day <= as_of:
        print(messages.CALENDAR_DATE_PAST.format(date=raw, as_of=as_of.isoformat()))
        return None
    return raw


def ask_lifecycle():
    """Уверенность: цифра из меню или слово; Enter - 'планируется'."""
    return cli.choose(LIFECYCLE_MENU, default=0)


def ask_flag(typ, lifecycle):
    """Порядок внутри дня - свои варианты для дохода и для расхода (Б.10).

    Вариант дохода 'до обязательных' ставит income_timing=EARLY_CONFIRMED,
    а валидатор требует для него Lifecycle=CONFIRMED (spec:intraday-order) - при другом
    статусе вопрос не задается, остается порядок по умолчанию.
    """
    if typ == "INCOME":
        if lifecycle != "CONFIRMED":
            return ""
        menu = ORDER_INCOME_MENU
    else:
        menu = ORDER_EXPENSE_MENU
    print(messages.ORDER_TITLE)
    return cli.choose(menu, default=0)


def _publish(root):
    """Опубликовать свежие данные после записи."""
    return publication.publish(root)


def run_plan(root):
    """Дописать событие в CALENDAR, затем convert -> validate."""
    src = root / "data" / SOURCE_NAME
    if not src.exists():
        print(messages.SOURCE_NOT_FOUND)
        return 1

    lines = src.read_text(encoding="utf-8").splitlines()
    rows = calendar_rows(lines)

    event = ask_event()
    if event is None:
        return 1
    typ = ask_type()
    if typ is None:
        return 1
    dt = ask_date(data_as_of(root))
    if dt is None:
        return 1
    amount = entry.ask_amount(messages.CALENDAR_AMOUNT_PROMPT)
    if amount is None:
        return 1
    lifecycle = ask_lifecycle()
    if lifecycle is None:
        return 1
    if lifecycle == "TENTATIVE":
        print(messages.TENTATIVE_NOTE)
    flag = ask_flag(typ, lifecycle)
    if flag is None:
        return 1
    comment = entry.ask_comment()
    if comment is None:
        return 1

    # страж задвоения дохода: найден дубль - уточняем, другой это доход
    # или ошибочный дубль; дубль не создаем (D-031 (единый стиль развилок))
    if typ == "INCOME":
        twin = find_duplicate(rows, dt, event, typ)
        if twin is not None:
            print(messages.DUP_INCOME_FOUND)
            print(f"  {twin.strip()}")
            answer = cli.choose(
                [
                    (("другой",), messages.DUP_INCOME_OTHER),
                    (("дубль",), messages.DUP_INCOME_DUP),
                ]
            )
            if answer is None:
                return 1
            if answer == 1:
                print(messages.DUP_INCOME_ABORT)
                return 1
            refined = input(messages.DUP_INCOME_RENAME_PROMPT).strip()
            if not refined or "|" in refined or refined.casefold() == event.casefold():
                print(messages.DUP_INCOME_BAD_NAME)
                return 1
            event = refined

    new_line = build_plan_line(
        dt, event, amount, typ, lifecycle, flag=flag, comment=comment
    )

    if not rows and not any(l.startswith("## 4.") for l in lines):
        print(messages.CALENDAR_BLOCK_NOT_FOUND)
        return 1
    lines = add_plan_line(lines, new_line)

    storage.write_atomic(src, lines)
    print(messages.PLAN_ADDED)
    print(f"  {new_line.strip()}")
    return _publish(root)


PLAN_DELETE_CONFIRM_MENU = [
    (("нет", "оставить"), messages.PLAN_DELETE_OPT_KEEP, "no"),
    (("да", "удалить"), messages.PLAN_DELETE_OPT_DELETE, "yes"),
    ((), messages.MENU_EXIT, "exit"),
]


def run_delete(root):
    """Удалить неисполненное событие календаря (CONSUMED не предлагаются).
    Только после явного подтверждения с показом строки; Enter = 'Нет' -
    шаг назад к выбору строки; слово из единого словаря - отмена команды (D-041 (не выбрасывает пользователя)).
    """
    src = root / "data" / SOURCE_NAME
    if not src.exists():
        print(messages.SOURCE_NOT_FOUND)
        return 1

    lines = src.read_text(encoding="utf-8").splitlines()
    rows = [r for r in calendar_rows(lines) if is_deletable(confirm.fields(r))]

    if not rows:
        print(messages.PLAN_DELETE_EMPTY)
        return 1

    while True:
        victim = choose_calendar_row(
            rows, messages.PLAN_DELETE_PROMPT, messages.PLAN_DELETE_CANCELLED
        )
        if victim is None:
            return 1

        print(f"  {victim.strip()}")
        print(messages.PLAN_DELETE_ASK)
        answer = cli.choose(PLAN_DELETE_CONFIRM_MENU, default=0)
        if answer in (None, "exit"):
            print(messages.PLAN_DELETE_CANCELLED)
            return 1
        if answer == "yes":
            break
        # 'Нет' - шаг назад: выбор строки заново через того же помощника -
        # список на экране и индексы совпадают по построению

    lines.remove(victim)
    storage.write_atomic(src, lines)
    print(messages.PLAN_DELETED)
    print(f"  {victim.strip()}")
    return _publish(root)


def ask_edit_date():
    """Новая дата при правке: проверяется только формат; прошедшие даты
    разрешены - перенос просроченного плана легален (правка, не создание).
    Пустой ввод - None: поле не меняем."""
    while True:
        raw = input(messages.EDIT_DATE_PROMPT).strip()
        if not raw:
            return None
        try:
            date.fromisoformat(raw)
        except ValueError:
            print(messages.START_INVALID.format(raw=raw))
            continue
        return raw


def ask_edit_event():
    """Новое название; пустой ввод - None (не меняем)."""
    raw = input(messages.EDIT_EVENT_PROMPT).strip()
    if not raw:
        return None
    return raw


def ask_edit_amount(current):
    """Новая сумма при правке: положительное число, язык журнала; пустой
    ввод - None (не меняем). Переспрос не-числа и неположительного (П-02).
    Возвращает хранимый формат (знак - свойство типа, calendar_amount)."""
    typ = current[3].upper()
    base = current[2] if typ == "INCOME" else str(-Decimal(current[2]))
    while True:
        raw = input(messages.EDIT_AMOUNT_PROMPT).strip()
        if not raw:
            return None
        value, problem = resolve_fact_amount(raw, base)
        if problem is None:
            return calendar_amount(typ, value)
        if problem == "bad":
            print(messages.FACT_AMOUNT_BAD.format(raw=raw))
        else:
            print(messages.AMOUNT_NOT_POSITIVE)


def ask_edit_lifecycle(current):
    """Новый статус из меню (как 'смени статус'); None - назад без правки
    (отмена меню или статус совпал с текущим)."""
    chosen = cli.choose(STATUS_LIFECYCLE_MENU)
    if chosen is None:
        return None
    if chosen == current[4].upper():
        print(messages.PLAN_STATUS_SAME)
        return None
    if chosen == "TENTATIVE":
        print(messages.TENTATIVE_NOTE)
    elif current[4].upper() == "TENTATIVE":
        print(messages.TENTATIVE_LEFT)
    return chosen


def ask_edit_flag(current):
    """Порядок внутри дня при правке: меню как в 'запланируй'; доходу
    вариант 'до обязательных' только со статусом 'Подтверждаю' (spec:intraday-order) -
    иначе поле не меняем (None). Пустой ввод - None."""
    typ = current[3].upper()
    if typ == "INCOME" and current[4].upper() != "CONFIRMED":
        return None
    menu = ORDER_INCOME_MENU if typ == "INCOME" else ORDER_EXPENSE_MENU
    return cli.choose(menu, default=None)


def run_edit(root):
    """Редактировать запись календаря (Г.1.6б): сессия правок одной строки.

    Выбор строки - общий помощник (только живые: CONSUMED - доказательство,
    D-039 (удаление только живых планов)). Поля правятся по одному, строка печатается после каждой правки.
    Файл трогаем один раз - на 'Готово', валидатор тоже один (строгость spec:error-corrections
    вокруг ядра, не внутри диалога). Enter в меню полей = 'Готово'."""
    src = root / "data" / SOURCE_NAME
    if not src.exists():
        print(messages.SOURCE_NOT_FOUND)
        return 1

    lines = src.read_text(encoding="utf-8").splitlines()
    rows = [r for r in calendar_rows(lines) if is_open(confirm.fields(r))]

    if not rows:
        print(messages.EDIT_EMPTY)
        return 1

    victim = choose_calendar_row(
        rows, messages.EDIT_ROW_PROMPT, messages.EDIT_CANCELLED
    )
    if victim is None:
        return 1

    current = confirm.fields(victim)
    changed = False

    while True:
        field = cli.choose(EDIT_FIELD_MENU, default=None)
        if field is None or field == "done":
            break
        if field == "date":
            new = ask_edit_date()
        elif field == "event":
            new = ask_edit_event()
        elif field == "amount":
            new = ask_edit_amount(current)
        elif field == "lifecycle":
            new = ask_edit_lifecycle(current)
        elif field == "flag":
            new = ask_edit_flag(current)
        else:  # comment
            new = input(messages.EDIT_COMMENT_PROMPT).strip()
        if new is None:
            continue
        current = apply_edit(current, field, new)
        if (
            field == "lifecycle"
            and current[5] == "income_timing=EARLY_CONFIRMED"
            and new != "CONFIRMED"
        ):
            current = apply_edit(current, "flag", "")
            print(messages.EDIT_FLAG_CLEARED)
        changed = True
        print(messages.EDIT_NOW)
        print("  " + build_calendar_line(*current).strip())
        print()

    if not changed:
        print(messages.EDIT_CANCELLED)
        return 1

    lines[lines.index(victim)] = build_calendar_line(*current)
    storage.write_atomic(src, lines)
    print(messages.EDIT_DONE)
    print("  " + build_calendar_line(*current).strip())
    return _publish(root)


def resolve_fact_amount(raw, plan_amount):
    """Сумма факта для 'исполнено' (чистая функция, тесты - test_plan.py).

    Пустой ввод - сумма из плана. Запятая-разделитель приводится к точке.
    Не-число - ("", "bad"); ноль или минус - ("", "nonpositive"): неположительный
    факт в журнал попасть не должен (П-02). Принятая сумма квантуется до копеек
    ROUND_HALF_UP (Г.1.5).
    """
    raw = raw.strip().replace(",", ".")
    if not raw:
        amount = Decimal(plan_amount).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        return str(amount), None
    try:
        amount = Decimal(raw)
        if not amount.is_finite():
            raise InvalidOperation
        # Г.1.5: ниже копейки сумме в журнале жить негде; ROUND_HALF_UP совпадает
        # с правилом округления на выводе - расхождений между записью и показом нет.
        amount = amount.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    except InvalidOperation:
        return "", "bad"
    if amount <= 0:
        return "", "nonpositive"
    return str(amount), None


def mark_fact_amount(comment, amount):
    """Пометка о фактической сумме в комментарий календарной строки (Г.1.5).

    Чистая функция. Пустой комментарий - просто пометка; непустой -
    'старый текст; фактическая сумма: N'. Плановая сумма в строке не трогается:
    после CONSUMED прогноз считается из журнала, пометка - для человека.
    """
    mark = messages.FACT_IN_CALENDAR.format(amount=amount)
    return f"{comment}; {mark}" if comment.strip() else mark


def resolve_fact_menu(raw):
    """Развилка источника суммы факта (Г.1.5, чистая функция).

    '1'/'да' - как в плане, '2'/'нет' - ввести вручную, '0' или слово из единого словаря - отмена.
    Слова в любом регистре - единый язык развилок CLI. Неизвестно - None.
    """
    raw = raw.strip().casefold()
    if raw in {"1", "да"}:
        return "plan"
    if raw in {"2", "нет"}:
        return "ask"
    if raw == "0" or cli.is_back(raw):
        return "cancel"
    return None


def ask_fact_amount(plan_amount):
    """Ручной ввод фактической суммы (Г.1.5): цикл с переспросом.

    'назад' - вернуться в развилку 'как в плане?' (сигнал "__back__";
    None означает отмену команды). Пустой ввод не принимается - 'как в плане'
    выбирается явно в развилке, тайных умолчаний в этом диалоге нет.
    Сумму проверяет чистая resolve_fact_amount.
    """
    while True:
        raw = input(messages.FACT_AMOUNT_ENTER).strip()
        if not raw:
            print(messages.FACT_AMOUNT_EMPTY)
            continue
        if raw.casefold() == "назад":
            return "__back__"
        if cli.is_back(raw):
            return None
        value, problem = resolve_fact_amount(raw, plan_amount)
        if problem is None:
            return value
        if problem == "bad":
            print(messages.FACT_AMOUNT_BAD.format(raw=raw))
        else:
            print(messages.AMOUNT_NOT_POSITIVE)


def ask_consume_comment():
    """Комментарий пользователя к факту исполнения: один вопрос всегда.

    Пустой Enter - без комментария (""); слово из единого словаря выхода
    (cli.is_back) - отмена команды (None).
    """
    raw = input(messages.CONSUME_COMMENT_PROMPT).strip()
    if raw and cli.is_back(raw):
        return None
    return raw


def run_consume(root):
    """Исполнить план: факт в JOURNAL (экономическая дата операции,
    D-078 (экономическая дата операции)) + CALENDAR=CONSUMED
    с JournalRef (spec:calendar-plans). Замыкает защиту от двойного учета: план из прогноза
    исключен, касса учтена, связь однонаправленная (CALENDAR.JournalRef).
    """
    src = root / "data" / SOURCE_NAME
    if not src.exists():
        print(messages.SOURCE_NOT_FOUND)
        return 1

    lines = src.read_text(encoding="utf-8").splitlines()
    journal = confirm.journal_rows(lines)
    rows = [r for r in calendar_rows(lines) if eligible_for_consume(confirm.fields(r))]

    if not rows:
        print(messages.CONSUME_EMPTY)
        return 1

    chosen = choose_calendar_row(
        rows, messages.CONSUME_PROMPT, messages.CONSUME_CANCELLED
    )
    if chosen is None:
        return 1

    today = date.today()
    # сегодняшний CONF ('операций не было') реальное исполнение заменяет (Б.10)
    lines, conf_row = confirm.remove_today_conf(lines, journal, today)
    if conf_row is not None:
        journal.remove(conf_row)
        print(messages.CONF_REPLACED)
        print(f"  - {conf_row.strip()}")

    cells = confirm.fields(chosen)
    last_date = entry.last_journal_date(journal) or date.min
    closed_raw = debt.get_param(lines, "### 4.1", "LnormCompletedFullMonths")
    op_date = entry.ask_operation_date(
        last_date,
        today,
        closed_months=entry.closed_months_from_value(closed_raw),
    )
    if op_date is None:
        print(messages.CONSUME_CANCELLED)
        return 1
    row_id = entry.next_id(journal, op_date)
    last_balance = entry.last_balance(journal)

    # Г.1.5: любое 'исполнено' спрашивает фактическую сумму: развилка
    # 'как в плане?', при 'нет' - ввод с переспросом и путями из единого словаря.
    # spec:debt-freshness: факт платежа по кредиту устаряет весь портфель - MODEL в STALE.
    is_debt = cells[3].upper() == "DEBT"
    # Диалог говорит на языке модуля (как журнал); знак - свойство типа:
    # для расхода факт возвращается в календарь отрицательным (его формат).
    is_income = cells[3].upper() == "INCOME"
    plan_amount = cells[2]
    plan_q = Decimal(plan_amount).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    base_amount = str(plan_q) if is_income else str(-plan_q)
    value = None
    while value is None:
        raw = input(messages.FACT_SAME_PROMPT.format(amount=base_amount)).strip()
        choice = resolve_fact_menu(raw)
        if choice == "plan":
            value = base_amount
        elif choice == "cancel":
            print(messages.CONSUME_CANCELLED)
            return 1
        elif choice == "ask":
            entered = ask_fact_amount(base_amount)
            if entered == "__back__":
                continue
            if entered is None:
                print(messages.CONSUME_CANCELLED)
                return 1
            value = entered
        else:
            print(messages.FACT_SAME_BAD)
    user_comment = ask_consume_comment()
    if user_comment is None:
        print(messages.CONSUME_CANCELLED)
        return 1
    if value != base_amount:
        cells[2] = value if is_income else str(-Decimal(value))
    if is_debt:
        lines[:] = debt.set_freshness(lines, "STALE")

    fact = build_fact_line(
        cells,
        op_date,
        row_id,
        last_balance,
        plan_amount=base_amount,
        user_comment=user_comment,
    )
    consumed = consume_calendar_line(chosen, row_id, fact_amount=value)

    lines.insert(lines.index(journal[-1]) + 1, fact)
    lines[lines.index(chosen)] = consumed
    storage.write_atomic(src, lines)
    print(messages.CONSUME_ADDED)
    print(f"  {fact.strip()}")
    print(f"  {consumed.strip()}")
    if is_debt:
        print(messages.DEBT_NOW_STALE)
    return _publish(root)


PROLONG_ROW_MENU = [
    (("записать", "да"), messages.PROLONG_OPT_WRITE, "write"),
    (("изменить",), messages.PROLONG_OPT_EDIT, "edit"),
    (("не переносить", "нет"), messages.PROLONG_OPT_SKIP, "skip"),
]


def _edit_proposal(line):
    """Правка предложенной строки до записи: та же сессия полей, что и в
    'редактируй' (apply_edit + EDIT_FIELD_MENU). 'Готово' без правок -
    строка уходит как есть. Прямая запись в файл здесь не нужна:
    принятое дописывает run_prolong."""
    current = confirm.fields(line)
    while True:
        field = cli.choose(EDIT_FIELD_MENU, default=None)
        if field is None or field == "done":
            break
        if field == "date":
            new = ask_edit_date()
        elif field == "event":
            new = ask_edit_event()
        elif field == "amount":
            new = ask_edit_amount(current)
        elif field == "lifecycle":
            new = ask_edit_lifecycle(current)
        elif field == "flag":
            new = ask_edit_flag(current)
        else:
            new = input(messages.EDIT_COMMENT_PROMPT).strip()
        if new is None:
            continue
        current = apply_edit(current, field, new)
        if (
            field == "lifecycle"
            and current[5] == "income_timing=EARLY_CONFIRMED"
            and new != "CONFIRMED"
        ):
            current = apply_edit(current, "flag", "")
            print(messages.EDIT_FLAG_CLEARED)
        print(messages.EDIT_NOW)
        print("  " + build_calendar_line(*current).strip())
        print()
    return build_calendar_line(*current)


def run_prolong(root):
    """В.2 (D-060 (актуализация календаря)): продлить календарь на месяц,
    следующий за DataAsOfDate. Экран предложений; построчный проход:
    записать / изменить / не переносить; запись через add_plan_line,
    публикация общая. Повторный прогон не плодит дубли - ядро отсекает
    живые дубли в целевом месяце."""
    src = root / "data" / SOURCE_NAME
    if not src.exists():
        print(messages.SOURCE_NOT_FOUND)
        return 1

    lines = src.read_text(encoding="utf-8").splitlines()
    base = data_as_of(root) or date.today()
    ty, tm = add_months(base.year, base.month, 1)

    proposals, skipped = propose_next_month(lines, ty, tm)
    if not proposals:
        print(messages.PROLONG_EMPTY)
        return 1

    print(messages.PROLONG_TITLE.format(month=messages.MONTHS_ACC[tm]))
    if skipped:
        print(messages.PROLONG_DUP.format(n=len(skipped)))

    accepted = []
    for line in proposals:
        print(f"  {line.strip()}")
        choice = cli.choose(PROLONG_ROW_MENU, default=0)
        if choice == "write":
            accepted.append(line)
        elif choice == "edit":
            accepted.append(_edit_proposal(line))

    if not accepted:
        print(messages.PROLONG_NOTHING_TAKEN)
        return 1

    kept = []
    skipped_dup = 0
    base_rows = calendar_rows(lines)
    for line in accepted:
        cells = confirm.fields(line)
        if (
            cells[4].strip().upper() in {"PLANNED", "CONFIRMED"}
            and find_duplicate(base_rows + kept, cells[0], cells[1], cells[3]) is not None
        ):
            skipped_dup += 1
            continue
        kept.append(line)

    if not kept:
        if skipped_dup:
            print(messages.PROLONG_DUP_SKIPPED.format(n=skipped_dup))
        print(messages.PROLONG_NOTHING_TAKEN)
        return 1

    for line in kept:
        lines = add_plan_line(lines, line)
    storage.write_atomic(src, lines)
    print(messages.PROLONG_DONE.format(n=len(kept)))
    for line in kept:
        print(f"  {line.strip()}")
    if skipped_dup:
        print(messages.PROLONG_DUP_SKIPPED.format(n=skipped_dup))
    return _publish(root)
