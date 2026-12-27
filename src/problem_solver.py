"""Единый разбор проблем слоя D по D-086 (единая архитектура).

Построители планов работают без записи файлов. Исполнение проходит только
через run_plan: предпросмотр, подтверждение, одна запись и одна публикация.
"""

from datetime import date
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import json
from pathlib import Path

import cli
import confirm
import consumption
import correct
import entry
import messages
import publication
import source_tables
import storage

RESOLVED = "resolved"
DEFERRED = "deferred"
ACCEPTED_UNKNOWN = "accepted_unknown"
TWOPLACES = Decimal("0.01")


def _money2(value):
    return Decimal(str(value)).quantize(TWOPLACES, rounding=ROUND_HALF_UP)


def _decimal(raw):
    try:
        value = Decimal(str(raw).strip().replace(",", "."))
    except InvalidOperation:
        return None
    return value if value.is_finite() else None


def cash_context(current, bank, rows, model=None, source=None, d_id=None):
    """Структурированные факты одного кассового случая."""
    current_d = Decimal(str(current))
    bank_d = Decimal(str(bank))
    return {
        "current": current_d,
        "bank": bank_d,
        "diff": bank_d - current_d,
        "rows": list(rows),
        "model": dict(model or {}),
        "source": source,
        "d_id": d_id,
    }


def cash_options(context):
    """Доступные причины по знаку разницы; принятие банка в список не входит."""
    diff = context["diff"]
    if diff > 0:
        keys = ("amount", "bonus", "income", "bank_input")
    else:
        keys = ("expense", "amount", "bank_input")
    labels = {
        "amount": messages.SOLVER_CAUSE_AMOUNT,
        "bonus": messages.SOLVER_CAUSE_BONUS,
        "income": messages.SOLVER_CAUSE_INCOME,
        "expense": messages.SOLVER_CAUSE_EXPENSE,
        "bank_input": messages.SOLVER_CAUSE_BANK_INPUT,
        "unknown": messages.SOLVER_CAUSE_UNKNOWN,
    }
    return [(key, labels[key]) for key in (*keys, "unknown")]


def _base_plan(outcome, journal, summary):
    return {
        "outcome": outcome,
        "journal": list(journal),
        "d_add": [],
        "d_update": [],
        "summary": list(summary),
    }


def _close_existing(context, plan, status, resolution):
    if context.get("d_id"):
        plan["d_update"].append(
            {
                "id": context["d_id"],
                "values": {"Status": status, "Resolution": resolution},
            }
        )


def _deferral_severity(context):
    diff = context["diff"]
    if diff >= 0:
        return "MEDIUM"
    thresholds = confirm._cash_thresholds(context.get("model"))
    if abs(diff) <= thresholds["medium_max"]:
        return "MEDIUM"
    return "HIGH"


def _add_deferral(context, plan):
    severity = _deferral_severity(context)
    action = messages.SOLVER_DEFER_ACTION
    if context.get("d_id"):
        plan["d_update"].append(
            {
                "id": context["d_id"],
                "values": {
                    "Status": "IN_PROGRESS",
                    "Severity": severity,
                    "Action": action,
                },
            }
        )
        return plan
    record = {
        "Opened": date.today().isoformat(),
        "Event": messages.SOLVER_DEFER_EVENT.format(
            calc=_money2(context["current"]),
            bank=_money2(context["bank"]),
            diff=context["diff"],
        ),
        "Class": "CASH",
        "Severity": severity,
        "Status": "IN_PROGRESS",
        "Action": action,
        "Due": "",
        "Resolution": "",
    }
    plan["d_add"].append(record)
    return plan


def plan_defer(context):
    """План отложенного разбора без изменения кассы и без RECON."""
    plan = _base_plan(
        DEFERRED,
        [],
        [messages.SOLVER_SUM_DEFER.format(diff=_money2(abs(context["diff"])))],
    )
    return _add_deferral(context, plan)


def plan_accept_bank(context):
    """Крайняя мера: принять банк и честно пометить причину неустановленной."""
    today = date.today()
    line = correct.recon_line(
        entry.next_id(context["rows"], today),
        today.isoformat(),
        context["current"],
        context["bank"],
    )
    plan = _base_plan(
        ACCEPTED_UNKNOWN,
        [line],
        [
            messages.SOLVER_SUM_ACCEPT.format(bank=_money2(context["bank"])),
            messages.SOLVER_SUM_ACCEPT_CAUSE,
        ],
    )
    _close_existing(
        context,
        plan,
        "RISK_ACCEPTED",
        messages.SOLVER_ACCEPT_RESOLUTION,
    )
    return plan


