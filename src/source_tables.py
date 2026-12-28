"""Единый писарь таблиц MODEL: канонические подблоки и шапки.

Модуль - единственное место записи в таблицы MODEL. Ридеры продолжают
работать по фактической шапке; писарь проверяет ее перед изменением.
"""

import messages

SECTION_PARAMETERS = "### 4.1"
SECTION_OPEN_LAYER = "### 4.2"
SECTION_DECISIONS = "### 4.3"
SECTION_ROLLFORWARD = "### 4.4"
SECTION_PAYOFF_CONFIRMATIONS = "### 4.5"

MODEL_BLOCK = "## 4"

# Канонические имена подблоков. Источник: tests/fixtures/sandbox_user_data.md
# (спека markdown-имен не задает). Чтение терпит форму без точки после
# номера; создание пишет каноническую точечную форму.
CANONICAL_HEADINGS = {
    SECTION_PARAMETERS: "### 4.1. Параметры",
    SECTION_OPEN_LAYER: "### 4.2. Слой D - открытые проблемы",
    SECTION_DECISIONS: "### 4.3. Решения модели",
    SECTION_ROLLFORWARD: "### 4.4. DebtRollForward",
    SECTION_PAYOFF_CONFIRMATIONS: "### 4.5. Per-loan payoff confirmations",
}
# Автонумерация записей слоя D и решений модели: префикс + следующий
# номер по числовому сравнению суффиксов. Идентичность выдает писарь.
ID_PREFIXES = {
    SECTION_OPEN_LAYER: "D-",
    SECTION_DECISIONS: "DD-",
}
CANONICAL_ORDER = (
    SECTION_PARAMETERS,
    SECTION_OPEN_LAYER,
    SECTION_DECISIONS,
    SECTION_ROLLFORWARD,
    SECTION_PAYOFF_CONFIRMATIONS,
)

CANONICAL_COLUMNS = {
    SECTION_PARAMETERS: ["Parameter", "Value"],
    SECTION_OPEN_LAYER: [
        "ID",
        "Opened",
        "Event",
        "Class",
        "Severity",
        "Status",
        "Action",
        "Due",
        "Resolution",
    ],
    SECTION_DECISIONS: ["ID", "Area", "Decision", "Effect"],
    SECTION_ROLLFORWARD: ["Field", "Value"],
    SECTION_PAYOFF_CONFIRMATIONS: [
        "LoanNo",
        "PayoffAmount",
        "EffectiveDate",
        "ConfirmedAt",
        "Source",
        "Status",
    ],
}

# Белый список ключей MODEL, которые разрешено писать. Собран инвентаризацией:
# все точки записи user_data.md MODEL 4.1, 4.4 + MODEL_REQUIRED_KEYS + карта конвертера
# (convert_user.PARAM_MAP). Конвертер пропускает немапленные ключи как есть,
# поэтому этот список - единственный фильтр мусорных полей MODEL.
KNOWN_MODEL_KEYS = {
    SECTION_PARAMETERS: (
        "Currency",
        "balance_scope",
        "DebtFreshness",
        "DebtAsOfDate",
        "DebtAggregateNextPaymentDate",
        "DebtAggregateMonthlyPayment",
        "PIL_CRITICAL",
        "PIL_SAFE",
        "SURVIVAL_FLOOR",
        "ARITHMETIC_RESIDUAL_TOLERANCE",
        "DataAsOfDate",
        "L_norm",
        "L_norm_food",
        "L_norm_household",
        "L_norm_health",
        "L_norm_care",
        "LnormCompletedFullMonths",
        "discrepancy_rounding",
        "discrepancy_soft_max",
        "discrepancy_medium_max",
        "rare_service_categories",
        "prepay_day",
        "min_meaningful_prepay",
        "min_cash_required",
        # D-075 (накопление мягких расхождений): счетчик сверки кассы.
        "discrepancy_soft_month",
        "discrepancy_soft_accumulated",
    ),
    SECTION_ROLLFORWARD: (
        "DebtPreviousBalance",
        "DebtPreviousBalanceBasis",
        "DebtPreviousBalanceDate",
        "DebtLastPaymentAmount",
        "DebtLastPaymentDate",
        "DebtEstimatedInterest",
        "DebtFeesCapitalized",
        "DebtNewDraws",
        "DebtBankTotalBalance",
        "DebtBankTotalBalanceDate",
        "DebtRollForwardResult",
    ),
}


