from __future__ import annotations

import csv
import json
import re
from pathlib import Path
import schema
import messages

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "data"

INPUT_FILE = DATA_DIR / "user_data.md"

JOURNAL_OUT = DATA_DIR / schema.JOURNAL_FILE_NAME
CALENDAR_OUT = DATA_DIR / schema.CALENDAR_FILE_NAME
CREDITS_OUT = DATA_DIR / schema.CREDITS_FILE_NAME
MODEL_OUT = DATA_DIR / schema.MODEL_FILE_NAME

UNICODE_MINUS = schema.UNICODE_MINUS

PLACEHOLDER_VALUES = schema.PLACEHOLDER_VALUES

JOURNAL_COLUMNS = schema.JOURNAL_COLUMNS

CALENDAR_COLUMNS = schema.CALENDAR_COLUMNS

CREDITS_COLUMNS = schema.CREDITS_COLUMNS

JOURNAL_MAP = {
    "ID": "id",
    "Date": "date",
    "Sign": "sign",
    "Type": "type",
    "Category": "category",
    "EffCategory": "eff_category",
    "Amount": "amount",
    "Period": "period",
    "Start": "start",
    "Balance": "balance",
    "Cashback": "cashback",
    "Ref": "ref",
    "Comment": "comment",
}

CALENDAR_MAP = {
    "Date": "date",
    "Event": "event",
    "Amount": "amount",
    "Type": "type",
    "Lifecycle": "lifecycle",
    "Flag": "flag",
    "JournalRef": "journal_ref",
    "Comment": "comment",
}

CREDITS_MAP = {
    "No": "no",
    "Balance": "balance",
    "Payment": "payment",
    "Rate": "rate",
    "NextPaymentDate": "next_payment_date",
    "EndDate": "end_date",
    "PrepayEffect": "prepay_effect",
    "Status": "status",
    "Comment": "comment",
}

PARAM_MAP = {
    "Currency": "currency",
    "balance_scope": "balance_scope",
    "DebtFreshness": "debt_freshness",
    "DebtAsOfDate": "debt_as_of_date",
    "DebtAggregateNextPaymentDate": "debt_aggregate_next_payment_date",
    "DebtAggregateMonthlyPayment": "debt_aggregate_monthly_payment",
    "PIL_CRITICAL": "pil_critical",
    "PIL_SAFE": "pil_safe",
    "SURVIVAL_FLOOR": "survival_floor",
    "ARITHMETIC_RESIDUAL_TOLERANCE": "arithmetic_residual_tolerance",
    "DataAsOfDate": "data_as_of_date",
    "L_norm": "l_norm",
    "L_norm_food": "l_norm_food",
    "L_norm_household": "l_norm_household",
    "L_norm_health": "l_norm_health",
    "L_norm_care": "l_norm_care",
    "LnormCompletedFullMonths": "lnorm_completed_full_months",
    # D-075 (накопление мягких расхождений): счетчик сверки кассы.
    "discrepancy_soft_month": "discrepancy_soft_month",
    "discrepancy_soft_accumulated": "discrepancy_soft_accumulated",
}


def clean(value: str) -> str:
    return value.replace(UNICODE_MINUS, "-").strip()


def split_row(line: str) -> list[str] | None:
    line = line.strip()
    if not line.startswith("|"):
        return None

    inner = line.strip("|")
    return [clean(cell) for cell in inner.split("|")]


def is_separator(cells: list[str]) -> bool:
    return bool(cells) and all(re.fullmatch(r":?-+:?", cell) for cell in cells)


def write_csv(path: Path, rows: list[dict[str, str]], columns: list[str]) -> None:
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=columns, extrasaction="ignore")
        writer.writeheader()

        for row in rows:
            writer.writerow({column: row.get(column, "") for column in columns})