def plan_bonus_reconciliation(context, bonuses):
    """Оплата бонусами: снимок INFO и якорь RECON, только если бонусов хватает."""
    bonus_value = _decimal(bonuses)
    diff = context["diff"]
    if bonus_value is None or bonus_value < 0 or diff <= 0 or bonus_value < diff:
        return None
    today = date.today()
    day = today.isoformat()
    rows = list(context["rows"])
    info_id = entry.next_id(rows, today)
    info = entry.build_line(
        row_id=info_id,
        day=day,
        sign="+",
        op_type="INFO",
        category="кэшбэк",
        eff_category="-",
        amount="0.00",
        balance=str(_money2(context["current"])),
        cashback=str(_money2(bonus_value - diff)),
        comment="снимок после разбора оплаты бонусами",
    )
    rows.append(info)
    recon_id = entry.next_id(rows, today)
    recon = correct.recon_line(recon_id, day, context["current"], context["bank"])
    plan = _base_plan(
        RESOLVED,
        [info, recon],
        [
            messages.SOLVER_SUM_BONUS_POINTS.format(
                used=_money2(diff), left=_money2(bonus_value - diff)
            ),
            messages.SOLVER_SUM_BANK_ANCHOR.format(bank=_money2(context["bank"])),
        ],
    )
    _close_existing(
        context,
        plan,
        "RESOLVED",
        messages.SOLVER_RESOLVE_BONUS,
    )
    return plan


def _finish_after_effect(context, journal, current_after, summary, resolution):
    if current_after == context["bank"]:
        plan = _base_plan(RESOLVED, journal, summary)
        _close_existing(context, plan, "RESOLVED", resolution)
        return plan
    plan = _base_plan(DEFERRED, journal, summary)
    _add_deferral(context, plan)
    return plan


def plan_amount_correction(context, orig, amount):
    """Пара reverse+new; RECON добавляется только по отдельному сценарию."""
    value = _decimal(amount)
    if value is None or value <= 0 or value == _decimal(orig[6]):
        return None
    fixed = _money2(value)
    if fixed <= 0:
        return None
    rows = list(context["rows"])
    if (
        (orig[3] or "").strip().upper() not in consumption.MONEY_CORRECTION_TYPES
        or correct.is_correction(orig)
        or correct.has_correction(rows, orig[0])
    ):
        return None
    today = date.today()
    rev_id = entry.next_id(rows, today)
    rev = correct.reverse_line(orig, rev_id)
    rows.append(rev)
    new_id = entry.next_id(rows, today)
    fixed_line = correct.corrected_line(orig, new_id, fixed)
    sign = Decimal("1") if orig[2] == "+" else Decimal("-1")
    old_amount = Decimal(orig[6])
    current_after = context["current"] - sign * old_amount + sign * fixed
    journal = [rev, fixed_line]
    if current_after == context["bank"]:
        summary = [messages.SOLVER_SUM_AMOUNT_OK.format(amount=fixed)]
        return _finish_after_effect(
            context, journal, current_after, summary, messages.SOLVER_RESOLVE_AMOUNT
        )
    residual = context["bank"] - current_after
    summary = [
        messages.SOLVER_SUM_AMOUNT_DONE.format(amount=fixed),
        messages.SOLVER_SUM_RESIDUAL.format(diff=_money2(residual)),
    ]
    return _finish_after_effect(
        context, journal, current_after, summary, messages.SOLVER_RESOLVE_AMOUNT
    )


def plan_missing_operation(context, direction, amount, category):
    """Реальный пропущенный доход или расход, без выдуманного типа сверки."""
    value = _decimal(amount)
    clean_category = (category or "").strip()
    if value is None or value <= 0 or not clean_category or "|" in clean_category:
        return None
    fixed = _money2(value)
    if fixed <= 0:
        return None
    today = date.today()
    if direction == "expense":
        sign, op_type, eff_category = "-", "ONEOFF", "-"
    elif direction == "income":
        sign, op_type, eff_category = "+", "INCOME", "-"
    else:
        return None
    current_after = context["current"] + (fixed if sign == "+" else -fixed)
    line = entry.build_line(
        row_id=entry.next_id(context["rows"], today),
        day=today.isoformat(),
        sign=sign,
        op_type=op_type,
        category=clean_category,
        eff_category=eff_category,
        amount=fixed,
        balance=str(_money2(current_after)),
        comment="операция по результату разбора",
    )
    summary = [messages.SOLVER_SUM_OPERATION.format(op_type=op_type, amount=fixed)]
    return _finish_after_effect(
        context, [line], current_after, summary, messages.SOLVER_RESOLVE_OPERATION
    )


