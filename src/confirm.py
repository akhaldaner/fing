"""Команда 'подтверди': авто-CONF 'операций не было' (Шаг 7).

1. Дописывает строку A-ГГГГММДД-CONF (balance_confirmation) в data/user_data.md.
2. Вызывает convert_user.py, затем validate.py.

Исходник - data/user_data.md (тот же путь читает convert_user.py).
Формат строки - строго как у A-20261104-CONF в исходнике.
"""

import re
import subprocess
import sys
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path

import cli
import convert_user
import dates
import messages
import source_tables
import storage

SOURCE_NAME = "user_data.md"


def journal_rows(lines):
    """Вернуть строки-записи таблицы JOURNAL из текста исходника.

    Секция JOURNAL - от заголовка '## 1.' до '## 2.';
    записи - строки, начинающиеся с '| A-' (пропускаем шапку и |---|).
    """
    in_journal = False
    rows = []
    for line in lines:
        if line.startswith("## 1."):
            in_journal = True
            continue
        if in_journal and line.startswith("## 2."):
            break
        if in_journal and line.lstrip().startswith("| A-"):
            rows.append(line)
    return rows


def fields(row_line):
    """Разрезать строку таблицы на ячейки и убрать пробелы по краям."""
    return [cell.strip() for cell in row_line.strip().strip("|").split("|")]


def _parse_money(raw):
    """Деньги из свободного ввода: запятая и пробелы простим; None - мусор."""
    try:
        return Decimal(raw.replace(",", ".").replace(" ", ""))
    except InvalidOperation:
        return None


def _is_separator(cells):
    """Строка-разделитель markdown-таблицы (|---|:--:|)."""
    return bool(cells) and all(re.fullmatch(r":?-+:?", c) for c in cells)


def _append_model_row(lines, section, prefix, record):
    """Дописать строку в подтаблицу MODEL по шапке; номер присвоить самой.
    Общая механика открытого слоя D (### 4.2) и решений модели (### 4.3):
    столбцы из шапки, ID = prefix + порядковый номер, вставка после
    последней строки таблицы. Подблока нет - исходник без изменений.
    """
    header = None
    header_idx = None
    sep_idx = None
    last_row = None
    max_id = 0
    in_section = False
    for i, line in enumerate(lines):
        if line.startswith("### "):
            in_section = line.startswith(section)
            continue
        if line.startswith("## "):
            in_section = False
            continue
        if not in_section or not line.lstrip().startswith("|"):
            continue
        cells = fields(line)
        if not cells:
            continue
        if _is_separator(cells):
            sep_idx = i
            continue
        if header is None:
            header = cells
            header_idx = i
            continue
        last_row = i
        if cells[0].startswith(prefix):
            try:
                max_id = max(max_id, int(cells[0][len(prefix) :]))
            except ValueError:
                pass
    if header is None:
        return lines
    new_id = f"{prefix}{max_id + 1:03d}"
    row_cells = [new_id if name == "ID" else record.get(name, "") for name in header]
    new_line = "| " + " | ".join(row_cells) + " |"
    result = lines[:]
    anchor = last_row
    if anchor is None:
        anchor = sep_idx if sep_idx is not None else header_idx
    result.insert(anchor + 1, new_line)
    return result


def add_d_record(lines, record, notify=None):
    """Дописать находку в слой D. Подблока нет - каноническое создание
    у единого писаря (D-074 (создание подблоков MODEL)); создание
    объявляется через notify один раз."""
    return source_tables.append_record(
        lines, source_tables.SECTION_OPEN_LAYER, record, notify=notify
    )


def add_decision(lines, record, notify=None):
    """Писарь решений модели (### 4.3): дописать запись, номер присвоить самой.
    Решения модели не блокируют P1 (spec:open-problems); в открытый слой не пишутся.
    record - словарь {имя столбца: значение}; ID генерируется писарем.
    Подблока нет - каноническое создание у единого писаря MODEL;
    создание объявляется через notify один раз.
    """
    return source_tables.append_record(
        lines, source_tables.SECTION_DECISIONS, record, notify=notify
    )