def source_structure_errors(text: str) -> list[str]:
    """Проверяет обязательный каркас из четырех секций USER DATA."""
    found = []
    for line in text.splitlines():
        match = re.match(r"^##\s+(\d+)\.", line.strip())
        if match:
            found.append(int(match.group(1)))
    expected = [1, 2, 3, 4]
    if found == expected:
        return []
    names = {1: "JOURNAL", 2: "CREDITS", 3: "CALENDAR", 4: "MODEL"}
    missing = [f"{n} ({names[n]})" for n in expected if n not in found]
    parts = ["обязательный каркас USER DATA нарушен"]
    if missing:
        parts.append("отсутствуют секции: " + ", ".join(missing))
    parts.append("порядок и количество секций: " + str(found))
    return ["; ".join(parts)]


def parse_user_data(
    text: str,
) -> tuple[list[dict], list[dict], list[dict], dict, dict, list[dict]]:
    journal_rows: list[dict[str, str]] = []
    calendar_rows: list[dict[str, str]] = []
    credits_rows: list[dict[str, str]] = []

    model_params: dict[str, str] = {}
    debt_rollforward: dict[str, str] = {}
    open_layer_d: list[dict[str, str]] = []
    layer_d_header = None
    section = None
    subsection = None

    targets = {
        "journal": {"header": None, "rows": journal_rows, "map": JOURNAL_MAP},
        "calendar": {"header": None, "rows": calendar_rows, "map": CALENDAR_MAP},
        "credits": {"header": None, "rows": credits_rows, "map": CREDITS_MAP},
    }

    for raw_line in text.splitlines():
        line = raw_line.strip()

        if line.startswith("## 1."):
            section = "journal"
            subsection = None
            continue

        if line.startswith("## 2."):
            section = "credits"
            subsection = None
            continue

        if line.startswith("## 3."):
            section = "calendar"
            subsection = None
            continue

        if line.startswith("## 4."):
            section = "model"
            subsection = None
            continue

        if line.startswith("### 4.1"):
            subsection = "params"
            continue

        if line.startswith("### 4.2"):
            subsection = "layer_d_open"
            continue

        if line.startswith("### 4.3"):
            subsection = "decisions"
            continue

        if line.startswith("### 4.4"):
            subsection = "debt_rollforward"
            continue

        if line.startswith("### 4.5"):
            subsection = "payoff"
            continue

        if not line.startswith("|"):
            continue

        cells = split_row(line)
        if not cells or is_separator(cells):
            continue

        if section in targets:
            target = targets[section]

            if target["header"] is None:
                target["header"] = [
                    target["map"].get(cell, cell.lower().replace(" ", "_"))
                    for cell in cells
                ]
            else:
                header = target["header"]

                if len(cells) != len(header):
                    raise SystemExit(
                        f"ОШИБКА: секция {section.upper()}, ячеек {len(cells)} "
                        f"вместо {len(header)}: {line.strip()[:80]}"
                    )

                row_dict = dict(zip(header, cells))

                if (
                    section == "calendar"
                    and row_dict.get("journal_ref") in PLACEHOLDER_VALUES
                ):
                    row_dict["journal_ref"] = ""

                if section == "journal" and row_dict.get("ref") in PLACEHOLDER_VALUES:
                    row_dict["ref"] = ""

                target["rows"].append(row_dict)

            continue

        if section == "model":
            if subsection == "params":
                if cells[0].lower() == "parameter":
                    continue

                if len(cells) >= 2:
                    model_params[clean(cells[0])] = clean(cells[1])

            elif subsection == "debt_rollforward":
                if cells[0].lower() == "field":
                    continue

                if len(cells) >= 2:
                    debt_rollforward[clean(cells[0])] = clean(cells[1])

            elif subsection == "layer_d_open":
                if cells[0].upper() == "ID":
                    layer_d_header = cells
                    continue

                if layer_d_header is None:
                    continue
                record = dict(zip(layer_d_header, cells))
                if record.get("Status", "").upper() in {"OPEN", "IN_PROGRESS"}:
                    open_layer_d.append(
                        {
                            "id": record.get("ID", ""),
                            "status": record.get("Status", ""),
                            "severity": record.get("Severity", ""),
                            "event": record.get("Event", ""),
                        }
                    )

    return (
        journal_rows,
        calendar_rows,
        credits_rows,
        model_params,
        debt_rollforward,
        open_layer_d,
    )


