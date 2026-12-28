"""Команда 'досрочка' (Г.2): досрочное погашение кредитов.

Точка входа - подменю домена 'Кредиты' (D-048 (досрочное погашение)): человек гасит
кредит, а не 'делает запись'. Путь записи общий - строку собирает тот же
писарь (entry.build_line), что и в 'записи' и 'исполнено'.
Безопасный максимум - spec:prepay-plan, теми же функциями, что считает дашборд;
превышение - предупреждение с переспросом, запись возможна (решение
D-048 (переспрос "записать?")). Переплата сверх остатка портфеля - записывается как есть.
Факт платежа по кредиту устаряет портфель (spec:debt-freshness): MODEL в STALE.
"""

import csv
import json
from datetime import date
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

import cli
import confirm
import dashboard
import debt
import entry
import messages
import publication
import storage

SOURCE_NAME = "user_data.md"
CATEGORY = "Кредиты"
COMMENT = "досрочное погашение"


def load_tables(root):
    """model.json и три CSV-таблицы из data/.

    Дублирует fing.load_data: prepay не может импортировать fing (тот
    сам импортирует prepay - замкнутый круг). Автоподготовка (Г.1.9)
    гарантирует: к моменту вызова файлы свежие.
    """
    data = root / "data"
    model = json.loads((data / "model.json").read_text(encoding="utf-8"))
    tables = {}
    for name in ("journal", "calendar", "credits"):
        with (data / f"{name}.csv").open(encoding="utf-8") as f:
            tables[name] = list(csv.DictReader(f))
    return model, tables["journal"], tables["calendar"], tables["credits"]


def check_prepay(amount, safe_max):
    """Контроль spec:prepay-plan (чистая функция): True - сумма в пределах
    безопасного максимума; False - превышение, нужно предупреждение."""
    return amount <= safe_max


def build_prepay_line(row_id, day, amount, last_balance, comment=COMMENT):
    """Строка DEBT-факта досрочки в JOURNAL (чистая функция).

    Формат тот же, что у платежа через 'исполнено' (spec:journal-columns): сумма
    положительная, знак - свойство типа, EffCategory '-' (кредитные
    платежи в нормы жизни не входят)."""
    balance = entry.next_balance(last_balance, "-", amount)
    return entry.build_line(
        row_id=row_id,
        day=day,
        sign="-",
        op_type="DEBT",
        category=CATEGORY,
        eff_category="-",
        amount=amount,
        balance=balance,
        comment=comment,
    )


def ask_over_max(amount, safe_max):
    """Переспрос при превышении безопасного максимума (D-038 (переспрос поведением):
    неопознанный ответ не выбрасывает из команды, а спрашивается снова).
    True - записать, False - отмена ([нет] или [выход])."""
    print(
        messages.PREPAY_TOO_MUCH.format(
            max=dashboard.fmt(dashboard.money(safe_max)),
            amount=dashboard.fmt(dashboard.money(amount)),
        )
    )
    while True:
        raw = input(messages.PREPAY_CONFIRM_PROMPT).strip().lower()
        if raw in ("да", "д", "yes", "y"):
            return True
        if raw == "0" or cli.is_back(raw) or raw in ("нет", "н", "no", "n"):
            return False
        print(messages.PREPAY_CONFIRM_BAD)


def _ask_yes_no(prompt):
    """Вопрос Д/Н без умолчания: пустой ввод и мусор переспрашиваются."""
    while True:
        raw = input(prompt)
        if cli.is_back(raw):
            return False
        ans = cli.resolve_yes_no(raw)
        if ans == "yes":
            return True
        if ans == "no":
            return False
        print(messages.YES_NO_BAD)


def _ask_fact_amount(prompt, safe_max):
    """Факт списания банка: Decimal, 0 или пропустить - пропуск шага, выход - отмена."""
    while True:
        raw = input(prompt)
        if cli.is_back(raw):
            return None
        if raw.strip().lower() == "пропустить":
            return Decimal("0")
        try:
            value = Decimal(raw.strip().replace(",", "."))
        except InvalidOperation:
            print(messages.NOT_A_NUMBER.format(raw=raw))
            continue
        if not value.is_finite():
            print(messages.NOT_A_NUMBER.format(raw=raw))
            continue
        if value < 0:
            print(messages.PREPAY_FACT_NEGATIVE)
            continue
        if value == 0:
            return Decimal("0")
        amount = value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        if not check_prepay(amount, safe_max) and not ask_over_max(amount, safe_max):
            continue
        return amount


def _prepay_journal_rows(lines):
    """Строки таблицы журнала (## 1.) без фильтра по префиксу ID.

    Общий confirm.journal_rows берет только ID на A-; для расчета цепочки
    остатка и следующего ID учитываются все строки таблицы журнала."""
    rows = []
    in_j = False
    for line in lines:
        t = line.strip()
        if t.startswith("## "):
            in_j = t.startswith("## 1.")
            continue
        if in_j and t.startswith("|"):
            cells = [c.strip() for c in t.strip("|").split("|")]
            if (
                cells
                and cells[0]
                and cells[0] != "ID"
                and not set(cells[0]) <= set("-: ")
            ):
                rows.append(line)
    return rows


def _remove_prepay_conf(lines, target_day):
    """Убрать строку CONF кассы на дату внесения перед записью DEBT.

    Признак - дата target_day и (ID на -CONF или тип INFO balance_confirmation)."""
    iso = target_day.isoformat()
    out = []
    for line in lines:
        if line.strip().startswith("|"):
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if len(cells) >= 5 and cells[1] == iso:
                is_conf = cells[0].endswith("-CONF") or (
                    cells[3] == "INFO" and "balance_confirmation" in cells[4]
                )
                if is_conf:
                    continue
        out.append(line)
    return out


