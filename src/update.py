"""Команда 'обнови': bank true-up - сверка остатков долгов с банком
(spec:debt-true-up–8.4, D-043 (ритуал обнови)).

Диалог собирает банковский снимок; вся математика - в чистых функциях
debt.py (D-043 (ритуал обнови): диалог без математики и без знания формата таблиц).
Файл перезаписывается неделимо: полный текст во временный файл → бэкап
копией → os.replace. Ctrl+C в любом месте - отмена, файл не тронут.
"""

from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

import cli
import confirm
import debt
import messages
import plan
import publication
import storage
from dashboard import fmt, money


def _d(iso_date):
    """Дата из файла (2026-10-22) → человеческий вид (22.10.2026)."""
    if not iso_date:
        return "-"
    return date.fromisoformat(iso_date).strftime("%d.%m.%Y")


def _parse_date(raw):
    """Дата из ввода: ГГГГ-ММ-ДД или дд.мм.гггг → ISO внутреннего формата.
    Не дата - ValueError, звонит тот, кто спрашивал."""
    try:
        return date.fromisoformat(raw).isoformat()
    except ValueError:
        return datetime.strptime(raw, "%d.%m.%Y").date().isoformat()


def _ask_money(prompt, bad_message, allow_empty=False, empty_value=None):
    """Спросить конечную неотрицательную сумму, пока не введут число.

    Пустой Enter - только если разрешен (тогда вернется empty_value).
    Запятая и пробелы - простим. Отрицательное и неконечное (NaN, Infinity)
    отвергаем с переспросом: quantize дальше по потоку не должен их видеть.
    """
    while True:
        raw = input(prompt).strip().replace(",", ".").replace(" ", "")
        if not raw and allow_empty:
            return empty_value
        try:
            value = Decimal(raw)
            if not value.is_finite() or value < 0:
                raise InvalidOperation
        except InvalidOperation:
            print(bad_message)
            continue
        return value


def _ask_date(prompt, bad_message, default=None, must_be_after=None):
    """Спросить дату (дд.мм.гггг или ГГГГ-ММ-ДД), пока не введут; пустой Enter - default."""
    while True:
        raw = input(prompt).strip()
        if not raw and default is not None:
            value = default
            break
        try:
            value = _parse_date(raw)
        except ValueError:
            print(bad_message)
            continue
        if must_be_after is not None and value <= must_be_after:
            print(bad_message)
            continue
        break
    print(messages.UPDATE_ACCEPTED.format(value=_d(value)))
    return value


def _ask_next_payment_date(credit, fallback=None):
    """Дата следующего платежа: Enter - дата из файла, если она строго
    впереди; день платежа и прошедшие - сдвиг на месяц вперед, до
    ближайшей будущей (репетиция Г.3: предложение не должно скачить
    через ближайший месяц)."""
    stored = credit.next_payment_date or fallback
    today = date.today().isoformat()
    if stored and stored > today:
        proposal = stored
    elif stored:
        proposal = debt.next_monthly_date(stored)
        while proposal < today:
            proposal = debt.next_monthly_date(proposal)
    else:
        proposal = today
    while True:
        raw = input(
            messages.UPDATE_NEXT_DATE_PROMPT.format(no=credit.no, proposal=_d(proposal))
        ).strip()
        if not raw:
            value = proposal
            break
        try:
            value = _parse_date(raw)
        except ValueError:
            print(messages.UPDATE_NEXT_DATE_BAD)
            continue
        break
    print(messages.UPDATE_ACCEPTED.format(value=_d(value)))
    return value


def _apply_updates(lines, updates):
    """Переписать остатки и даты по кредитам (писарь-картотекарь)."""
    result = lines
    for credit, balance, next_date in updates:
        result = debt.update_credit(
            result, credit.no, balance=str(money(balance)), next_payment_date=next_date
        )
    return result


def _publish(root, src, lines):
    """Записать исходник неделимо, затем опубликовать свежие данные."""
    storage.write_atomic(src, lines)
    return publication.publish(root)