class ModelTableError(Exception):
    """Базовая ошибка писаря таблиц MODEL."""


class SectionNotFoundError(ModelTableError):
    """Целевой подблок не найден."""


class HeaderMismatchError(ModelTableError):
    """Шапка непригодна: дубль или нет обязательной колонки."""


class DuplicateIdError(ModelTableError):
    """Идентификатор не уникален: дубль ключа или номера в подблоке."""


def _heading_matches(line, section):
    """True, если строка - заголовок именно section, а не ### 4.10."""
    stripped = line.strip()
    if not stripped.startswith(section):
        return False
    tail = stripped[len(section) :]
    return not tail or tail[0] in " ."


def _is_section_boundary(line):
    """True, если строка начинает новый блок уровня от # до ###."""
    stripped = line.lstrip()
    return (
        stripped.startswith("# ")
        or stripped.startswith("## ")
        or stripped.startswith("### ")
    )


def _section_bounds(lines, section):
    """Найти [start, end) строк подблока; None, если подблока нет."""
    start = None
    for i, line in enumerate(lines):
        if _heading_matches(line, section):
            start = i
            break
    if start is None:
        return None

    end = len(lines)
    for i in range(start + 1, len(lines)):
        if _is_section_boundary(lines[i]):
            end = i
            break
    return start, end


def update_fields(lines, section, key, changes):
    """Заменить ячейки строки с ключом key или дописать строку в конец таблицы.

    Ключ - значение первой колонки канонической шапки. Отсутствующий ключ
    дописывается канонической строкой; входной список не меняется.
    """
    lines, start, end, _created = _resolve(lines, section, OP_UPDATE)
    columns = CANONICAL_COLUMNS[section]
    key_column = columns[0]
    if key_column in changes:
        raise KeyRenameError(
            f"{section}: колонка '{key_column}' задает идентичность строки и неизменяема"
        )
    for column in changes:
        if column not in columns:
            raise ColumnNotFoundError(f"{section}: неизвестная колонка '{column}'")
    known_keys = KNOWN_MODEL_KEYS.get(section, ())
    if key not in known_keys:
        raise UnknownKeyError(f"{section}: неизвестный ключ '{key}'")

    matches = []
    for i in range(start + 1, end):
        cells = [cell.strip() for cell in lines[i].split("|")]
        if len(cells) > 2 and cells[1] == key:
            matches.append(i)
    if len(matches) > 1:
        numbers = ", ".join(str(i + 1) for i in matches)
        raise DuplicateIdError(
            f"{section}: ключ '{key}' встречается в строках {numbers}"
        )
    target = matches[0] if matches else None

    new_lines = list(lines)
    if target is None:
        row = [""] * len(columns)
        row[0] = key
        for column, value in changes.items():
            row[columns.index(column)] = value
        insert_at = end
        for i in range(end - 1, start, -1):
            if lines[i].strip().startswith("|"):
                insert_at = i + 1
                break
        new_lines.insert(insert_at, "| " + " | ".join(row) + " |")
        return new_lines

    cells = [cell.strip() for cell in new_lines[target].split("|")]
    row = cells[1:-1]
    for column, value in changes.items():
        row[columns.index(column)] = value
    new_lines[target] = "| " + " | ".join(row) + " |"
    return new_lines


