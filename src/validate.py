from __future__ import annotations

import csv
import json
import sys
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path

from dates import data_as_of_date as dates_data_as_of

import messages
import schema

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "data"

JOURNAL_FILE = DATA_DIR / "journal.csv"
CALENDAR_FILE = DATA_DIR / "calendar.csv"
CREDITS_FILE = DATA_DIR / "credits.csv"
MODEL_FILE = DATA_DIR / "model.json"
POLICY_FILE = DATA_DIR / "policy.json"

ALLOWED_JOURNAL_TYPES = {
    "INCOME",
    "ESSENT",
    "DEBT",
    "REG",
    "STOCK",
    "RARE",
    "ONEOFF",
    "INFO",
    "RECLASS",
    "RECON",
    "BUDGET",
}

ALLOWED_CALENDAR_TYPES = {
    "INCOME",
    "ESSENT",
    "DEBT",
    "ONEOFF",
    "REG",
    "STOCK",
    "RARE",
}

ALLOWED_LIFECYCLES = {
    "CONFIRMED",
    "PLANNED",
    "TENTATIVE",
    "CANCELLED",
    "CONSUMED",
}

ALLOWED_DEBT_FRESHNESS = {
    "FRESH",
    "STALE",
    "NOT_APPLICABLE",
}

PLACEHOLDER_VALUES = schema.PLACEHOLDER_VALUES

JOURNAL_COLUMNS = schema.JOURNAL_COLUMNS

CALENDAR_COLUMNS = schema.CALENDAR_COLUMNS

CREDITS_COLUMNS = schema.CREDITS_COLUMNS

MODEL_REQUIRED_KEYS = [
    "currency",
    "data_as_of_date",
    "balance_scope",
    "debt_freshness",
    "debt_as_of_date",
    "debt_bank_total_balance",
    "debt_aggregate_monthly_payment",
    "debt_aggregate_next_payment_date",
    "pil_critical",
    "pil_safe",
    "survival_floor",
    "arithmetic_residual_tolerance",
    "discrepancy_rounding",
    "discrepancy_soft_max",
    "discrepancy_medium_max",
    "rare_service_categories",
    "l_norm",
    "l_norm_food",
    "l_norm_household",
    "l_norm_health",
    "l_norm_care",
]

ERRORS: list[str] = []
WARNINGS: list[str] = []

# spec:provisional-periods: метка оценочной записи (D-065 (provisional входит в L_fact)). Тег, не логика - дублирование
# с consumption намеренное: валидатор и расчет - независимые стражи.
PROVISIONAL_TAG = "[provisional-period]"
INFO: list[str] = []


def error(message: str) -> None:
    ERRORS.append(message)


def warning(message: str) -> None:
    WARNINGS.append(message)


def info(message: str) -> None:
    INFO.append(message)


def check_unicode_minus(path: Path, name: str) -> None:
    if not path.exists():
        return

    text = path.read_text(encoding="utf-8")
    if schema.UNICODE_MINUS in text:
        error(f"{name}: найден юникод-минус U+2212. Замени его на обычный дефис '-'")


def read_csv(
    path: Path, required_columns: list[str], name: str
) -> list[dict[str, str]]:
    if not path.exists():
        error(f"{name}: файл не найден: {path}")
        return []

    with path.open("r", newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)

        if reader.fieldnames is None:
            error(f"{name}: пустой файл или нет заголовков")
            return []

        missing = [col for col in required_columns if col not in reader.fieldnames]
        if missing:
            error(f"{name}: отсутствуют колонки: {', '.join(missing)}")
            return []

        rows = []
        for line_number, row in enumerate(reader, start=2):
            row["__line"] = line_number
            rows.append(row)

        return rows