def _review_updates(updates, next_date_fallback=None):
    """экран сверки: показать введенное и дать исправить до записи.

    возвращает (updates, new_total). команда 0 - отмена: поднимаем тот же
    сигнал, что и ctrl+c; его ловит страж run_update, файл не тронут.
    """
    while True:
        print(messages.UPDATE_REVIEW_HEADER)
        for credit, balance, next_date in updates:
            print(
                messages.UPDATE_REVIEW_LINE.format(
                    no=credit.no,
                    balance=fmt(money(balance)),
                    next_date=_d(next_date),
                )
            )
        total = sum((b for _, b, _ in updates), Decimal("0.00"))
        print(messages.UPDATE_REVIEW_TOTAL.format(total=fmt(money(total))))
        print(messages.UPDATE_REVIEW_OPTIONS)
        raw = input(messages.COMMAND_PROMPT).strip()
        if raw == "1":
            return updates, total
        if raw == "0":
            raise KeyboardInterrupt
        if raw == "2":
            no = input(messages.UPDATE_REVIEW_WHICH).strip()
            for i, (credit, _, _) in enumerate(updates):
                if credit.no == no:
                    balance = _ask_money(
                        messages.UPDATE_BALANCE_PROMPT.format(
                            no=credit.no,
                            balance=fmt(money(Decimal(credit.balance))),
                        ),
                        messages.UPDATE_BALANCE_BAD,
                    )
                    updates[i] = (
                        credit,
                        balance,
                        _ask_next_payment_date(credit, next_date_fallback),
                    )
                    break
            else:
                print(messages.UPDATE_REVIEW_NO_SUCH)
        else:
            print(messages.UPDATE_REVIEW_BAD)


def _ask_interest(
    prev_total, basis, window_total, new_total, estimate, prev_as_of, snap
):
    """Проценты за период сверки.

    Явный ввод - независимое утверждение пользователя: сверка против
    него, несходимость - честная запись в журнал проблем. Enter - 'не
    знаю': проценты выводятся из введенных остатков (roll-forward с
    нулевыми процентами) и требуют подтверждения."""
    while True:
        interest = _ask_money(
            messages.UPDATE_INTEREST_PROMPT.format(
                as_of=_d(prev_as_of),
                new=_d(snap),
                estimate=fmt(money(estimate)),
            ),
            messages.UPDATE_INTEREST_BAD,
            allow_empty=True,
            empty_value=None,
        )
        if interest is not None:
            return interest
        zero = debt.roll_forward(
            str(prev_total),
            basis,
            str(window_total),
            "0.00",
            "0.00",
            "0.00",
            str(money(new_total)),
        )
        implied = money(new_total - zero.expected)
        print(
            messages.UPDATE_INTEREST_DERIVED.format(
                implied=fmt(implied), estimate=fmt(money(estimate))
            )
        )
        answer = input(messages.UPDATE_INTEREST_DERIVED_CONFIRM).strip().lower()
        if answer in ("да", "д", "yes", "y"):
            return implied
        # 'нет' - возврат к явному вводу