def _journal_insert_index(lines):
    """Позиция вставки новой строки после последней строки журнала."""
    insert_pos = len(lines)
    in_j = False
    found = False
    for i, line in enumerate(lines):
        t = line.strip()
        if t.startswith("## "):
            if in_j:
                break
            in_j = t.startswith("## 1.")
            continue
        if in_j and t.startswith("|"):
            cells = [c.strip() for c in t.strip("|").split("|")]
            if (
                cells
                and cells[0]
                and cells[0] != "ID"
                and not set(cells[0]) <= set("-: ")
            ):
                insert_pos = i + 1
                found = True
    return insert_pos if found else len(lines)


def _replace_credit_balances(lines, paid_by_no):
    """Уменьшить Balance активных кредитов на факт банка, не ниже нуля."""
    in_credits = False
    for i, line in enumerate(lines):
        s = line.strip()
        if s.startswith("## "):
            in_credits = s.startswith("## 2.")
            continue
        if not in_credits or not s.startswith("|"):
            continue
        parts = line.split("|")
        if len(parts) < 4:
            continue
        no = parts[1].strip()
        if no not in paid_by_no or not no or set(no) <= set("-: "):
            continue
        try:
            old_body = Decimal(parts[2].strip())
        except InvalidOperation:
            continue
        new_body = max(Decimal("0"), old_body - paid_by_no[no]).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )
        parts[2] = f"{new_body}"
        lines[i] = "|".join(parts)
    return lines


def run(root):
    """Команда досрочного погашения: план, факт списания банка, запись и сверка."""
    src = root / "data" / SOURCE_NAME
    if not src.exists():
        print(messages.SOURCE_NOT_FOUND)
        return 1

    model, journal_csv, calendar_csv, credits_csv = load_tables(root)
    open_d = confirm.read_open_d(root)
    ctx = dashboard.gather(model, journal_csv, calendar_csv, credits_csv, open_d)
    gate = dashboard.first_failed_gate(
        model, ctx["em_active"], ctx["horizon"].incomplete, ctx["open_d"]
    )
    if gate is not None:
        print(
            dashboard.blocker_advice(
                gate, ctx["h_emergency"], ctx["horizon"], ctx["open_d"]
            )
            or messages.PREPAY_BLOCKED_EMERGENCY
        )
        return 1

    view = dashboard.print_prepay_block(ctx, model)
    if view["counter"] <= 0 or not view["steps"]:
        return 1

    if not _ask_yes_no(messages.PREPAY_PLAN_CONFIRM_PROMPT):
        print(messages.PREPAY_CANCELLED)
        return 1

    print(messages.PREPAY_BANK_FACT_INTRO)
    facts = []
    safe_max = dashboard.money(view["counter"])
    for step in view["steps"]:
        if step["full_close"]:
            prompt = messages.PREPAY_FACT_PROMPT_FULL.format(
                name=step["name"],
                est=dashboard.fmt(dashboard.money(step["payoff_est"])),
                tol=int(step["tol"].quantize(Decimal("1"), rounding=ROUND_HALF_UP)),
            )
        else:
            prompt = messages.PREPAY_FACT_PROMPT_PART.format(
                name=step["name"],
                est=dashboard.fmt(dashboard.money(step["amount"])),
            )
        amount = _ask_fact_amount(prompt, safe_max)
        if amount is None:
            print(messages.PREPAY_CANCELLED)
            return 1
        if amount > 0:
            facts.append((step, amount))

    if not facts:
        print(messages.PREPAY_CANCELLED)
        return 1

    target_day = view["target_day"]
    print(messages.PREPAY_FACT_SUMMARY_HEADER)
    for step, amount in facts:
        print(
            messages.PREPAY_FACT_SUMMARY_LINE.format(
                name=step["name"],
                amount=dashboard.fmt(dashboard.money(amount)),
                date=f"{target_day:%d.%m.%Y}",
            )
        )
    if not _ask_yes_no(messages.PREPAY_FACT_CONFIRM_PROMPT):
        print(messages.PREPAY_CANCELLED)
        return 1

    lines = src.read_text(encoding="utf-8").splitlines()
    lines = _remove_prepay_conf(lines, target_day)
    journal = _prepay_journal_rows(lines)
    insert_pos = _journal_insert_index(lines)
    running_balance = entry.last_balance(journal)
    if running_balance == "" or running_balance is None:
        running_balance = "0.00"

    for step, amount in facts:
        row_id = entry.next_id(journal, target_day)
        fact_line = build_prepay_line(
            row_id,
            target_day.isoformat(),
            amount,
            running_balance,
            comment=f"{COMMENT}: {step['name']}",
        )
        lines.insert(insert_pos, fact_line)
        insert_pos += 1
        journal = _prepay_journal_rows(lines)
        running_balance = [
            c.strip() for c in fact_line.strip().strip("|").split("|")
        ][9]

    paid_by_no = {}
    for step, amount in facts:
        paid_by_no[step["name"]] = paid_by_no.get(step["name"], Decimal("0")) + amount
    _replace_credit_balances(lines, paid_by_no)
    lines = debt.set_freshness(lines, "STALE")
    storage.write_atomic(src, lines)
    rc = publication.publish(root)
    if rc == 0:
        print(messages.PREPAY_DONE_LINE_1)
        print(messages.PREPAY_DONE_LINE_2)
    return rc