def decision_records(lines):
    """Ридер решений модели (### 4.3): все записи по шапке таблицы.
    Зеркало add_decision: тот же подблок, те же столбцы по договору.
    Возвращает список словарей {столбец: значение}; подблока нет - [].
    """
    header = None
    records = []
    in_section = False
    for line in lines:
        if line.startswith("### "):
            in_section = line.startswith("### 4.3")
            header = None
            continue
        if line.startswith("## "):
            in_section = False
            continue
        if not in_section or not line.lstrip().startswith("|"):
            continue
        cells = fields(line)
        if not cells or _is_separator(cells):
            continue
        if header is None:
            header = cells
            continue
        records.append(dict(zip(header, cells)))
    return records


def remove_today_conf(lines, journal, today):
    """Убрать сегодняшний CONF ('операций не было'): реальная операция дня
    его заменяет (Б.10). Возвращает (строки, conf-строка или None); входной
    список не меняет - пересобирается копия (D-008 (чистые функции))."""
    conf_id = f"A-{today:%Y%m%d}-CONF"
    conf_row = next((r for r in journal if fields(r)[0] == conf_id), None)
    if conf_row is None:
        return lines, None
    return [line for line in lines if line != conf_row], conf_row


def convert_and_validate(root):
    """Запустить convert_user.py, затем validate.py; вернуть код возврата."""
    for script in ("convert_user.py", "validate.py"):
        result = subprocess.run([sys.executable, str(root / "src" / script)])
        if result.returncode != 0:
            return result.returncode
    return 0


def open_d_records(lines):
    """Ридер слоя D (### 4.2): открытые записи по шапке таблицы.
    Возвращает список словарей {столбец: значение} для Status
    OPEN и IN_PROGRESS (spec:open-problems, В.1.2).
    Зеркало add_d_record: тот же подблок, те же столбцы по договору."""
    header = None
    records = []
    in_section = False
    for line in lines:
        if line.startswith("### "):
            in_section = line.startswith("### 4.2")
            continue
        if line.startswith("## "):
            in_section = False
            continue
        if not in_section or not line.lstrip().startswith("|"):
            continue
        cells = fields(line)
        if not cells or _is_separator(cells):
            continue
        if header is None:
            header = cells
            continue
        record = dict(zip(header, cells))
        # spec:open-problems: в открытом слое остаются OPEN и IN_PROGRESS
        if record.get("Status", "").strip().upper() in {"OPEN", "IN_PROGRESS"}:
            records.append(record)
    return records


DEFAULT_CASH_ROUNDING = Decimal("1.00")
DEFAULT_CASH_SOFT_MAX = Decimal("15.00")
DEFAULT_CASH_MEDIUM_MAX = Decimal("50.00")


def _cash_thresholds(model):
    """Пороги полос spec:cash-confirmation из MODEL; пустой или мусорный ключ - дефолт."""
    model = model or {}

    def pick(key, default):
        raw = (model.get(key) or "").strip()
        if not raw:
            return default
        try:
            return Decimal(raw.replace(",", ".").replace(" ", ""))
        except InvalidOperation:
            return default

    return {
        "rounding": pick("discrepancy_rounding", DEFAULT_CASH_ROUNDING),
        "soft_max": pick("discrepancy_soft_max", DEFAULT_CASH_SOFT_MAX),
        "medium_max": pick("discrepancy_medium_max", DEFAULT_CASH_MEDIUM_MAX),
    }