def _run_update(root):
    src = Path(root) / "data" / "user_data.md"
    lines = src.read_text(encoding="utf-8").splitlines()

    freshness = debt.get_param(lines, "### 4.1", "DebtFreshness")
    prev_as_of = debt.get_param(lines, "### 4.1", "DebtAsOfDate")
    if freshness != "STALE":
        print(messages.UPDATE_ALREADY_FRESH.format(as_of=_d(prev_as_of)))
        return 0

    print(messages.UPDATE_INTRO.format(as_of=_d(prev_as_of)))

    today = date.today().isoformat()
    snap = _ask_date(
        messages.UPDATE_DATE_PROMPT.format(today=_d(today)),
        messages.UPDATE_DATE_BAD.format(as_of=_d(prev_as_of)),
        default=today,
        must_be_after=prev_as_of,
    )

    # дефолт даты следующего платежа при пустом поле кредита - последняя
    # известная агрегатная дата из MODEL (пишется каждой FRESH-сверкой)
    next_date_fallback = debt.get_param(
        lines, "### 4.1", "DebtAggregateNextPaymentDate"
    )
    updates = []
    for credit in debt.active_credits(lines):
        balance = _ask_money(
            messages.UPDATE_BALANCE_PROMPT.format(
                no=credit.no,
                balance=fmt(money(Decimal(credit.balance))),
            ),
            messages.UPDATE_BALANCE_BAD,
        )
        updates.append(
            (credit, balance, _ask_next_payment_date(credit, next_date_fallback))
        )
    updates, new_total = _review_updates(updates, next_date_fallback)

    if prev_as_of is None:
        # Первый снимок в жизни файла: сверять не с чем - запоминаем.
        print(messages.UPDATE_FIRST_SNAPSHOT)
        lines2 = _apply_updates(lines, updates)
        lines2 = debt.apply_edits(
            lines2,
            [
                ("### 4.1", "DebtFreshness", "FRESH"),
                ("### 4.1", "DebtAsOfDate", snap),
                ("### 4.4", "DebtPreviousBalance", str(money(new_total))),
                ("### 4.4", "DebtPreviousBalanceBasis", "AFTER_PAYMENT"),
                ("### 4.4", "DebtPreviousBalanceDate", snap),
            ],
        )
        # первый снимок тоже подтверждает остатки по кредитам (spec:debt-true-up):
        # без user_data.md MODEL 4.5 досрочка осталась бы разрешена без per-loan payoff
        lines2 = debt.payoff_confirmations_edit(lines2, snap)
        return _publish(root, src, lines2)

    estimate = debt.estimate_interest(lines, prev_as_of, snap)

    entries = debt.journal_entries(lines)
    window = debt.payments_in_window(entries, prev_as_of, snap)
    prev_total = debt.active_credit_sum(lines)
    # Базис выводим из окна, не из архива: платеж окна моложе прежнего
    # снимка → его нет в остатке → вычитаем (BEFORE_PAYMENT). Хранимое
    # значение в user_data.md MODEL 4.4 описывает прошлый цикл, на расчет не влияет (D-044 (базис из окна)).
    basis = "BEFORE_PAYMENT" if window.count > 0 else "AFTER_PAYMENT"
    interest = _ask_interest(
        prev_total, basis, window.total, new_total, estimate, prev_as_of, snap
    )
    print(messages.UPDATE_ACCEPTED.format(value=fmt(money(interest))))

    if prev_as_of == snap:
        span = f"за {_d(snap)}"
    else:
        span = f"в диапазоне {_d(prev_as_of)} - {_d(snap)}"
    if window.count > 0:
        print(
            messages.UPDATE_PAYMENTS_FOUND.format(
                span=span, amount=fmt(money(window.total))
            )
        )
    else:
        print(messages.UPDATE_PAYMENTS_NONE.format(span=span))
    result = debt.roll_forward(
        str(prev_total),
        basis,
        str(window.total),
        str(money(interest)),
        "0.00",
        "0.00",
        str(money(new_total)),
    )

    if result.freshness == "FRESH":
        lines2 = _apply_updates(lines, updates)
        lines2 = debt.apply_edits(
            lines2,
            [
                ("### 4.1", "DebtFreshness", "FRESH"),
                ("### 4.1", "DebtAsOfDate", snap),
                ("### 4.4", "DebtPreviousBalance", str(money(new_total))),
                ("### 4.4", "DebtPreviousBalanceBasis", basis),
                ("### 4.4", "DebtPreviousBalanceDate", snap),
                ("### 4.4", "DebtLastPaymentAmount", str(money(window.total))),
                ("### 4.4", "DebtLastPaymentDate", window.last_date or ""),
                ("### 4.4", "DebtEstimatedInterest", str(money(interest))),
                ("### 4.4", "DebtFeesCapitalized", "0.00"),
                ("### 4.4", "DebtNewDraws", "0.00"),
                ("### 4.4", "DebtBankTotalBalance", str(money(new_total))),
                ("### 4.4", "DebtBankTotalBalanceDate", snap),
                ("### 4.4", "DebtRollForwardResult", "FRESH"),
            ],
        )
        # Г.3: следующий платеж - в календарь (только при FRESH, без дублей)
        agg = debt.aggregate_payment(lines2)
        if agg.date is not None:
            if not plan.has_live_plan(lines2, agg.date, debt.AGGREGATE_EVENT):
                flag = plan.ask_flag("DEBT", "PLANNED")  # порядок внутри дня
                new_line = plan.build_plan_line(
                    agg.date,
                    debt.AGGREGATE_EVENT,
                    agg.total,
                    "DEBT",
                    "PLANNED",
                    flag=flag,
                    comment=f"создано автоматически после обновления данных от {_d(snap)}",
                )
                lines2 = plan.add_plan_line(lines2, new_line)
                print(messages.UPDATE_PLAN_ADDED)
                print(f"  {new_line.strip()}")
            # агрегат MODEL = подтвержденные банком числа (чинит дрейф даты)
            # якорь ### 4.1: параметры живут в главной таблице MODEL, запись
            # в ### 4.3 плодила дубль поля (трофей репетиции 18.11)
            lines2 = debt.apply_edits(
                lines2,
                [
                    ("### 4.1", "DebtAggregateNextPaymentDate", agg.date),
                    ("### 4.1", "DebtAggregateMonthlyPayment", str(money(agg.total))),
                ],
            )
        # Приоритеты: выгодный порядок предлагаем, по подтверждении пишем
        suggested = debt.suggested_priority_order(lines2)
        suggested_names = [no for no, _, _ in suggested]
        if suggested_names != debt.current_priority_order(lines2):
            print(messages.PRIORITY_PROPOSAL_HEADER)
            for n, (no, rate, balance) in enumerate(suggested, start=1):
                rate_text = f"{rate}%" if rate is not None else "неизвестна"
                print(
                    messages.PRIORITY_PROPOSAL_LINE.format(
                        n=n, name=no, rate=rate_text, balance=fmt(money(balance))
                    )
                )
            while True:
                raw = input(messages.PRIORITY_CONFIRM_PROMPT).strip().lower()
                if raw in ("да", "д", "yes", "y"):
                    lines2 = debt.apply_priority_order(lines2, suggested_names)
                    print(messages.PRIORITY_ASSIGNED)
                    break
                if raw in ("нет", "н", "no", "n"):
                    print(messages.PRIORITY_DECLINED)
                    break
                print(messages.PRIORITY_CONFIRM_BAD)
        # per-loan payoff подтвержден сверкой (spec:debt-true-up): user_data.md MODEL 4.5 по актуальным кредитам
        lines2 = debt.payoff_confirmations_edit(lines2, snap)
        print(
            messages.UPDATE_FRESH.format(
                diff=fmt(money(result.difference)),
                tolerance=fmt(money(result.tolerance)),
            )
        )
    else:
        audit = "; ".join(
            [
                "roll-forward",
                f"previous={money(prev_total)}",
                f"basis={basis}",
                f"payment={money(window.total)}",
                f"interest={money(interest)}",
                f"expected={money(result.expected)}",
                f"bank={money(new_total)}",
                f"difference={money(result.difference)}",
                f"tolerance={money(result.tolerance)}",
            ]
        )
        lines2 = debt.add_d_record(
            lines,
            {
                "Opened": snap,
                "Event": audit,
                "Class": "DEBT",
                "Severity": "MEDIUM",
                "Status": "OPEN",
                "Action": "проверить остатки и проценты, затем повторить 'обнови'",
                "Due": "",
                "Resolution": "",
            },
        )
        print(
            messages.UPDATE_STALE.format(
                diff=fmt(money(result.difference)),
                tolerance=fmt(money(result.tolerance)),
            )
        )

    return _publish(root, src, lines2)


