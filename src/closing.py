"""Команда закрытия месяца (spec:monthly-rollover): применение плана rollover.close_plan.
Расчет живет в rollover.py и остается чистым; здесь только ввод-вывод:
чтение исходника, экран плана, подтверждение, запись через райтеров.
Отказ до записи: страж полноты месяца останавливает очередь, и ничего
не пишется. В журнал не пишется ничего - открытие нового месяца
выводится из цепочки остатков.
"""

from decimal import Decimal
from pathlib import Path

import cli
import confirm
import consumption
import convert_user
import dates
import debt
import messages
import publication
import rollover
import storage
from dashboard import fmt, money

SOURCE_NAME = "user_data.md"


def _source_field(target_key):
    """Имя поля исходника по ключу model.json: договор полей один,
    берем его из карты конвертера, а не дублируем здесь.
    None - поля в карте нет (расхождение договора).
    """
    for source, target in convert_user.PARAM_MAP.items():
        if target == target_key:
            return source
    return None


def _status_ru(status):
    return messages.NORM_STATUS_RU.get(status, status)


def _show_plan(plan):
    print(messages.CLOSE_PLAN_TITLE)
    for closure in plan.closures:
        print(
            messages.CLOSE_PLAN_MONTH.format(
                ym=closure.ym, status=_status_ru(closure.status)
            )
        )
        for component in consumption.COMPONENTS:
            print(
                messages.CLOSE_PLAN_LINE.format(
                    component=consumption.LABELS[component],
                    fact=fmt(money(closure.fact[component])),
                    delta=fmt(money(closure.delta[component])),
                )
            )
        if closure.marks:
            print(messages.CLOSE_PROVISIONAL_TITLE)
            for component in closure.marks:
                print(
                    messages.CLOSE_PROVISIONAL_LINE.format(
                        component=consumption.LABELS[component],
                        mark=messages.LOW_CONFIDENCE,
                    )
                )
    seen = set()
    deviations = []
    for closure in plan.closures:
        for dev in closure.deviations:
            key = (dev.month, dev.component)
            if key not in seen:
                seen.add(key)
                deviations.append(dev)
    if deviations:
        print(messages.CLOSE_DEVIATION_TITLE)
        for dev in deviations:
            print(
                messages.CLOSE_DEVIATION.format(
                    ym=dev.month,
                    component=consumption.LABELS[dev.component],
                    fact=fmt(money(dev.fact)),
                    norm=fmt(money(dev.norm)),
                )
            )
        print(messages.CLOSE_DEVIATION_ADVICE)
    print(messages.CLOSE_NORM_TITLE)
    for component in consumption.COMPONENTS:
        print(
            messages.CLOSE_NORM_LINE.format(
                component=consumption.LABELS[component],
                value=fmt(money(plan.calibration.l_norm[component])),
            )
        )


def _norm_edits(plan):
    """Поручения райтеру параметров: список месяцев и нормы по корзинам.
    Итог нормы - сумма округленных корзин, чтобы файл был согласован
    сам с собой. None - договор полей нарушен, писать нельзя.
    """
    months_field = _source_field("lnorm_completed_full_months")
    total_field = _source_field("l_norm")
    if months_field is None or total_field is None:
        return None
    edits = [("### 4.1", months_field, ",".join(plan.months))]
    total = Decimal("0")
    for component in consumption.COMPONENTS:
        field = _source_field(consumption.L_NORM_KEYS[component])
        if field is None:
            return None
        value = money(plan.calibration.l_norm[component])
        edits.append(("### 4.1", field, str(value)))
        total += value
    edits.append(("### 4.1", total_field, str(money(total))))
    return edits


def run_close_month(root):
    """Закрыть месяца по плану: экран, подтверждение, запись.
    Отказ стража и отмена пользователя не пишут ничего.
    Повторный запуск после полного закрытия - честное 'закрывать нечего'.
    """
    src = Path(root) / "data" / SOURCE_NAME
    if not src.exists():
        print(messages.SOURCE_NOT_FOUND)
        return 1
    text = src.read_text(encoding="utf-8")
    lines = text.splitlines()
    journal, _cal, _cred, params, rollforward, open_d = convert_user.parse_user_data(
        text
    )
    model = convert_user.build_model_json(params, rollforward)
    as_of = dates.data_as_of_date(model, journal)
    plan = rollover.close_plan(journal, open_d, model, as_of)
    if plan.stop:
        for reason in plan.stop:
            print(reason)
        return 1
    if not plan.closures:
        print(messages.CLOSE_NOTHING)
        return 0
    edits = _norm_edits(plan)
    if edits is None:
        print(messages.SOURCE_NOT_FOUND)
        return 1
    _show_plan(plan)
    answer = cli.choose(
        (
            (("да", "yes"), messages.CLOSE_YES, True),
            (("нет", "no"), messages.CLOSE_NO, False),
        ),
        exit_label=messages.MENU_BACK,
    )
    if not answer:
        print(messages.CLOSE_CANCELLED)
        return 1
    lines = debt.apply_edits(lines, edits)
    for closure in plan.closures:
        effect = "; ".join(
            f"{component}={money(closure.delta[component])}"
            for component in consumption.COMPONENTS
        )
        lines = confirm.add_decision(
            lines,
            {
                "Area": "L_norm",
                "Decision": messages.DD_DECISION.format(
                    ym=closure.ym, status=_status_ru(closure.status)
                ),
                "Effect": effect,
            },
            notify=print,
        )
    storage.write_atomic(src, lines)
    print(
        messages.CLOSE_DONE.format(
            months=", ".join(c.ym for c in plan.closures),
            status=_status_ru(plan.calibration.status),
        )
    )
    return publication.publish(root)