def apply_plan(lines, rows, plan):
    """Применить план к копии списка строк; диск не трогается."""
    work = list(lines)
    journal = list(plan["journal"])
    if journal:
        if not rows:
            raise ValueError("journal rows are required")
        anchor = work.index(rows[-1]) + 1
        for offset, line in enumerate(journal):
            work.insert(anchor + offset, line)
    for change in plan["d_update"]:
        work = source_tables.update_record(
            work,
            source_tables.SECTION_OPEN_LAYER,
            change["id"],
            change["values"],
        )
    for record in plan["d_add"]:
        work = confirm.add_d_record(work, record, notify=print)
    return work


def _confirm_plan(plan):
    print(messages.SOLVER_PLAN_TITLE)
    for text in plan["summary"]:
        print(f"- {text}")
    while True:
        raw = input(messages.SOLVER_CONFIRM_PROMPT)
        if cli.is_back(raw) or not raw.strip():
            return False
        choice = cli.resolve_yes_no(raw)
        if choice is None:
            print(messages.SOLVER_YES_NO_BAD)
            continue
        return choice == "yes"


def run_plan(root, plan):
    """Исполнить подтвержденный план одной записью и одной публикацией."""
    if not _confirm_plan(plan):
        return 1
    src = Path(root) / "data" / "user_data.md"
    lines = src.read_text(encoding="utf-8").splitlines()
    rows = confirm.journal_rows(lines)
    updated = apply_plan(lines, rows, plan)
    storage.write_atomic(src, updated)
    code = publication.publish(root)
    if code != 0:
        return code
    outcome_message = {
        RESOLVED: messages.SOLVER_RESULT_RESOLVED,
        DEFERRED: messages.SOLVER_RESULT_DEFERRED,
        ACCEPTED_UNKNOWN: messages.SOLVER_RESULT_ACCEPTED,
    }[plan["outcome"]]
    print(outcome_message)
    return 0


def _ask_decimal(prompt):
    while True:
        raw = input(prompt)
        if cli.is_back(raw):
            return None
        value = _decimal(raw)
        if value is not None:
            return value
        print(messages.NOT_A_NUMBER.format(raw=raw.strip()))


def _latest_cashback(rows):
    for row in reversed(rows):
        cells = confirm.fields(row)
        if len(cells) > 10 and cells[10].strip():
            return _decimal(cells[10])
    return None


def _current_cash(rows):
    import dates

    items = [
        dict(
            zip(
                ("balance", "sign", "amount"),
                (
                    confirm.fields(row)[9],
                    confirm.fields(row)[2],
                    confirm.fields(row)[6],
                ),
            )
        )
        for row in rows
    ]
    return dates.effective_balance(items) or Decimal("0.00")


def _run_cash_dialog(root, context):
    while True:
        options = [((key,), label, key) for key, label in cash_options(context)]
        print(
            messages.SOLVER_CAUSE_MENU_TITLE.format(
                calc=_money2(context["current"]),
                bank=_money2(context["bank"]),
                diff=_money2(context["diff"]),
            )
        )
        key = cli.choose(options, exit_label=messages.MENU_BACK)
        if key is None:
            return 1
        if key == "bank_input":
            bank = _ask_decimal(messages.SOLVER_BANK_PROMPT)
            if bank is None:
                return 1
            context = cash_context(
                context["current"],
                bank,
                context["rows"],
                context["model"],
                context["source"],
                context["d_id"],
            )
            if context["diff"] == 0:
                print(messages.SOLVER_MATCH)
                return 0
            continue
        if key == "bonus":
            bonuses = _latest_cashback(context["rows"])
            if bonuses is None:
                bonuses = _ask_decimal(messages.SOLVER_BONUS_PROMPT)
                if bonuses is None:
                    return 1
            plan = plan_bonus_reconciliation(context, bonuses)
            if plan is None:
                print(messages.SOLVER_BONUS_INSUFFICIENT)
                continue
            return run_plan(root, plan)
        if key == "amount":
            orig = context["source"] or correct.choose_fix_row(
                context["rows"], date.today()
            )
            if orig is None:
                continue
            if correct.is_correction(orig):
                print(messages.CORRECT_IS_CORRECTION.format(rid=orig[0]))
                continue
            if (orig[3] or "").strip().upper() not in consumption.MONEY_CORRECTION_TYPES:
                print(messages.CORRECT_BAD_TYPE.format(typ=orig[3]))
                continue
            if correct.has_correction(context["rows"], orig[0]):
                print(messages.CORRECT_ALREADY_FIXED.format(rid=orig[0]))
                continue
            amount = _ask_decimal(messages.SOLVER_AMOUNT_PROMPT)
            if amount is None:
                return 1
            plan = plan_amount_correction(context, orig, amount)
            if plan is None:
                print(messages.SOLVER_AMOUNT_SAME)
                continue
            return run_plan(root, plan)
        if key in ("income", "expense"):
            amount = _ask_decimal(messages.SOLVER_AMOUNT_PROMPT)
            if amount is None:
                return 1
            category = input(messages.SOLVER_CATEGORY_PROMPT).strip()
            plan = plan_missing_operation(context, key, amount, category)
            if plan is None:
                print(messages.SOLVER_AMOUNT_SAME)
                continue
            return run_plan(root, plan)
        if key == "unknown":
            choice = cli.choose(
                (
                    (("отложить",), messages.SOLVER_UNKNOWN_DEFER, "defer"),
                    (("принять",), messages.SOLVER_UNKNOWN_ACCEPT, "accept"),
                ),
                exit_label=messages.MENU_BACK,
            )
            if choice is None:
                return 1
            if choice == "defer":
                return run_plan(root, plan_defer(context))
            print(messages.SOLVER_LAST_RESORT_WARNING)
            return run_plan(root, plan_accept_bank(context))


