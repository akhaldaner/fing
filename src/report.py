from __future__ import annotations

import csv
import json
import sys
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "data"

JOURNAL_FILE = DATA_DIR / "journal.csv"
CALENDAR_FILE = DATA_DIR / "calendar.csv"
CREDITS_FILE = DATA_DIR / "credits.csv"
MODEL_FILE = DATA_DIR / "model.json"

MANDATORY_TYPES = {"ESSENT", "DEBT", "ONEOFF"}
ACTIVE_LIFECYCLES = {"CONFIRMED", "PLANNED"}

JOURNAL_COLUMNS = [
    "id",
    "date",
    "sign",
    "type",
    "category",
    "eff_category",
    "amount",
    "period",
    "start",
    "balance",
    "cashback",
    "ref",
    "comment",
]

CALENDAR_COLUMNS = [
    "date",
    "event",
    "amount",
    "type",
    "lifecycle",
    "flag",
    "journal_ref",
    "comment",
]

CREDITS_COLUMNS = [
    "no",
    "balance",
    "payment",
    "rate",
    "next_payment_date",
    "end_date",
    "prepay_effect",
    "status",
    "comment",
]


def read_csv(path: Path, required_columns: list[str]) -> list[dict[str, str]]:
    if not path.exists():
        print(f"Файл не найден: {path}")
        return []

    with path.open("r", newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)

        if reader.fieldnames is None:
            print(f"Пустой файл или нет заголовков: {path}")
            return []

        missing = [col for col in required_columns if col not in reader.fieldnames]
        if missing:
            print(f"В {path.name} отсутствуют колонки: {', '.join(missing)}")
            return []

        rows = []
        for line_number, row in enumerate(reader, start=2):
            row["__line"] = line_number
            rows.append(row)

        return rows


def parse_decimal(value, optional: bool = False) -> Decimal | None:
    s = str(value).strip() if value is not None else ""

    if not s:
        return None if optional else Decimal("0")

    try:
        return Decimal(s)
    except InvalidOperation:
        return None


def parse_date(value, optional: bool = False) -> date | None:
    s = str(value).strip() if value is not None else ""

    if not s:
        return None if optional else None

    try:
        return date.fromisoformat(s)
    except ValueError:
        return None


def fmt_money(value: Decimal | None) -> str:
    if value is None:
        return "—"
    return f"{value:.2f} ₽"