def ask_cash_check(balance, model=None):
    """Сверка кассы с банком: спросить остаток по банку и сравнить
    с вычисленным. Enter - пропуск. Полосы spec:cash-confirmation по порогам MODEL.
    Мягкое расхождение копится в счетчике
    (D-075 (накопление мягких расхождений)): пересечение soft_max
    за месяц наблюдения - MEDIUM-запись с накопленной суммой, счетчик
    обнуляется. Возвращает (находка, приращение): находка - запись
    слоя D или None; приращение - Decimal с поправкой к счетчику
    (None, если счетчик не трогаем). Печатает результат; файла не
    касается: запись - одним write_atomic у вызывающей команды.
    """
    thresholds = _cash_thresholds(model)
    calc = Decimal(str(balance))
    shown_value = calc.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    shown_calc = f"{shown_value:,.2f}".replace(",", " ")
    print(messages.BANK_CHECK_CONTEXT.format(calc=shown_calc))
    raw = input(messages.BANK_BALANCE_PROMPT).strip()
    if not raw:
        return None, None
    bank = _parse_money(raw)
    if bank is None:
        print(messages.NOT_A_NUMBER.format(raw=raw))
        return None, None
    diff = bank - calc
    shown = diff.copy_abs().quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    if abs(diff) <= thresholds["rounding"]:
        print(
            messages.BANK_ROUNDING.format(diff=shown, rounding=thresholds["rounding"])
        )
        return None, None
    if abs(diff) <= thresholds["soft_max"]:
        total = _soft_counter_state(model) + shown
        if total > thresholds["soft_max"]:
            print(messages.BANK_MISMATCH.format(calc=balance, bank=bank, diff=shown))
            record = _cash_record(balance, bank, shown, "MEDIUM")
            record[
                "Event"
            ] += f"; accumulated={total}; soft_limit={thresholds['soft_max']}"
            return record, _counter_delta(model, Decimal("0.00"))
        print(
            messages.BANK_SOFT.format(
                diff=shown, rounding=thresholds["rounding"], soft=thresholds["soft_max"]
            )
        )
        return None, _counter_delta(model, total)
    print(messages.BANK_MISMATCH.format(calc=balance, bank=bank, diff=shown))
    if abs(diff) <= thresholds["medium_max"]:
        return _cash_record(balance, bank, shown, "MEDIUM"), None
    return _cash_record(balance, bank, shown, "HIGH"), None


def _cash_record(balance, bank, shown, severity):
    """Находка сверки кассы: запись слоя D по spec:cash-confirmation."""
    return {
        "Opened": date.today().isoformat(),
        "Event": f"cash-check; computed={balance}; bank={bank}; difference={shown}",
        "Class": "CASH",
        "Severity": severity,
        "Status": "OPEN",
        "Action": messages.BANK_ACTION,
        "Due": "",
        "Resolution": "",
        "_cash_facts": {
            "current": str(balance),
            "bank": str(bank),
        },
    }


def _soft_counter_state(model):
    """Счетчик мягких расхождений из MODEL: сумма за месяц наблюдения.
    Ключа нет или месяц не совпадает с текущим - сумма нулевая."""
    model = model or {}
    month = (model.get("discrepancy_soft_month") or "").strip()
    raw = (model.get("discrepancy_soft_accumulated") or "").strip()
    total = Decimal("0.00")
    if month == date.today().strftime("%Y-%m") and raw:
        try:
            total = Decimal(raw.replace(",", ".").replace(" ", ""))
        except InvalidOperation:
            total = Decimal("0.00")
    return total


def _counter_delta(model, new_value):
    """Поправка к счетчику, приводящая его к new_value: новое минус текущее."""
    return new_value - _soft_counter_state(model)


def apply_cash_result(lines, d_record, soft_delta, model):
    """Применить результат сверки к строкам исходника одной правкой:
    находка - в слой D, приращение - в счетчик MODEL. Чистая функция;
    вызывающая команда пишет результат одним storage.write_atomic."""
    if d_record is not None:
        lines = add_d_record(lines, d_record, notify=print)
    if soft_delta is not None:
        accumulated = (_soft_counter_state(model) + soft_delta).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )
        lines = source_tables.update_fields(
            lines,
            source_tables.SECTION_PARAMETERS,
            "discrepancy_soft_month",
            {"Value": date.today().strftime("%Y-%m")},
        )
        lines = source_tables.update_fields(
            lines,
            source_tables.SECTION_PARAMETERS,
            "discrepancy_soft_accumulated",
            {"Value": str(accumulated)},
        )
    return lines