def _load_model(root):
    path = Path(root) / "data" / "model.json"
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def _consent_now():
    while True:
        raw = input(messages.SOLVER_CONSENT_PROMPT)
        if cli.is_back(raw):
            return False
        choice = cli.resolve_yes_no(raw)
        if choice is not None:
            return choice == "yes"
        print(messages.SOLVER_YES_NO_BAD)


def resolve_new_finding(root, finding, model=None, source=None):
    """Согласие и разбор новой находки до создания записи слоя D."""
    facts = finding.get("_cash_facts")
    if not facts:
        raise ValueError("_cash_facts are required")
    src = Path(root) / "data" / "user_data.md"
    lines = src.read_text(encoding="utf-8").splitlines()
    rows = confirm.journal_rows(lines)
    context = cash_context(
        Decimal(str(facts["current"])),
        Decimal(str(facts["bank"])),
        rows,
        model=model or _load_model(root),
        source=source,
        d_id=None,
    )
    if not _consent_now():
        return run_plan(root, plan_defer(context))
    return _run_cash_dialog(root, context)


def run_balance_check(root, src=None, lines=None, rows=None):
    """Единый сценарий для пункта исправления остатка на счете."""
    if lines is None or rows is None:
        src = Path(root) / "data" / "user_data.md"
        lines = src.read_text(encoding="utf-8").splitlines()
        rows = confirm.journal_rows(lines)
    current = _current_cash(rows)
    bank = _ask_decimal(messages.RECON_BANK_PROMPT)
    if bank is None:
        return 1
    context = cash_context(
        current,
        bank,
        rows,
        model=_load_model(root),
        source=None,
        d_id=None,
    )
    print(messages.RECON_COMPARE_CALC.format(calc=_money2(current)))
    print(
        messages.RECON_COMPARE_BANK.format(
            bank=_money2(bank), diff=_money2(context["diff"])
        )
    )
    if context["diff"] == 0:
        print(messages.SOLVER_MATCH)
        return 0
    return _run_cash_dialog(root, context)


def _record_for_id(records, rid):
    return next((r for r in records if r.get("ID") == rid), None)


def run_problems(root):
    """Единый домен проблем: выбор записи и разбор по ее классу."""
    records = confirm.read_open_d(root)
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
    record = _record_for_id(records, rid)
    if record is None:
        print(messages.PROBLEM_NOT_FOUND.format(rid=rid))
        return 1
    if record.get("Class") != "CASH":
        # workaround: временный старый диалог до подключения адаптеров классов.
        print(messages.SOLVER_LEGACY_CLASS_DIALOG)
        return confirm.run_problems(root)
    src = Path(root) / "data" / "user_data.md"
    lines = src.read_text(encoding="utf-8").splitlines()
    rows = confirm.journal_rows(lines)
    bank = _ask_decimal(messages.SOLVER_BANK_PROMPT)
    if bank is None:
        return 1
    context = cash_context(
        _current_cash(rows),
        bank,
        rows,
        model=_load_model(root),
        source=None,
        d_id=record.get("ID"),
    )
    if context["diff"] == 0:
        print(messages.SOLVER_MATCH)
        return 0
    return _run_cash_dialog(root, context)