def update_record(lines, section, key, changes):
    """Точечно заменить ячейки существующей записи таблицы MODEL.

    Ключ - значение первой колонки канонической шапки. Отсутствующая
    запись - отказ до записи: операция не создает строки. Входной список
    не меняется; нетронутые строки сохраняются байт-в-байт.
    """
    new_lines, start, end, _created = _resolve(lines, section, OP_UPDATE)
    new_lines = list(new_lines)
    columns = CANONICAL_COLUMNS[section]
    key_column = columns[0]
    if key_column in changes:
        raise KeyRenameError(
            f"{section}: колонка '{key_column}' задает идентичность строки и неизменяема"
        )
    for column in changes:
        if column not in columns:
            raise ColumnNotFoundError(f"{section}: неизвестная колонка '{column}'")

    matches = []
    for i in range(start + 1, end):
        cells = [cell.strip() for cell in new_lines[i].split("|")]
        if len(cells) > 2 and cells[1] == key:
            matches.append(i)
    if not matches:
        raise RecordNotFoundError(f"{section}: запись '{key}' не найдена")
    if len(matches) > 1:
        numbers = ", ".join(str(i + 1) for i in matches)
        raise DuplicateIdError(
            f"{section}: ключ '{key}' встречается в строках {numbers}"
        )

    target = matches[0]
    cells = [cell.strip() for cell in new_lines[target].split("|")]
    row = cells[1:-1]
    for column, value in changes.items():
        row[columns.index(column)] = value
    new_lines[target] = "| " + " | ".join(row) + " |"
    return new_lines


class KeyRenameError(ModelTableError):
    """Ключевая колонка неизменяема: переименование строки запрещено."""


class UnknownKeyError(ModelTableError):
    """Ключ вне белого списка KNOWN_MODEL_KEYS: запись запрещена."""


class ColumnNotFoundError(ModelTableError):
    """Колонка вне канонической шапки подблока."""


class RecordNotFoundError(ModelTableError):
    """Запись с ключом не найдена: точечное обновление не создает строки."""


OP_UPDATE = "update"
OP_REPLACE = "replace"

OP_APPEND = "append"

# Политика создания - D-074 (создание подблоков MODEL): одна запись.
# Создаются только таблицы, содержимое которых порождает программа:
# append - user_data.md MODEL 4.2 и user_data.md MODEL 4.3, replace - user_data.md MODEL 4.5. update не создает никогда;
# user_data.md MODEL 4.1, 4.4 не создаются никогда: их содержимое писарю не принадлежит.
ALLOW_CREATE = {
    (SECTION_OPEN_LAYER, OP_APPEND),
    (SECTION_DECISIONS, OP_APPEND),
    (SECTION_PAYOFF_CONFIRMATIONS, OP_REPLACE),
}


def _model_bounds(lines):
    """Найти [start, end) блока '## 4'; None, если блока нет.

    Блок закрывают заголовок уровня #/## и маркер '=== END USER DATA ===':
    создание подблока не должно уходить за маркер конца данных.
    """
    start = None
    for i, line in enumerate(lines):
        if _heading_matches(line, MODEL_BLOCK):
            start = i
            break
    if start is None:
        return None
    end = len(lines)
    for i in range(start + 1, len(lines)):
        stripped = lines[i].lstrip()
        if (
            stripped.startswith("# ")
            or stripped.startswith("## ")
            or stripped.startswith("=== END")
        ):
            end = i
            break
    return start, end


def _creation_index(lines, model, section):
    """Индекс вставки подблока: перед первым подблоком с большим номером 4.1-4.5."""
    target = CANONICAL_ORDER.index(section)
    for i in range(model[0] + 1, model[1]):
        for other in CANONICAL_ORDER[target + 1 :]:
            if _heading_matches(lines[i], other):
                return i
    return model[1]


def _create_section(lines, section, model):
    """Создать пустой канонический подблок: заголовок, шапка, разделитель."""
    columns = CANONICAL_COLUMNS[section]
    insert_at = _creation_index(lines, model, section)
    prefix = [""] if insert_at > 0 and lines[insert_at - 1].strip() else []
    block = prefix + [
        CANONICAL_HEADINGS[section],
        "",
        "| " + " | ".join(columns) + " |",
        "| " + " | ".join(["---"] * len(columns)) + " |",
        "",
    ]
    new_lines = lines[:insert_at] + block + lines[insert_at:]
    return new_lines, insert_at + len(prefix), insert_at + len(block)