def _publish(root):
    """Опубликовать свежие данные после записи (D-073 (публикация после любой пишущей команды))."""
    # Отложенный импорт - разрыв цикла: publication импортирует confirm
    # напрямую и через dashboard. Единственное разрешенное место такого
    # импорта; второй случай требует выноса примитивов, а не обертки.
    import publication

    return publication.publish(root)


def run(root):
    """Дописать CONF-строку за сегодня, затем опубликовать свежие данные."""
    src = root / "data" / SOURCE_NAME
    if not src.exists():
        print(messages.SOURCE_NOT_FOUND)
        return 1

    text = src.read_text(encoding="utf-8")
    lines = text.splitlines()
    rows = journal_rows(lines)
    if not rows:
        print(messages.JOURNAL_EMPTY)
        return 1
    today = date.today()

    balance_rows = [
        {
            "id": fields(r)[0],
            "date": fields(r)[1],
            "balance": fields(r)[9],
            "sign": fields(r)[2],
            "amount": fields(r)[6],
        }
        for r in rows
    ]
    latest = dates.latest_balance_row(balance_rows)
    if latest is None:
        print(messages.JOURNAL_EMPTY)
        return 1
    balance = str(dates.effective_balance(balance_rows))
    last_date = date.fromisoformat(latest["date"])
    if last_date >= today:
        print(messages.NOTHING_TO_CONFIRM)
        return 1

    row_id = f"A-{today:%Y%m%d}-CONF"
    if any(fields(r)[0] == row_id for r in rows):
        print(messages.ALREADY_CONFIRMED.format(row_id=row_id))
        return 1

    journal, _cal, _cred, params, rollforward, _open_d = convert_user.parse_user_data(
        text
    )
    model = convert_user.build_model_json(params, rollforward)

    # сверка кассы с банком (D-055 (сверка кассы с банком)): необязательный контроль
    # арифметики журнала. Enter - пропуск; полосы spec:cash-confirmation - из MODEL.
    # Общая функция: тот же контроль после «записи» (D-055 (сверка кассы с банком)).
    d_record, soft_delta = ask_cash_check(balance, model)
    from_day = (last_date + timedelta(days=1)).isoformat()
    today_s = today.isoformat()
    new_line = (
        f"| {row_id} | {today_s} | + | INFO | balance_confirmation | - | 0.00 "
        f"| | | {balance} | | | "
        f"NO_TRANSACTIONS_FROM={from_day} TO={today_s}; BALANCE_UNCHANGED={today_s} |"
    )

    to_solver = (
        d_record is not None
        and soft_delta is None
        and bool(d_record.get("_cash_facts"))
    )
    lines.insert(lines.index(rows[-1]) + 1, new_line)
    if not to_solver:
        lines = apply_cash_result(lines, d_record, soft_delta, model)
    storage.write_atomic(src, lines)
    print(messages.CONFIRMED_ADDED)
    print(
        messages.CONFIRMED_SUMMARY.format(
            balance=balance,
            from_day=f"{date.fromisoformat(from_day):%d.%m.%Y}",
            today=f"{date.fromisoformat(today_s):%d.%m.%Y}",
        )
    )

    # финальный шаг - общая публикация: конвертация, валидация, свежий прогноз
    code = _publish(root)
    if code == 0 and to_solver:
        import problem_solver

        return problem_solver.resolve_new_finding(
            root, d_record, model=model, source=None
        )
    return code


def read_open_d(root):
    """Открытый слой D из исходника: один разбор файла на краю.
    Основание - D-070 (открытый слой аргументом). Файла нет - пустой вход
    не роняет расчет. Возвращает записи по шапке (open_d_records).
    """
    src = Path(root) / "data" / SOURCE_NAME
    if not src.exists():
        return []
    return open_d_records(src.read_text(encoding="utf-8").splitlines())


def has_open_high(open_d):
    """Есть ли открытая HIGH: Severity HIGH и Status OPEN/IN_PROGRESS
    (spec:open-problems). Принимает записи любого из двух ридеров - конвертерного
    (lowercase) и open_d_records (по шапке). Пустой список - False.
    """
    for item in open_d:
        severity = (item.get("severity") or item.get("Severity") or "").strip()
        status = (item.get("status") or item.get("Status") or "").strip()
        if severity.upper() == "HIGH" and status.upper() in {"OPEN", "IN_PROGRESS"}:
            return True
    return False