def _run_fix_balance(root):
    """Г.8: точечная правка остатка кредита без полной сверки.

    После правки DebtFreshness -> STALE: исправленное число не привязано
    к дате сверки, FRESH-валидация против банковского снимка начнет врать.
    """
    src = Path(root) / "data" / "user_data.md"
    lines = src.read_text(encoding="utf-8").splitlines()
    credits = debt.active_credits(lines)
    print(messages.EDIT_BALANCE_TITLE)
    for num, credit in enumerate(credits, start=1):
        print(
            messages.EDIT_BALANCE_LIST.format(
                num=num,
                name=credit.no,
                balance=fmt(money(Decimal(credit.balance))),
            )
        )
    while True:
        raw = input(messages.EDIT_BALANCE_PICK).strip().lower()
        if not raw or cli.is_back(raw):
            return 0
        try:
            num = int(raw)
        except ValueError:
            num = 0
        if 1 <= num <= len(credits):
            break
        print(messages.EDIT_BALANCE_PICK_BAD)
    credit = credits[num - 1]
    prompt = messages.EDIT_BALANCE_PROMPT.format(
        no=credit.no, balance=fmt(money(Decimal(credit.balance)))
    )
    value = _ask_money(prompt, messages.UPDATE_BALANCE_BAD)
    new_balance = money(value)
    lines = debt.update_credit(lines, credit.no, balance=str(new_balance))
    lines = debt.set_freshness(lines, "STALE")
    storage.write_atomic(src, lines)
    print(messages.UPDATE_ACCEPTED.format(value=fmt(money(new_balance))))
    return publication.publish(root)


def run_fix_balance(root):
    """Обертка-страж: Ctrl+C - вежливая отмена, файл цел."""
    try:
        return _run_fix_balance(root)
    except KeyboardInterrupt:
        print()
        print(messages.UPDATE_ABORTED)
        return 1


def run_update(root):
    """Обертка-страж: Ctrl+C в любом месте - вежливая отмена, файл цел."""
    try:
        return _run_update(root)
    except KeyboardInterrupt:
        print()
        print(messages.UPDATE_ABORTED)
        return 1