def _resolve(lines, section, op):
    """Гарантировать каноническую таблицу; вернуть (lines, start, end, created).

    Три состояния подблока: заголовка нет, заголовок без таблицы, таблица
    на месте. Полный канон при создании пишет только _create_section и
    только для пары (section, op) из ALLOW_CREATE. Отсутствие '## 4' -
    отказ для любой операции. Шапка обязана совпасть с каноном.
    """
    model = _model_bounds(lines)
    if model is None:
        raise SectionNotFoundError(f"{section}: блок '## 4' не найден")
    bounds = _section_bounds(lines, section)
    if bounds is not None and not model[0] < bounds[0] < model[1]:
        bounds = None
    if bounds is None:
        if (section, op) not in ALLOW_CREATE:
            raise SectionNotFoundError(section)
        created_lines, start, end = _create_section(lines, section, model)
        return created_lines, start, end, True
    start, end = bounds
    columns = CANONICAL_COLUMNS[section]
    header = None
    for i in range(start + 1, end):
        if lines[i].strip().startswith("|"):
            header = [cell.strip() for cell in lines[i].split("|")][1:-1]
            break
    if header != columns:
        raise HeaderMismatchError(f"{section}: шапка не совпала с каноном {columns}")
    return lines, start, end, False


def replace_records(lines, section, records, notify=None):
    """Заменить все строки данных таблицы MODEL на records.

    records - список словарей по каноническим колонкам. Дубль ключа в пачке
    и запись без ключевой колонки - отказ до любой записи. Нетронутые
    строки сохраняются байт-в-байт; входной список не меняется.
    """
    columns = CANONICAL_COLUMNS[section]
    key_column = columns[0]
    seen = set()
    for record in records:
        if key_column not in record:
            raise ColumnNotFoundError(
                f"{section}: в записи нет ключевой колонки '{key_column}'"
            )
        key = record[key_column]
        if key in seen:
            raise DuplicateIdError(
                f"{section}: ключ '{key}' встречается в пачке дважды"
            )
        seen.add(key)

    new_lines, start, end, created = _resolve(lines, section, OP_REPLACE)
    header_at = None
    for i in range(start + 1, end):
        if new_lines[i].strip().startswith("|"):
            header_at = i
            break
    data_start = header_at + 2  # шапку и разделитель гарантирует _resolve
    data_end = data_start
    while data_end < end and new_lines[data_end].strip().startswith("|"):
        data_end += 1
    rows = [
        "| " + " | ".join(record.get(column, "") for column in columns) + " |"
        for record in records
    ]
    result = new_lines[:data_start] + rows + new_lines[data_end:]
    if created and notify is not None:
        notify(
            messages.MODEL_SECTION_CREATED.format(heading=CANONICAL_HEADINGS[section])
        )
    return result


def append_record(lines, section, record, notify=None):
    """Дописать запись в таблицу MODEL; идентичность выдает писарь.

    record - словарь по каноническим колонкам; содержимое колонки ID в
    record игнорируется, номер присваивается по числовому максимуму
    существующих. Отсутствие user_data.md MODEL 4.2, 4.3 - каноническое создание по
    ALLOW_CREATE; создание объявляется через notify один раз, повторная
    запись в существующий подблок молчит. Входной список не меняется;
    нетронутые строки сохраняются байт-в-байт.
    """
    new_lines, start, end, created = _resolve(lines, section, OP_APPEND)
    columns = CANONICAL_COLUMNS[section]
    prefix = ID_PREFIXES[section]
    header_at = None
    for i in range(start + 1, end):
        if new_lines[i].strip().startswith("|"):
            header_at = i
            break
    data_start = header_at + 2  # шапку и разделитель гарантирует _resolve
    data_end = data_start
    max_id = 0
    while data_end < end and new_lines[data_end].strip().startswith("|"):
        cells = [cell.strip() for cell in new_lines[data_end].split("|")]
        first = cells[1] if len(cells) > 1 else ""
        if first.startswith(prefix):
            try:
                max_id = max(max_id, int(first[len(prefix) :]))
            except ValueError:
                pass
        data_end += 1
    new_id = f"{prefix}{max_id + 1:03d}"
    row = [record.get(column, "") for column in columns]
    row[0] = new_id
    result = (
        new_lines[:data_end] + ["| " + " | ".join(row) + " |"] + new_lines[data_end:]
    )
    if created and notify is not None:
        notify(
            messages.MODEL_SECTION_CREATED.format(heading=CANONICAL_HEADINGS[section])
        )
    return result