def load_model() -> dict:
    if not MODEL_FILE.exists():
        print(f"Файл не найден: {MODEL_FILE}")
        return {}

    try:
        return json.loads(MODEL_FILE.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        print(f"MODEL: некорректный JSON: {exc}")
        return {}


def latest_confirmed_balance(journal_rows: list[dict[str, str]]) -> dict | None:
    last = None

    for row in journal_rows:
        balance = parse_decimal(row.get("balance"), optional=True)
        if balance is None:
            continue

        last = {
            "id": str(row.get("id") or "").strip(),
            "date": parse_date(row.get("date"), optional=True),
            "balance": balance,
        }

    return last


def future_active_events(calendar_rows: list[dict[str, str]], forecast_start: date) -> list[dict]:
    events = []

    for row in calendar_rows:
        lifecycle = str(row.get("lifecycle") or "").strip().upper()
        if lifecycle not in ACTIVE_LIFECYCLES:
            continue

        event_date = parse_date(row.get("date"), optional=True)
        if event_date is None or event_date < forecast_start:
            continue

        typ = str(row.get("type") or "").strip().upper()
        amount = parse_decimal(row.get("amount"), optional=True)
        if amount is None:
            continue

        events.append(
            {
                "date": event_date,
                "event": str(row.get("event") or "").strip(),
                "amount": amount,
                "type": typ,
                "lifecycle": lifecycle,
                "flag": str(row.get("flag") or "").strip().lower(),
                "line": row.get("__line"),
            }
        )

    events.sort(key=lambda x: (x["date"], 0 if x["type"] == "INCOME" else 1))
    return events


def calculate_current_floor(
    available_cash: Decimal,
    events: list[dict],
) -> tuple[Decimal | None, Decimal]:
    first_income = next((e for e in events if e["type"] == "INCOME"), None)

    if first_income is None:
        return None, Decimal("0")

    pre_income_obligations = Decimal("0")

    for event in events:
        if event["type"] not in MANDATORY_TYPES:
            continue

        if event["date"] < first_income["date"]:
            pre_income_obligations += abs(event["amount"])
        elif event["date"] == first_income["date"]:
            # Если обязательство явно помечено как после дохода — не учитываем до дохода.
            if "pay_after_income=true" in event["flag"]:
                continue

            # Если доход подтверждённо ранний — считаем, что он приходит до обязательств.
            if "income_timing=early_confirmed" in first_income["flag"]:
                continue

            pre_income_obligations += abs(event["amount"])

    return available_cash - pre_income_obligations, pre_income_obligations


def credits_summary(credits_rows: list[dict[str, str]]) -> dict:
    total_balance = Decimal("0")
    total_payment = Decimal("0")
    count = 0

    for row in credits_rows:
        balance = parse_decimal(row.get("balance"), optional=True)
        payment = parse_decimal(row.get("payment"), optional=True)

        if balance is not None:
            total_balance += balance

        if payment is not None:
            total_payment += payment

        count += 1

    return {
        "count": count,
        "total_balance": total_balance,
        "total_payment": total_payment,
    }


def main() -> int:
    model = load_model()
    if not model:
        return 1

    data_as_of = parse_date(model.get("data_as_of_date"), optional=True)
    if data_as_of is None:
        print("MODEL: отсутствует или некорректен data_as_of_date")
        return 1

    forecast_start = data_as_of + timedelta(days=1)

    journal_rows = read_csv(JOURNAL_FILE, JOURNAL_COLUMNS)
    calendar_rows = read_csv(CALENDAR_FILE, CALENDAR_COLUMNS)
    credits_rows = read_csv(CREDITS_FILE, CREDITS_COLUMNS)

    balance_row = latest_confirmed_balance(journal_rows)
    if balance_row is None:
        print("JOURNAL: нет ни одной строки с подтверждённым balance")
        return 1

    available_cash = balance_row["balance"]

    events = future_active_events(calendar_rows, forecast_start)
    current_floor, pre_income_obligations = calculate_current_floor(available_cash, events)

    next_income = next((e for e in events if e["type"] == "INCOME"), None)
    next_mandatory = next((e for e in events if e["type"] in MANDATORY_TYPES), None)

    credits = credits_summary(credits_rows)

    print("DAILY REPORT (MVP)")
    print("=" * 40)
    print(f"DataAsOfDate: {data_as_of}")
    print(f"ForecastStartDay: {forecast_start}")
    print(
        f"Latest confirmed balance: "
        f"{balance_row['id']} {balance_row['date']} {fmt_money(balance_row['balance'])}"
    )
    print(f"AvailableCash (simplified): {fmt_money(available_cash)}")
    print(f"Current_Floor (simplified): {fmt_money(current_floor)}")
    print(f"Pre-income mandatory obligations: {fmt_money(pre_income_obligations)}")

    if next_income:
        print(
            f"Next income: "
            f"{next_income['date']} | {next_income['event']} | "
            f"{fmt_money(next_income['amount'])} | {next_income['lifecycle']}"
        )
    else:
        print("Next income: —")

    if next_mandatory:
        print(
            f"Next mandatory: "
            f"{next_mandatory['date']} | {next_mandatory['event']} | "
            f"{fmt_money(next_mandatory['amount'])} | {next_mandatory['lifecycle']}"
        )
    else:
        print("Next mandatory: —")

    print(f"Future active events: {len(events)}")
    print(f"Balance scope: {model.get('balance_scope', '—')}")
    print(f"DebtFreshness: {model.get('debt_freshness', '—')}")
    print(f"Credits count: {credits['count']}")
    print(f"Debt total balance: {fmt_money(credits['total_balance'])}")
    print(f"Debt monthly payment: {fmt_money(credits['total_payment'])}")
    print(f"Debt next payment date: {model.get('debt_aggregate_next_payment_date', '—')}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