def build_model_json(
    model_params: dict[str, str], debt_rollforward: dict[str, str]
) -> dict:
    model: dict[str, object] = {}

    for source_key, target_key in PARAM_MAP.items():
        if source_key in model_params:
            model[target_key] = model_params[source_key]

    if "DebtBankTotalBalance" in debt_rollforward:
        model["debt_bank_total_balance"] = debt_rollforward["DebtBankTotalBalance"]

    model.setdefault("currency", "RUB")
    model.setdefault("balance_scope", "ALL")
    model.setdefault("debt_freshness", "STALE")
    model.setdefault("data_as_of_date", "")
    model.setdefault("debt_as_of_date", "")
    model.setdefault("debt_aggregate_next_payment_date", "")
    model.setdefault("debt_aggregate_monthly_payment", "0")
    model.setdefault("debt_bank_total_balance", "0")
    model.setdefault("pil_critical", "10000")
    model.setdefault("pil_safe", "15000")
    model.setdefault("survival_floor", "400")
    model.setdefault("arithmetic_residual_tolerance", "1.00")

    # Эти пороги пока не лежат в USER DATA, но нужны validator'у.
    # TODO: вынести в отдельный config.
    model.setdefault("discrepancy_rounding", "1.00")
    model.setdefault("discrepancy_soft_max", "15.00")
    model.setdefault("discrepancy_medium_max", "50.00")

    rare_raw = model_params.get("RAREServiceCategories", "")
    model["rare_service_categories"] = [
        item.strip() for item in rare_raw.split(",") if item.strip()
    ]

    for source_key, target_key in (
        ("FoodAliases", "food_aliases"),
        ("HouseholdAliases", "household_aliases"),
        ("HealthAliases", "health_aliases"),
        ("CareAliases", "care_aliases"),
    ):
        raw = model_params.get(source_key, "")
        model[target_key] = [item.strip() for item in raw.split(",") if item.strip()]

    return model


def write_outputs(
    journal_rows: list[dict],
    calendar_rows: list[dict],
    credits_rows: list[dict],
    model_params: dict,
    debt_rollforward: dict,
    out_dir,
) -> dict:
    """Записать четыре файла сборки в out_dir; вернуть model (D-008 (чистые функции))."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    write_csv(out_dir / JOURNAL_OUT.name, journal_rows, JOURNAL_COLUMNS)
    write_csv(out_dir / CALENDAR_OUT.name, calendar_rows, CALENDAR_COLUMNS)
    write_csv(out_dir / CREDITS_OUT.name, credits_rows, CREDITS_COLUMNS)

    model = build_model_json(model_params, debt_rollforward)
    (out_dir / MODEL_OUT.name).write_text(
        json.dumps(model, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return model


def print_open_d_notice(open_layer_d):
    """Короткое уведомление без сырых полей; вопросов не задает."""
    if open_layer_d:
        print()
        print(messages.CONVERT_OPEN_D_NOTICE.format(count=len(open_layer_d)))


def main() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)

    if not INPUT_FILE.exists():
        print(f"Не найден файл: {INPUT_FILE}")
        print("Создай data/user_data.md и вставь туда блок USER DATA.")
        return

    text = INPUT_FILE.read_text(encoding="utf-8")
    structure_errors = source_structure_errors(text)
    if structure_errors:
        raise SystemExit("ОШИБКА: " + "; ".join(structure_errors))

    (
        journal_rows,
        calendar_rows,
        credits_rows,
        model_params,
        debt_rollforward,
        open_layer_d,
    ) = parse_user_data(text)

    write_outputs(
        journal_rows,
        calendar_rows,
        credits_rows,
        model_params,
        debt_rollforward,
        DATA_DIR,
    )

    print(
        f"Готово: журнал - {len(journal_rows)} строк, "
        f"календарь - {len(calendar_rows)}, кредиты - {len(credits_rows)}."
    )

    print_open_d_notice(open_layer_d)


if __name__ == "__main__":
    main()