def open_high_ids(open_d):
    """Номера открытых HIGH-записей (spec:open-problems) для текста отказа.
    Принимает записи любого из двух ридеров; порядок сохраняется.
    Пустой список - пустой результат.
    """
    ids = []
    for item in open_d:
        severity = (item.get("severity") or item.get("Severity") or "").strip()
        status = (item.get("status") or item.get("Status") or "").strip()
        if severity.upper() != "HIGH":
            continue
        if status.upper() not in {"OPEN", "IN_PROGRESS"}:
            continue
        rid = (item.get("id") or item.get("ID") or "").strip()
        ids.append(rid or "?")
    return ids


def resolve_d_record(lines, rid, status, resolution):
    """Закрыть запись открытого слоя D (spec:open-problems): Status и Resolution
    обновляет писарь, строка остается в файле - история не стирается
    (D-039 (журнал не удаляется)). Ридеры открытого слоя фильтруют
    по статусу, поэтому закрытая запись из него уходит.
    None - запись не найдена среди открытых, статус недопустим или
    основание пустое: отказ до записи.
    """
    if status not in {"RESOLVED", "RISK_ACCEPTED", "NO_ACTION"}:
        return None
    text = (resolution or "").strip()
    if not text or "|" in text:
        return None
    open_ids = {r.get("ID", "").strip() for r in open_d_records(lines)}
    if rid not in open_ids:
        return None
    try:
        return source_tables.update_record(
            lines,
            source_tables.SECTION_OPEN_LAYER,
            rid,
            {"Status": status, "Resolution": text},
        )
    except source_tables.RecordNotFoundError:
        return None


def run_problems(root):
    """Проблемы: закрыть открытую запись слоя D через меню (spec:open-problems).
    Отказ HG-03 и страж полноты месяца требуют закрыть запись - путь
    обязан существовать в интерфейсе (D-005 (user_data.md правит CLI)).
    Основание обязательно: закрытие без объяснения стирает смысл слоя.
    """
    src = Path(root) / "data" / SOURCE_NAME
    if not src.exists():
        print(messages.SOURCE_NOT_FOUND)
        return 1
    lines = src.read_text(encoding="utf-8").splitlines()
    records = open_d_records(lines)
    if not records:
        print(messages.PROBLEMS_EMPTY)
        return 0
    options = tuple(
        (
            (str(i),),
            messages.PROBLEM_LINE.format(
                id=r.get("ID", ""),
                opened=r.get("Opened", ""),
                severity=r.get("Severity", ""),
                event=r.get("Event", ""),
            ),
            r.get("ID", ""),
        )
        for i, r in enumerate(records, start=1)
    )
    rid = cli.choose(options, exit_label=messages.MENU_BACK)
    if rid is None:
        return 1
    print(messages.PROBLEM_OUTCOME_TITLE.format(id=rid))
    status = cli.choose(
        (
            (("решена", "решено"), messages.PROBLEM_RESOLVED, "RESOLVED"),
            (("риск", "принят"), messages.PROBLEM_RISK_ACCEPTED, "RISK_ACCEPTED"),
            (("не требуется", "без действий"), messages.PROBLEM_NO_ACTION, "NO_ACTION"),
        ),
        exit_label=messages.MENU_BACK,
    )
    if status is None:
        return 1
    resolution = input(messages.PROBLEM_RESOLUTION_PROMPT).strip()
    if not resolution or "|" in resolution:
        print(messages.PROBLEM_RESOLUTION_EMPTY)
        return 1
    updated = resolve_d_record(lines, rid, status, resolution)
    if updated is None:
        print(messages.PROBLEM_NOT_FOUND.format(rid=rid))
        return 1
    storage.write_atomic(src, updated)
    print(messages.PROBLEM_CLOSED.format(id=rid, status=status))
    return _publish(root)