def load_policy() -> dict:
    if not POLICY_FILE.exists():
        return {}

    try:
        data = json.loads(POLICY_FILE.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        error(f"POLICY: некорректный JSON: {exc}")
        return {}

    if not isinstance(data, dict):
        error("POLICY: верхний уровень JSON должен быть объектом")
        return {}

    return data


def load_model() -> dict:
    if not MODEL_FILE.exists():
        error(f"MODEL: файл не найден: {MODEL_FILE}")
        return {}

    try:
        data = json.loads(MODEL_FILE.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        error(f"MODEL: некорректный JSON: {exc}")
        return {}

    if not isinstance(data, dict):
        error("MODEL: верхний уровень JSON должен быть объектом")
        return {}

    return data


def parse_decimal(value, field: str, context: str, optional: bool = False):
    s = str(value).strip() if value is not None else ""

    if not s:
        if optional:
            return None
        error(f"{context}: пустое поле '{field}'")
        return None

    try:
        return Decimal(s)
    except InvalidOperation:
        error(f"{context}: не число в поле '{field}': {s!r}")
        return None


def parse_date(value, field: str, context: str, optional: bool = False):
    s = str(value).strip() if value is not None else ""

    if not s:
        if optional:
            return None
        error(f"{context}: пустое поле '{field}'")
        return None

    try:
        return date.fromisoformat(s)
    except ValueError:
        error(f"{context}: не дата в поле '{field}': {s!r}")
        return None


def dec_from_model(model: dict, key: str, default):
    try:
        return Decimal(str(model.get(key, default)))
    except InvalidOperation:
        error(f"MODEL: не число в ключе '{key}'")
        return Decimal(str(default))


def validate_model(model: dict) -> None:
    if not model:
        return

    for key in MODEL_REQUIRED_KEYS:
        if key not in model:
            error(f"MODEL: отсутствует ключ '{key}'")

    # R-DEF-03: пустой data_as_of_date = авто-режим -
    # дату среза выводит dates.data_as_of_date() из последнего баланса журнала
    data_as_of = parse_date(
        model.get("data_as_of_date"),
        "data_as_of_date",
        "MODEL",
        optional=True,
    )

    if data_as_of is not None:
        forecast_start = data_as_of + timedelta(days=1)
        info(f"DataAsOfDate: {data_as_of.isoformat()}")
        info(f"ForecastStartDay: {forecast_start.isoformat()}")

    balance_scope = str(model.get("balance_scope", "")).strip().upper()
    if balance_scope == "UNKNOWN":
        error("MODEL: balance_scope = UNKNOWN. Официальный прогноз невозможен.")

    debt_freshness = str(model.get("debt_freshness", "")).strip().upper()
    if debt_freshness not in ALLOWED_DEBT_FRESHNESS:
        error(f"MODEL: недопустимое debt_freshness: {debt_freshness}")
    elif debt_freshness == "STALE":
        warning(messages.VAL_WARN_STALE_DEBT)

    parse_date(model.get("debt_as_of_date"), "debt_as_of_date", "MODEL")


def correction_errors(rows: list[dict[str, str]], ids: set[str]) -> list[str]:
    """Проверки исправлений spec:error-corrections (чистая функция, spec:scn-correction-reverse-new-net-and-ref, spec:scn-reclass-by-id-keeps-bank-moves-category, spec:scn-reclass-cat-a-to-b-zero-amount-balance).

    R-JOURNAL-03: Ref обязателен при отмене ошибки или RECLASS и должен
    указывать на существующую строку журнала. RECLASS: Sign пустой,
    Amount = 0, Balance пустой (не меняет остаток), EffCategory обязателен.
    Любая корректировка по Ref не фиксирует Balance (пустой, D-019 (всегда с пустым Balance)).
    Возвращает список сообщений об ошибках - без печати и глобалок.
    """
    problems = []

    for row in rows:
        rid = str(row.get("id") or "").strip()
        typ = str(row.get("type") or "").strip().upper()
        sign = str(row.get("sign") or "").strip()
        ref = str(row.get("ref") or "").strip()
        eff = str(row.get("eff_category") or "").strip()
        balance_raw = str(row.get("balance") or "").strip()

        amount_raw = str(row.get("amount") or "").strip()
        try:
            amount = Decimal(amount_raw) if amount_raw else None
        except InvalidOperation:
            amount = None  # нечисловой amount ловит parse_decimal раньше

        if typ == "RECLASS":
            if sign:
                problems.append(
                    f"JOURNAL {rid}: RECLASS - Sign должен быть пустым"  # spec:reclass-rules
                )
            if amount is not None and amount != 0:
                problems.append(
                    f"JOURNAL {rid}: RECLASS - Amount должен быть 0.00"  # spec:scn-reclass-cat-a-to-b-zero-amount-balance
                )
            if balance_raw:
                problems.append(
                    f"JOURNAL {rid}: RECLASS - Balance должен быть пустым "
                    f"(RECLASS не меняет остаток)"  # spec:scn-reclass-cat-a-to-b-zero-amount-balance
                )
            if not eff:
                problems.append(
                    f"JOURNAL {rid}: RECLASS - обязателен EffCategory"  # spec:reclass-rules
                )
            if not ref:
                problems.append(
                    f"JOURNAL {rid}: RECLASS - обязателен Ref на исходную "
                    f"строку (R-JOURNAL-03)"
                )

        # R-JOURNAL-03: '+' у REG/STOCK/RARE/ESSENT/DEBT - отмена ошибки,
        # ссылка обязательна. ONEOFF допускает '+' без Ref как внешний
        # непотребительский приход (реконсиляция, конвертация бонусов);
        # ссылку календаря на такой приход ловит payment_link_errors.
        if (
            sign == "+"
            and typ in {"REG", "STOCK", "RARE", "ESSENT", "DEBT"}
            and not ref
        ):
            problems.append(
                f"JOURNAL {rid}: '+' у {typ} требует Ref на исходную строку "
                f"(R-JOURNAL-03); внешний возврат средств вносится типом INCOME"
            )

        if ref:
            if ref not in ids:
                problems.append(
                    f"JOURNAL {rid}: Ref={ref} не найден в JOURNAL (R-JOURNAL-03)"
                )
            elif balance_raw:
                problems.append(
                    f"JOURNAL {rid}: корректировка по Ref не должна "
                    f"фиксировать Balance - пустой (D-019 (всегда с пустым Balance))"  # spec:correction-ref-rules
                )

    # Денежный Ref: цель выше в журнале того же типа, полное сторно или замена,
    # не больше одного сторно и одной замены на цель. Сет типов продублирован
    # намеренно: валидатор остается независимым стражем расчета.
    by_id = {}
    pos_by_id = {}
    for pos, item in enumerate(rows):
        item_id = str(item.get("id") or "").strip()
        if item_id and item_id not in by_id:
            by_id[item_id] = item
            pos_by_id[item_id] = pos
    money_types = {"INCOME", "ESSENT", "DEBT", "REG", "STOCK", "RARE", "ONEOFF"}
    reversals = {}
    replacements = {}
    for pos, row in enumerate(rows):
        typ = str(row.get("type") or "").strip().upper()
        rid = str(row.get("id") or "").strip()
        ref = str(row.get("ref") or "").strip()
        if not ref or ref not in by_id or typ == "RECLASS":
            continue
        if typ not in money_types:
            problems.append(
                f"JOURNAL {rid}: Ref допустим только у денежной операции или RECLASS"
            )
            continue
        target = by_id[ref]
        ttyp = str(target.get("type") or "").strip().upper()
        tsign = str(target.get("sign") or "").strip()
        sign = str(row.get("sign") or "").strip()
        if (
            pos_by_id[ref] >= pos
            or ttyp not in money_types
            or typ != ttyp
            or tsign not in ("+", "-")
        ):
            problems.append(
                f"JOURNAL {rid}: некорректная цель Ref={ref} (тип, знак или порядок строк)"
            )
            continue
        try:
            amount = Decimal(str(row.get("amount") or "").strip())
            tamount = Decimal(str(target.get("amount") or "").strip())
        except InvalidOperation:
            continue
        if not amount.is_finite() or not tamount.is_finite():
            continue
        target_ref = str(target.get("ref") or "").strip()
        if target_ref and target_ref in by_id:
            parent_sign = str(by_id[target_ref].get("sign") or "").strip()
            if tsign != parent_sign:
                problems.append(
                    f"JOURNAL {rid}: Ref={ref} указывает на строку сторно "
                    f"(R-JOURNAL-03)"
                )
                continue
        if sign == tsign:
            replacements.setdefault(ref, []).append(rid)
        elif amount == tamount:
            reversals.setdefault(ref, []).append(rid)
        else:
            problems.append(
                f"JOURNAL {rid}: сторно по Ref={ref} должно полностью повторять Amount цели"
            )

    for ref in set(reversals) | set(replacements):
        rev_count = len(reversals.get(ref, []))
        rep_count = len(replacements.get(ref, []))
        if rev_count > 1 or rep_count > 1:
            problems.append(
                f"JOURNAL: ветвление цепочки на Ref={ref} "
                f"(сторно {rev_count}, замен {rep_count})"
            )

    return problems


CALENDAR_FACT_TYPES = {"INCOME", "ESSENT", "DEBT", "ONEOFF"}


def calendar_fact_conflicts(
    calendar_rows: list[dict[str, str]], journal_rows: list[dict[str, str]]
) -> list[str]:
    """VAL-CAL-04 / INV-CAL-03: факт в JOURNAL исполнил событие, которое
    в CALENDAR все еще PLANNED/CONFIRMED - конфликт (двойной учет, spec:calendar-plans).

    Совпадение - по дате, типу и сумме (по модулю): план '10.01 оплатить
    500 ONEOFF' исполнен фактом '10.01 −500 ONEOFF'. Возвращает список
    сообщений об ошибках - без печати и глобалок (D-008 (чистые функции)).
    """
    planned: dict[tuple[str, str], list[tuple[Decimal, str, dict]]] = {}

    for row in calendar_rows:
        lifecycle = str(row.get("lifecycle") or "").strip().upper()
        if lifecycle not in {"PLANNED", "CONFIRMED"}:
            continue

        typ = str(row.get("type") or "").strip().upper()
        if typ not in CALENDAR_FACT_TYPES:
            continue

        dt = str(row.get("date") or "").strip()
        amount_raw = str(row.get("amount") or "").strip()

        try:
            amount = Decimal(amount_raw)
        except InvalidOperation:
            continue  # нечисловую сумму ловит parse_decimal раньше

        planned.setdefault((dt, typ), []).append((amount, lifecycle, row))

    problems = []

    for row in journal_rows:
        typ = str(row.get("type") or "").strip().upper()
        if typ not in CALENDAR_FACT_TYPES:
            continue

        rid = str(row.get("id") or "").strip()
        dt = str(row.get("date") or "").strip()
        amount_raw = str(row.get("amount") or "").strip()

        try:
            amount = abs(Decimal(amount_raw))
        except InvalidOperation:
            continue

        for cal_amount, cal_lifecycle, cal_row in planned.get((dt, typ), []):
            if cal_amount == amount:
                event = str(cal_row.get("event") or "").strip()
                problems.append(
                    messages.VAL_ERR_DOUBLE_ACCOUNTING.format(event=event, rid=rid)
                )

    return problems


def overdue_calendar_warnings(
    calendar_rows: list[dict[str, str]], data_as_of: date
) -> list[str]:
    """D-020 (просроченные планы): PLANNED/CONFIRMED с датой ≤ DataAsOfDate в прогноз не попадают
    (R-DATE-01) и не имеют права молча исчезать: их обязаны закрыть
    'исполнено' / 'отмени' / явной правкой даты (молча не сдвигаем, VAL-CAL-07).
    """
    problems = []

    for row in calendar_rows:
        lifecycle = str(row.get("lifecycle") or "").strip().upper()
        if lifecycle not in {"PLANNED", "CONFIRMED"}:
            continue

        dt_raw = str(row.get("date") or "").strip()
        try:
            dt = date.fromisoformat(dt_raw)
        except ValueError:
            continue  # не-дату ловит parse_date раньше

        if dt <= data_as_of:
            event = str(row.get("event") or "").strip()
            typ = str(row.get("type") or "").strip().upper()
            mandatory = " Это обязательный платеж." if typ in {"ESSENT", "DEBT"} else ""
            problems.append(
                messages.VAL_WARN_OVERDUE_PLAN.format(
                    event=event,
                    date=dt.strftime("%d.%m.%Y"),
                    mandatory=mandatory,
                )
            )

    return problems


def _is_budget_month_key(raw):
    """Проверка ключа месяца YYYY-MM с существующим номером месяца."""
    parts = raw.split("-")
    if len(parts) != 2 or len(parts[0]) != 4 or len(parts[1]) != 2:
        return False
    if not all(part.isdigit() for part in parts):
        return False
    try:
        date(int(parts[0]), int(parts[1]), 1)
    except ValueError:
        return False
    return True


def validate_journal(rows: list[dict[str, str]], model: dict) -> set[str]:
    ids: set[str] = set()
    budget_months: set[str] = set()

    if not rows:
        return ids

    # 1. Уникальность ID
    for row in rows:
        rid = str(row.get("id") or "").strip()
        line = row.get("__line")

        if not rid:
            error(f"JOURNAL line {line}: пустой id")
        elif rid in ids:
            error(f"JOURNAL: не уникальный id {rid}")
        else:
            ids.add(rid)

    # 2. Исправления spec:error-corrections (R-JOURNAL-03): RECLASS и корректировки по Ref
    for problem in correction_errors(rows, ids):
        error(problem)

    # 3. Поля и подготовка для балансовой цепочки
    try:
        as_of_limit = dates_data_as_of(model, rows)
    except (KeyError, TypeError, ValueError):
        as_of_limit = None

    prepared = []

    for row in rows:
        rid = str(row.get("id") or "").strip()
        line = row.get("__line")
        context = f"JOURNAL line {line} {rid}".strip()

        typ = str(row.get("type") or "").strip().upper()
        sign = str(row.get("sign") or "").strip()
        eff_category = str(row.get("eff_category") or "").strip()
        category = str(row.get("category") or "").strip()
        period = str(row.get("period") or "").strip()

        day = parse_date(row.get("date"), "date", context)
        if (
            day is not None
            and as_of_limit is not None
            and day > as_of_limit
            and typ not in {"RECLASS", "BUDGET"}
        ):
            error(
                f"{context}: Date {day.isoformat()} позже DataAsOfDate "
                f"{as_of_limit.isoformat()} без подтверждения Balance (VAL-DATE-05)"
            )
        amount = parse_decimal(row.get("amount"), "amount", context)
        balance = parse_decimal(row.get("balance"), "balance", context, optional=True)

        if typ not in ALLOWED_JOURNAL_TYPES:
            error(f"{context}: недопустимый type: {typ}")

        if sign not in {"+", "-"} and typ not in {"RECLASS", "BUDGET"}:
            error(f"{context}: sign должен быть '+' или '-' (у RECLASS - пустой)")

        if amount is not None:
            if typ in {"INFO", "RECLASS", "RECON"}:
                if amount < 0:
                    error(f"{context}: amount для {typ} не должен быть отрицательным")
            elif typ != "BUDGET" and amount <= 0:
                error(f"{context}: amount должен быть больше 0")

        if typ == "INFO":
            if amount is not None and amount != 0:
                error(f"{context}: INFO: Amount должен быть 0.00")
            if category == "balance_confirmation":
                if balance is None:
                    error(f"{context}: INFO balance_confirmation: Balance обязателен")
            else:
                cashback_raw = str(row.get("cashback") or "").strip()
                try:
                    cashback_value = Decimal(cashback_raw) if cashback_raw else None
                except InvalidOperation:
                    cashback_value = None
                if (
                    cashback_value is None
                    or not cashback_value.is_finite()
                    or cashback_value < 0
                ):
                    error(
                        f"{context}: INFO: Cashback должен быть конечным неотрицательным числом"
                    )

        if typ == "RECON":
            if balance is None:
                error(f"{context}: RECON: Balance обязателен")
            if str(row.get("ref") or "").strip():
                error(f"{context}: RECON: Ref должен быть пустым")
            if eff_category != "-":
                error(f"{context}: RECON: EffCategory должен быть '-'")
            if amount is not None and amount != 0 and amount.as_tuple().exponent < -2:
                error(f"{context}: RECON: Amount округляется до 0.01")
            if amount == 0 and sign != "+":
                error(f"{context}: RECON: при нулевой дельте Sign должен быть '+'")

        if typ == "BUDGET":
            start = str(row.get("start") or "").strip()
            if sign:
                error(f"{context}: BUDGET: Sign должен быть пустым")
            if str(row.get("balance") or "").strip():
                error(f"{context}: BUDGET: Balance должен быть пустым")
            if amount is not None and amount < 0:
                error(f"{context}: BUDGET: Amount не должен быть отрицательным")
            if not _is_budget_month_key(start):
                error(f"{context}: BUDGET: Start должен иметь формат YYYY-MM")
            elif start in budget_months:
                error(f"{context}: BUDGET: повторный бюджет за {start}")
            else:
                budget_months.add(start)

        if typ in {"REG", "STOCK", "RARE"} and not eff_category:
            error(f"{context}: для type={typ} обязателен eff_category")

        if typ in {"STOCK", "RARE"}:
            if not period:
                # spec:provisional-periods / D-065 (provisional default period): у оценочной записи пустой период законен -
                # работает дефолт. Без метки - по-прежнему находка.
                if PROVISIONAL_TAG not in (row.get("comment") or "").lower():
                    error(f"{context}: для type={typ} обязателен period")
            else:
                expected_unit = "d" if typ == "STOCK" else "m"
                if period[-1].lower() != expected_unit or not period[:-1].isdigit():
                    error(
                        f"{context}: period для type={typ} должен быть "
                        f"числом в единицах '{expected_unit}', сейчас '{period}'"
                    )

        signed = None
        if amount is not None and sign in {"+", "-"}:
            signed = amount if sign == "+" else -amount

        prepared.append(
            {
                "id": rid,
                "signed": signed,
                "balance": balance,
                "ref": str(row.get("ref") or "").strip(),
                "type": typ,
                "category": category,
            }
        )

    # 4. Балансовая цепочка
    rounding = dec_from_model(model, "discrepancy_rounding", "1")
    soft_max = dec_from_model(model, "discrepancy_soft_max", "15")
    medium_max = dec_from_model(model, "discrepancy_medium_max", "50")

    accept_history = bool(model.get("accept_history_before_first_balance", False))

    known = {}
    known_raw = model.get("known_soft_discrepancies", [])
    if isinstance(known_raw, list):
        for item in known_raw:
            if not isinstance(item, dict):
                continue

            kid = str(item.get("id") or "").strip()
            kam = item.get("amount")

            try:
                kd = abs(Decimal(str(kam)))
            except (InvalidOperation, ValueError, TypeError):
                continue

            if kid:
                known[kid] = kd

    known_accepted = []
    started = False
    last_balance = None
    pending = Decimal("0")

    for item in prepared:
        rid = item["id"]
        signed = item["signed"]
        balance = item["balance"]

        if not started:
            if balance is not None:
                if (
                    item["type"] == "INFO"
                    and item["category"] != "balance_confirmation"
                ):
                    error(
                        f"JOURNAL {rid}: бонусный INFO не может задавать стартовый Balance"
                    )
                # accept_history=true (policy.json): доверенная история - молча.
                # При false - warning: граница доверия зафиксирована в policy,
                # а не дублируется в каждом прогоне.
                if pending != 0 and not accept_history:
                    warning(
                        "JOURNAL: операции до первого подтвержденного Balance "
                        "не проверены в цепочке (доверенная история отключена "
                        "в policy.json)"
                    )

                started = True
                last_balance = balance
                pending = Decimal("0")
            else:
                if signed is not None:
                    pending += signed
        else:
            if signed is not None:
                pending += signed

            if item["type"] == "RECON" and balance is not None:
                recon_expected = last_balance + pending
                if balance != recon_expected:
                    error(
                        f"JOURNAL {rid}: RECON Balance должен быть равен расчетному остатку {recon_expected}"
                    )

            if balance is not None:
                expected = last_balance + pending
                if (
                    item["type"] == "INFO"
                    and item["category"] != "balance_confirmation"
                    and balance != expected
                ):
                    error(
                        f"JOURNAL {rid}: бонусный INFO Balance должен сохранять текущий остаток {expected}"
                    )
                diff = balance - expected
                abs_diff = abs(diff)

                if abs_diff > rounding:
                    message = (
                        f"JOURNAL {rid}: расхождение остатка {diff} ₽ "
                        f"(ожидается {expected}, факт {balance})"
                    )

                    known_amount = known.get(rid)

                    if (
                        known_amount is not None
                        and abs_diff <= soft_max
                        and abs(abs_diff - known_amount) <= Decimal("0.01")
                    ):
                        known_accepted.append((rid, abs_diff))
                    elif abs_diff <= soft_max:
                        warning(message + "; мягкое расхождение")
                    elif abs_diff <= medium_max:
                        error(message + "; требуется запись в слой D, severity MEDIUM")
                    else:
                        error(message + "; критично, severity HIGH")

                last_balance = balance
                pending = Decimal("0")

    if known_accepted:
        items = "; ".join(f"{rid} = {amount} ₽" for rid, amount in known_accepted)
        info(f"JOURNAL: известные принятые расхождения: {items}")
    if not started:
        warning(
            "JOURNAL: нет ни одного подтвержденного Balance; цепочка остатков не проверена"
        )
    elif pending != 0:
        tail_items = []
        for item in reversed(prepared):
            if item["balance"] is not None:
                break
            tail_items.append(item)
        if any(not item["ref"] for item in tail_items):
            warning(
                f"JOURNAL: после последнего подтвержденного Balance есть непроведенные операции на {pending} ₽"
            )
        else:
            info(
                f"JOURNAL: после последнего снимка остатка учтены исправления на {pending} ₽"
            )

    return ids


def payment_link_errors(
    calendar_rows: list[dict[str, str]], journal_rows: list[dict[str, str]]
) -> list[str]:
    """Живая пара CONSUMED типов ESSENT/DEBT/ONEOFF ссылается journal_ref на
    оплату со знаком '-'. Ссылка на приход '+' не является оплатой плана и
    при отсутствии живой цепочки замены давала бы искажение факта оплаты.
    """
    types3 = {"ESSENT", "DEBT", "ONEOFF"}
    by_id = {}
    for row in journal_rows:
        rid = str(row.get("id") or "").strip()
        if rid and rid not in by_id:
            by_id[rid] = row

    problems = []
    for row in calendar_rows:
        lifecycle = str(row.get("lifecycle") or "").strip().upper()
        typ = str(row.get("type") or "").strip().upper()
        if lifecycle != "CONSUMED" or typ not in types3:
            continue
        link = str(row.get("journal_ref") or "").strip()
        if not link or link in PLACEHOLDER_VALUES or link not in by_id:
            continue
        target = by_id[link]
        ttyp = str(target.get("type") or "").strip().upper()
        tsign = str(target.get("sign") or "").strip()
        if tsign == "+" and ttyp in types3:
            problems.append(
                f"CALENDAR: journal_ref {link} указывает на приход '+' типа "
                f"{ttyp}, а не на оплату плана (R-JOURNAL-03)"
            )
    return problems


def validate_calendar(
    rows: list[dict[str, str]],
    journal_ids: set[str],
    journal_rows: list[dict[str, str]],
    data_as_of: date | None,
) -> None:
    if not rows:
        return

    # VAL-CAL-04 / INV-CAL-03: факт исполнил живой план - двойной учет
    for problem in calendar_fact_conflicts(rows, journal_rows):
        error(problem)
    for problem in payment_link_errors(rows, journal_rows):
        error(problem)

    # D-020 (просроченные планы): просроченные планы обязаны быть закрыты, а не молча игнорироваться
    if data_as_of is not None:
        for problem in overdue_calendar_warnings(rows, data_as_of):
            warning(problem)

    future_mandatory: dict[tuple[str, str, str], list[dict[str, str]]] = {}

    for row in rows:
        line = row.get("__line")
        event = str(row.get("event") or "").strip()
        context = f"CALENDAR line {line} {event}".strip()

        dt = parse_date(row.get("date"), "date", context)
        parse_decimal(row.get("amount"), "amount", context)

        typ = str(row.get("type") or "").strip().upper()
        lifecycle = str(row.get("lifecycle") or "").strip().upper()
        flag = str(row.get("flag") or "").strip()
        journal_ref = str(row.get("journal_ref") or "").strip()
        if journal_ref in PLACEHOLDER_VALUES:
            journal_ref = ""

        if typ not in ALLOWED_CALENDAR_TYPES:
            error(f"{context}: недопустимый type: {typ}")

        if lifecycle not in ALLOWED_LIFECYCLES:
            error(f"{context}: недопустимый lifecycle: {lifecycle}")

        if lifecycle == "CONSUMED":
            if not journal_ref:
                error(f"{context}: CONSUMED требует journal_ref")
            elif journal_ref not in journal_ids:
                error(f"{context}: journal_ref {journal_ref} не найден в JOURNAL")

        if journal_ref and journal_ref not in journal_ids:
            error(f"{context}: journal_ref {journal_ref} не найден в JOURNAL")

        if "EARLY_CONFIRMED" in flag and lifecycle not in {
            "CONFIRMED",
            "CONSUMED",
            "CANCELLED",
        }:
            error(
                f"{context}: конфликт: EARLY_CONFIRMED допустим только с lifecycle=CONFIRMED, "
                f"сейчас lifecycle={lifecycle}"
            )

        if "EARLY_CONFIRMED" in flag and typ != "INCOME":
            warning(f"{context}: EARLY_CONFIRMED обычно применяется только к INCOME")

        if lifecycle in {"CONFIRMED", "PLANNED"} and typ in {
            "INCOME",
            "ESSENT",
            "DEBT",
            "ONEOFF",
        }:
            date_key = dt.isoformat() if dt else str(row.get("date") or "").strip()
            key = (date_key, event, typ)
            future_mandatory.setdefault(key, []).append(row)

    for key, duplicates in future_mandatory.items():
        if len(duplicates) > 1:
            date_key, event, typ = key
            error(
                f"CALENDAR: дубль будущего события {date_key} '{event}' type={typ}, "
                f"строк: {len(duplicates)} "
                f"(уточни название или удали лишнее: fing.py удали)"
            )


def validate_credits(rows: list[dict[str, str]], model: dict) -> None:
    if not rows:
        return

    total_balance = Decimal("0")
    total_payment = Decimal("0")
    next_dates: set[str] = set()

    for row in rows:
        line = row.get("__line")
        no = str(row.get("no") or "").strip()
        context = f"CREDITS line {line} No={no}".strip()

        balance = parse_decimal(row.get("balance"), "balance", context)
        payment = parse_decimal(row.get("payment"), "payment", context)
        parse_date(row.get("next_payment_date"), "next_payment_date", context)
        parse_date(row.get("end_date"), "end_date", context)

        if balance is not None:
            total_balance += balance

        if payment is not None:
            total_payment += payment

        next_date = str(row.get("next_payment_date") or "").strip()
        if next_date:
            next_dates.add(next_date)

    expected_balance = dec_from_model(model, "debt_bank_total_balance", "0")
    expected_payment = dec_from_model(model, "debt_aggregate_monthly_payment", "0")
    expected_next_date = str(
        model.get("debt_aggregate_next_payment_date") or ""
    ).strip()

    tolerance = Decimal("0.01")

    # сравнение с банковской суммой - только при FRESH: досрочка законно
    # уводит балансы в расхождение до сверки (spec:debt-freshness); ошибка здесь при STALE
    # блокировала саму команду 'обнови' (трофей боя 18.11)
    if (
        str(model.get("debt_freshness") or "").upper() == "FRESH"
        and abs(total_balance - expected_balance) > tolerance
    ):
        error(
            f"CREDITS: сумма balance={total_balance}, "
            f"но MODEL.debt_bank_total_balance={expected_balance}"
        )

    if abs(total_payment - expected_payment) > tolerance:
        error(
            f"CREDITS: сумма payment={total_payment}, "
            f"но MODEL.debt_aggregate_monthly_payment={expected_payment}"
        )

    if expected_next_date and next_dates and next_dates != {expected_next_date}:
        warning(
            f"CREDITS: next_payment_date отличается от aggregate даты. "
            f"MODEL={expected_next_date}, CREDITS={sorted(next_dates)}"
        )


def main() -> int:
    for path, name in [
        (JOURNAL_FILE, "JOURNAL"),
        (CALENDAR_FILE, "CALENDAR"),
        (CREDITS_FILE, "CREDITS"),
        (MODEL_FILE, "MODEL"),
    ]:
        check_unicode_minus(path, name)

    model = load_model()
    policy = load_policy()
    model.update(policy)
    validate_model(model)

    journal_rows = read_csv(JOURNAL_FILE, JOURNAL_COLUMNS, "JOURNAL")
    calendar_rows = read_csv(CALENDAR_FILE, CALENDAR_COLUMNS, "CALENDAR")
    credits_rows = read_csv(CREDITS_FILE, CREDITS_COLUMNS, "CREDITS")

    journal_ids = validate_journal(journal_rows, model)

    # DataAsOfDate для просроченных планов: явная из MODEL или авто (R-DEF-03)
    data_as_of: date | None = None
    explicit_as_of = str(model.get("data_as_of_date") or "").strip()
    if explicit_as_of:
        data_as_of = parse_date(explicit_as_of, "data_as_of_date", "MODEL")
    elif journal_rows:
        try:
            data_as_of = dates_data_as_of(model, journal_rows)
            info(f"Дата среза данных: {data_as_of.isoformat()}")
        except (KeyError, TypeError, ValueError):
            data_as_of = None

    validate_calendar(calendar_rows, journal_ids, journal_rows, data_as_of)
    validate_credits(credits_rows, model)

    info(
        f"Строк прочитано: журнал - {len(journal_rows)}, "
        f"календарь - {len(calendar_rows)}, кредиты - {len(credits_rows)}."
    )

    print("Проверка данных")
    print("=" * 40)

    for line in INFO:
        print(line)

    if ERRORS:
        print()
        print("Итог: найдены ошибки - расчет остановлен.")
        print()
        print("Что не так:")
        for item in ERRORS:
            print(f"- {item}")
    else:
        print()
        print("Итог: все в порядке.")

    if WARNINGS:
        print()
        print(messages.VAL_WARNINGS_HEADER)
        for item in WARNINGS:
            print(f"- {item}")

    return 1 if ERRORS else 0


if __name__ == "__main__":
    sys.exit(main())
