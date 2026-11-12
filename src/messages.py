"""Все пользовательские строки программы живут здесь — в одном месте.

Имена констант (ключи) — английские: их использует код, они не меняются.
Значения — русские: их видит пользователь. Смена языка = правка этого файла.
"""

# --- Общие даты ---
DATA_AS_OF = "Дата среза данных"
FORECAST_START = "Первый день прогноза"
LATEST_BALANCE = "Последний подтверждённый остаток"
HORIZON = "Горизонт"

# --- Таблица прогноза ---
DAYS_WITH_EVENTS = "Дни с событиями или внутридневной просадкой"
DAY_OPEN = "открытие"
DAY_AFTER_SCHEDULED = "после плановых"
DAY_CLOSE = "закрытие"
DAY_MIN = "минимум дня"
WORST_DATE = "Худший день"
CLOSING_BALANCE = "Остаток на конец горизонта"

# --- Самопроверка §10.7 ---
RESIDUAL_CLOSING = "Арифметический остаток (закрытие)"
RESIDUAL_WORST = "Арифметический остаток (худший день)"
SELF_CHECK = "Самопроверка"
PASS = "PASS"
FAIL = "FAIL"

# --- Потребление ---
FORECAST_WINDOW = "Окно прогноза"
CONFIDENCE_BUFFER = "Буфер доверия"
ACTIVE_PREPAID = "Активные prepaid-позиции"
TOTAL_LIVING_NEED = "Суммарная живая потребность за горизонт"

# --- Остаток по норме (§14.2) ---
REMAINING_NORM_TITLE = "Остаток по норме до конца месяца"
CONSUMED = "потреблено"
REMAINING = "осталось"
REMAINING_TOTAL = "Итого по норме"
DAILY_EQUIVALENT = "в день до конца месяца"
OVERDRAFT_DAYS = "Дней в минусе"

# --- Аварийный режим (§11) ---
EMERGENCY = "Аварийный режим"
EMERGENCY_ACTIVE = "активен"
EMERGENCY_INACTIVE = "не активен"
AVAILABLE_CASH = "AvailableCash"
CURRENT_FLOOR = "Current_Floor"
NEXT_INCOME = "Ближайший доход"
H_EMERGENCY = "Горизонт аварии (H_emergency)"
SEGMENTS_TITLE = "Аварийные сегменты"
SEG_CAP_FLOOR = "лимит (₽/день, вниз до 1 ₽)"
SEG_CAP_EXACT = "точный лимит"
SEG_DAYS = "дней"
SEG_BUDGET = "бюджет сегмента"
SEG_BASELINE = "базовая норма сегмента"
SEG_BASIS = "основание резерва"
SEG_STATUS = "статус"
SEG_CASH_AFTER = "остаток после сегмента"
SIM_TITLE = "Проверка solvency (§11.3.1)"
SIM_MIN_SCHED = "мин. cash_after_scheduled"
SIM_MIN_DAY = "мин. day_min"
SIM_PASSED = "пройдена"
SIM_FAILED = "НЕ пройдена"

# --- Дашборд (§14) ---
STATUS_DATA = "Статус данных"
CONFIG_MASTER = "Config status: CANONICAL_MASTER"
FREE_MONEY = "Свободные деньги"
PILLOW_WORST_LABEL = "Прогноз на худший день"
WORST_DAY_LABEL = "Худший день"
FLOOR_CURRENT = "Подушка накопительная"
FLOOR_CRITICAL = "Подушка минимально допустимая"
FLOOR_TARGET = "Подушка оптимальная"
DEBT_DATA = "Данные о долгах"
DEBT_FRESH = "свежие"
DEBT_STALE = "Устарели"
PREPAY_STATUS = "Досрочное погашение"
PREPAY_YES = "доступно"
PREPAY_NO = "не сейчас"
PREPAY_FROZEN = "заморожено"
MAX_PREPAY = "Сколько максимум можно погасить досрочно"
PREPAY_BLOCKER = "Что мешает досрочному погашению кредитов"
BLOCKER_NONE = "—"
GATE_HG01 = "HG-01 (данные о долгах устарели)"
GATE_HG02 = "HG-02 (balance_scope не подтверждён)"
GATE_HG05 = "HG-05 (аварийный режим активен)"
EMERGENCY_LIMIT = "Аварийный лимит"
EMERGENCY_DS14 = (
    "H_emergency = {d}; сегментов: {n} (expected {n2}); "
    "boundary audit: {a}; solvency proof: {p}"
)
DAILY_NORM_FOOTER = "Норма дня с запасом"
DAYS_TO_MONTH_END = "Дней до конца месяца"
BONUS_LINE = "Бонусный счёт справочно"
NOT_RUBLES = "Не рубли"
ARITH_FOOTER = "Арифметическая сходимость"
DS06_NOT_REQUIRED = "DS-06 not required"
TRAJ_OPEN = "cash_open"
TRAJ_EARLY = "cash_after_early_income"
TRAJ_SCHED = "cash_after_scheduled"
TRAJ_REG = "cash_after_regular_income"
TRAJ_DEF = "cash_after_deferred"
TRAJ_CLOSE = "cash_close"
TRAJ_MIN = "day_min"
MONTHS = (
    "",
    "январь",
    "февраль",
    "март",
    "апрель",
    "май",
    "июнь",
    "июль",
    "август",
    "сентябрь",
    "октябрь",
    "ноябрь",
    "декабрь",
)

# --- Полный доклад (§14.2) ---
SECTION_MONEY = "Деньги"
SECTION_LIVING = "Расходы на жизнь"
SECTION_PILLOW = "Подушка безопасности"
SECTION_FORECAST = "Прогноз"
SECTION_DEBT = "Долги"
SECTION_PROBLEMS = "Проблемы"
BANK_BALANCE = "Остаток на счёте, как в банке"
BALANCE_DATE = "Дата остатка"
COMMITTED = "Зарезервировано"
L_NORM_MONTH = "Средний расход на жизнь за месяц"
NORM_STATUS = "Статус нормы"
LOW_CONFIDENCE = "low-confidence"
CALIBRATED = "calibrated"
FULL_MONTHS = "Полных месяцев"
DAILY_NORM_BASE = "Норма дня базовая"
DAILY_NORM_SAFE_R = "Норма дня с запасом"
SPENT_MTD = "Потрачено с начала месяца"
REMAINING_NORM_R = "Осталось по норме"
PREPAID_STOCK = "Из нормы на жизнь уже оплачено впрок"
PILLOW_SAFE_R = "Порог для безопасного погашения"
PROJ_MONTH_END = "Прогноз к концу месяца"
PROJ_NEXT_INCOME = "Прогноз к ближайшему доходу"
PROJ_NEXT_DEBT = "Прогноз к ближайшей кредитной регулярке"
CLOSING_BALANCE_R = "Остаток на конец горизонта"
NEXT_INCOME_R = "Ближайший доход"
DAYS_TO_INCOME = "Дней до дохода"
NEXT_MANDATORY = "Ближайший обязательный платёж"
NEXT_DEBT_PAYMENT = "Ближайший кредитный платёж"
DEBT_TOTAL = "Всего осталось платить"
PAYOFF_QUEUE = "Очередь гашения"
HIGH_PROBLEMS = "Проблемы, срочные"
MEDIUM_PROBLEMS = "Проблемы, несрочные"
NO_PROBLEMS = "нет"

# --- CLI (Шаг 7) ---
USAGE = (
    "python3 src/fing.py — главное меню; "
    "python3 src/fing.py "
    "запись|прогноз|подтверди|исполнено|запланируй|статус|удали|доклад|исправь|перекласс|правка"
)
UNKNOWN_COMMAND = "Неизвестная команда: {cmd}"
SOURCE_NOT_FOUND = "Исходник журнала не найден: data/user_data.md"
NOTHING_TO_CONFIRM = "Сегодня уже есть запись в журнале — подтверждать нечего"
ALREADY_CONFIRMED = "Сегодня уже есть CONF-подтверждение: {row_id}"
CONFIRMED_ADDED = "Подтверждение записано в исходник:"

# --- Главное меню и цифровые развилки (Б.10) ---
COMMAND_PROMPT = "Команда: "
MENU_ENTRY = "Записать операцию"
MENU_FORECAST = "Прогноз"
MENU_REPORT = "Доклад"
MENU_PLAN = "Запланировать событие"
MENU_CONSUME = "Исполнить план"
MENU_CONFIRM = "Подтвердить: операций не было"
MENU_FIX = "Исправить или удалить"
MENU_FIX_ENTRY = "Исправить запись"
MENU_FIX_RECLASS = "Переклассифицировать запись"
MENU_FIX_STATUS = "Сменить статус плана"
MENU_FIX_DELETE = "Удалить запись календаря"
MENU_HELP = "Справка"
MENU_EXIT = "Выход"
MENU_BACK = "Назад"
INTERRUPTED = "Отменено"
CONF_REPLACED = "Подтверждение «операций не было» за сегодня заменено реальной записью:"
ENTRY_TYPE_EXPENSE = "Расход"
ENTRY_TYPE_INCOME = "Доход"
ENTRY_TYPE_PERIOD = "Покупка на период"
ENTRY_TYPE_ESSENT = "Обязательный платёж"
ENTRY_TYPE_ONEOFF = "Разовая трата"
ENTRY_TYPE_BONUS = "Бонусный счёт"
PLAN_TYPE_DEBT = "Кредит"
PLAN_TYPE_OTHER = "Другое событие"
LIFECYCLE_PLANNED_OPT = "Планируется"
LIFECYCLE_CONFIRMED_OPT = "Подтверждаю"
LIFECYCLE_TENTATIVE_OPT = "Ориентировочно"
LIFECYCLE_CANCELLED_OPT = "Отменено"
ORDER_TITLE = "Порядок внутри дня:"
ORDER_DEFAULT_EXPENSE = "По умолчанию"
ORDER_AFTER_INCOME = "После поступления дохода"
ORDER_DEFAULT_INCOME = "После обязательных платежей (по умолчанию)"
ORDER_BEFORE_DEBTS = "До обязательных платежей"
FIX_WHAT_SUM = "Сумма"
FIX_WHAT_PERIOD = "Период"
FIX_WHAT_UNKNOWN = "Не распознан выбор: {raw} — 1 (сумма) или 2 (период)"
DUP_INCOME_OTHER = "Это другой доход"
DUP_INCOME_DUP = "Это дубль"
HELP_TEXT = """FING — личный финансовый сервис.

Запуск:
  python3 src/fing.py          главное меню (или ./service.sh)
  python3 src/fing.py КОМАНДА  одна команда, без меню

Команды:
  запись       записать операцию: расход, доход, покупка на период,
               обязательный платёж, разовая трата, бонусный счёт
  прогноз      деньги до дохода: конверты, худший день, аварийный режим
  доклад       полная картина: прогноз + жизнь месяца + что дальше + долги
  запланируй   событие в календаре: доход, обязательный платёж, кредит,
               другое событие
  исполнено    исполнить запланированное: факт в журнал, план закрыт
  подтверди    подтвердить: операций не было
  правка       исправить запись, переклассифицировать, сменить статус,
               удалить запись календаря
  справка      эта справка

В любой развилке отвечай цифрой + Enter; слова-алиасы тоже работают.
Выход из меню: 0 или Ctrl+C."""

# --- Команда «запись» (Шаг 8) ---
AMOUNT_PROMPT = "Сумма расхода (руб): "
NOT_A_NUMBER = "Это не число: {raw}"
AMOUNT_NOT_POSITIVE = "Сумма должна быть больше нуля"
CATEGORY_PROMPT = "Категория: "
CATEGORY_UNKNOWN = (
    "Категория не опознана по алиасам MODEL — запись отменена. "
    "Проверь написание или добавь алиас в MODEL."
)
COMMENT_PROMPT = "Комментарий (Enter — без комментария): "
BAD_COMMENT = "Комментарий не должен содержать символ |"
ENTRY_ADDED = "Операция записана в исходник:"
ENTRY_REFUSE_AFTER_CONF = (
    "Сегодня уже есть CONF-подтверждение — запись отменена. "
    "Сначала удали CONF-строку за сегодня из исходника."
)
TYPE_PROMPT = "Тип операции (расход/доход/закупка/обязательство/разовая/кэшбэк): "
TYPE_UNKNOWN = "Неизвестный тип: {raw} — выбери цифру из списка или введи слово"
INCOME_CATEGORY_PROMPT = "Источник дохода: "
AMOUNT_INCOME_PROMPT = "Сумма дохода (руб): "
CASHBACK_PROMPT = "Снимок бонусного счёта, ₽ (только число): "
CASHBACK_NEGATIVE = "Снимок не может быть отрицательным"

# --- Команды исправлений §9.7 (А.4.3) ---
CORRECT_ID_PROMPT = "ID исходной строки (A-ГГГГММДД-NN): "
CORRECT_NOT_FOUND = "Строка {rid} не найдена в журнале — исправление отменено"
CORRECT_IS_CORRECTION = (
    "Строка {rid} — сама корректировка; исправлять можно только исходные операции"
)
CORRECT_BAD_TYPE = "Тип {typ} не исправляется (у INFO нет суммы операции)"
CORRECT_AMOUNT_PROMPT = "Правильная сумма (руб): "
CORRECT_SAME_AMOUNT = "Сумма совпадает с исходной — исправление не нужно"
CORRECT_ADDED = "Исправление записано (reverse+new, §9.7):"
RECLASS_ID_PROMPT = "ID исходной строки (только REG/STOCK/RARE): "
RECLASS_BAD_TYPE = "Тип {typ} не переклассифицируется (только REG/STOCK/RARE)"
RECLASS_EFF_PROMPT = "Новая категория (Еда/Хозяйство/Здоровье/Уход): "
RECLASS_EFF_UNKNOWN = "Неизвестная категория: {raw} — введи одну из: {options}"
RECLASS_SAME_EFF = "Категория совпадает с исходной — RECLASS не нужен"
RECLASS_ADDED = "Переклассификация записана (RECLASS, §9.7):"
PERIOD_PROMPT = "Период потребления (например 21d — дни, 12m — месяцы): "
PERIOD_INVALID = (
    "Период не распознан: {raw} — формат: число + d или m (например 21d, 12m)"
)
STOCK_START_PROMPT = "Дата начала (Enter — сегодня, формат ГГГГ-ММ-ДД): "
RARE_START_PROMPT = "Месяц начала (Enter — текущий, формат ГГГГ-ММ): "
START_INVALID = "Некорректная дата: {raw}"
SERVICE_NO_PREPAID = (
    "Категория сервисная (DD-14): запись сохранена, " "но prepaid-рисунок не создастся."
)

# --- Команды календаря (Б.3) ---
CALENDAR_EVENT_PROMPT = "Название события: "
CALENDAR_EVENT_EMPTY = "Название не должно быть пустым"
CALENDAR_TYPE_PROMPT = (
    "Тип (доход/зарплата/премия; обязательство/ЖКХ/интернет/связь/подписка/"
    "услуги/страховка; кредит; разовая/покупка): "
)
CALENDAR_TYPE_UNKNOWN = (
    "Неизвестный тип: {raw} — например, «ЖКХ», «кредит», «премия», «разовая»"
)
CALENDAR_DATE_PROMPT = "Дата события (ГГГГ-ММ-ДД): "
CALENDAR_DATE_PAST = (
    "Дата {date} ≤ DataAsOfDate ({as_of}): в прошлом планировать нельзя — "
    "событие не попадёт в прогноз. Прошлое закрывается через «исполнено»."
)
CALENDAR_AMOUNT_PROMPT = "Сумма (руб): "
CALENDAR_LIFECYCLE_PROMPT = (
    "Уверенность (Enter — планируется; «подтверждаю»; «ориентировочно»): "
)
CALENDAR_LIFECYCLE_UNKNOWN = (
    "Не распознано: {raw} — «подтверждаю», «планируется» или «ориентировочно»"
)
CALENDAR_FLAG_PROMPT = (
    "Внутридневной порядок (Enter — по умолчанию; «после дохода»; "
    "«не раньше ГГГГ-ММ-ДД»): "
)
CALENDAR_FLAG_INVALID = "Не распознан порядок: {raw}"
PLAN_ADDED = "Событие записано в календарь:"
CALENDAR_BLOCK_NOT_FOUND = "Блок календаря (## 3. ... ## 4.) не найден в исходнике"
PLAN_DELETE_EMPTY = (
    "В календаре нет удаляемых записей "
    "(CONSUMED не удаляются — это доказательства с JournalRef)"
)
PLAN_DELETE_PROMPT = "Номер записи для удаления: "
PLAN_DELETE_BAD_NUMBER = "Нет такого номера — удаление отменено"
PLAN_DELETED = "Запись удалена из календаря:"

# --- Поиск в календаре (Б.11) ---
SEARCH_PROMPT = "Поиск (пусто — весь список; тип, дата, кусок названия): "
SEARCH_FOUND = "Найдено записей: {n}"
SEARCH_NOTHING = "Ничего не найдено — уточни запрос"

# --- Страж задвоения дохода (Б.3) ---
DUP_INCOME_FOUND = "В календаре уже есть доход с такой же датой и названием:"
DUP_INCOME_PROMPT = "Это другой доход или дубль? (другой/дубль): "
DUP_INCOME_ABORT = "Запись отменена: дубль не создан"
DUP_INCOME_RENAME_PROMPT = "Уточняющее название (должно отличаться от текущего): "
DUP_INCOME_BAD_NAME = (
    "Название пустое, содержит | или совпадает с исходным — запись отменена"
)
DUP_INCOME_BAD_ANSWER = "Ответ не распознан — запись отменена"

# --- Смена статуса плана (Б.3) ---
PLAN_STATUS_EMPTY = (
    "В календаре нет записей со сменяемым статусом "
    "(CONSUMED не изменяются — это доказательства с JournalRef)"
)
PLAN_STATUS_PROMPT = "Номер записи для смены статуса: "
PLAN_STATUS_BAD_NUMBER = "Нет такого номера — изменение отменено"
PLAN_STATUS_LIFECYCLE_PROMPT = (
    "Новый статус («планируется»; «подтверждаю»; «ориентировочно»; «отменено»): "
)
PLAN_STATUS_SAME = "Статус совпадает с текущим — изменение не нужно"
PLAN_STATUS_CHANGED = "Статус записи изменён:"

# --- Свежесть среза (D-024) ---
SNAPSHOT_STALE = (
    "СНИМОК УСТАРЕЛ: последний подтверждённый баланс {as_of}, "
    "неподтверждённых дней: {n}. Официальный прогноз без подтверждения "
    "промежуточных дней запрещён (§5.5) — цифры ниже НЕОФИЦИАЛЬНЫЕ. "
    "Закрой дыры: python3 src/fing.py подтверди"
)

# --- Исполнение плана (Б.4) ---
CONSUME_EMPTY = "Нет записей для исполнения (все планы закрыты или отменены)"
CONSUME_PROMPT = "Номер записи для исполнения: "
CONSUME_BAD_NUMBER = "Нет такого номера — исполнение отменено"
CONSUME_ADDED = "План исполнен: факт в журнале, календарь = CONSUMED:"
DEBT_REAL_AMOUNT_PROMPT = "Сумма по банку, руб (Enter — как в плане, {amount}): "
DEBT_REAL_AMOUNT_BAD = (
    "Это не число: {raw} — введи сумму цифрами или нажми Enter "
    "(тогда возьмём сумму из плана)"
)
DEBT_NOW_STALE = (
    "Долги устарели: досрочное погашение заморожено до обновления данных из банка"
)

# --- Предупреждения и ошибки валидатора (человеческий слой, D-025) ---
VAL_WARN_STALE_DEBT = (
    "Данные о долгах устарели: досрочное погашение заморожено до обновления "
    "данных из банка. Прогноз и доклад продолжают работать."
)
VAL_WARN_OVERDUE_PLAN = (
    "План «{event}» ({date}) уже должен был случиться, но не закрыт — "
    "в прогноз не попадает. Закрой: «исполнено», если деньги прошли; "
    "«статус» → «отменено»; или перенеси дату.{mandatory}"
)
VAL_WARNINGS_HEADER = "Предупреждения:"
VAL_ERR_DOUBLE_ACCOUNTING = (
    "По событию «{event}» в журнале уже есть факт ({rid}), а план всё ещё "
    "открыт — деньги учлись бы дважды. Закрой план командой «исполнено»."
)

# --- Пояснение статуса «ориентировочно» (Б.3.1) ---
TENTATIVE_NOTE = (
    "Внимание: запись «ориентировочно» (TENTATIVE) носит справочный характер — "
    "она не участвует в расчёте прогноза и деньги под неё не бронируются (§5.4, R-DEF-08)."
)
TENTATIVE_LEFT = (
    "Запись переведена из «ориентировочно» — теперь она участвует в расчёте "
    "прогноза, сумма резервируется (R-DEF-08)."
)

# --- Бронь обязательств и риск просрочки (Б.5) ---
OVERDUE_RISK_HEADER = (
    "РИСК ПРОСРОЧКИ: обязательный платёж попадает на день с отрицательной "
    "минимальной кассой — денег может не хватить вовремя"
)
OVERDUE_RISK_LINE = "  {date}: «{event}» {amount} ₽ — минимум дня {day_min} ₽"

# --- Правка периода STOCK (Б.6, D-023) ---
CORRECT_SUM_RULE = (
    "Правь сумму, только если это ошибка записи (опечатка). Если цена или "
    "покупка реально другие — отмени (Ctrl+C) и внеси новую запись "
    "через «запись»."
)
CORRECT_WHAT_PROMPT = "Что исправить (сумма/период): "
CORRECT_WHAT_UNKNOWN = "Не распознано: {raw} — «сумма» или «период»"
CORRECT_PERIOD_PROMPT = (
    "Новая общая длительность покрытия от исходного Start (например 60d): "
)
CORRECT_PERIOD_BAD_STOCK = (
    "Период исправляется только у STOCK в формате Nd; у этой строки: «{raw}»"
)
CORRECT_ALREADY_FIXED = (
    "На строку {rid} уже есть корректировка — повторная правка запрещена "
    "(§9.7: исправляются только исходные операции)"
)
CORRECT_PERIOD_SAME = "Новый период совпадает с текущим — исправление не нужно"
CORRECT_PERIOD_ADDED = "Исправление периода записано (reverse+new, D-023/§9.7):"


# --- Человеческий слой прогноза (Б.7) ---
MONEY_BLOCK_TITLE = "Деньги до дохода {date} ({n} дн.):"
MONEY_ON_ACCOUNT = "  на счёте: {amount} ₽ (на {date})"
MONEY_OBLIGATIONS = "  обязательства: {amount} ₽"
MONEY_LIVING = "  жизнь по норме: {amount} ₽"
MONEY_LEFT = "  остаётся свободными: {amount} ₽"
MONEY_SHORTAGE = "  не хватает: {amount} ₽ — закроет доход {date}"
WORST_DAY_MINUS = "По норме трат касса уходит в минус {date}: до −{amount} ₽"
WORST_DAY_CAP = "Чтобы не уйти в минус, трать не больше {n} ₽/день до {date}"
WORST_DAY_STRUCTURAL = (
    "Сокращение трат не спасает: в минус уводят сами обязательства. "
    "Перенеси платёж или дождись дохода."
)
PILLOW_NOW = "Подушка"
PILLOW_NOT_FORMED = "Подушка не сформирована: до минимума не хватает {lack} ₽"
PILLOW_FORMED = "Подушка сформирована. До оптимальной не хватает {lack} ₽"
PILLOW_OPTIMAL = (
    "Подушка оптимальна. Избыток {excess} ₽ — на досрочное погашение {day}-го числа"
)
PILLOW_OPTIMAL_NO_DAY = (
    "Подушка оптимальна. Избыток {excess} ₽ — на досрочное погашение; "
    "дату задай параметром prepay_day в MODEL"
)
BLOCKER_ADVICE_HG01 = (
    "Данные о долгах устарели. Обнови остатки по кредитам — потом досрочное погашение."
)
BLOCKER_ADVICE_HG02 = (
    "Остаток на счёте не подтверждён. Запусти «подтверди» — потом досрочное погашение."
)
BLOCKER_ADVICE_HG05 = (
    "Аварийный режим: касса уходит в минус к {date}. Сначала выровняй баланс."
)
EMERGENCY_INSTRUCTION_TITLE = "Аварийный режим до {date}:"
EMERGENCY_INSTRUCTION_LINE = "  {days}: не больше {n} ₽/день"
EMERGENCY_INSTRUCTION_END = "  {date}: доход {amount} ₽ — режим закончится"
EMERGENCY_NO_CAPS = (
    "  лимит не готов: расчёт не сошёлся — сначала «подтверди», потом повтори"
)
ARITH_FAIL = (
    "Расчёт не сошёлся: данные противоречат друг другу. "
    "Запусти «подтверди»; если не поможет — «исправь»."
)

# --- Конверты денег до дохода (Б.8) ---
ENVELOPE_TITLE = "Деньги до дохода {date} ({n} дн.):"
ENVELOPE_MANDATORY = "На обязательные платежи:"
ENVELOPE_LIVING = "На жизнь ({n} дн.):"
ENVELOPE_NEEDED = "Нужно всего:"
ENVELOPE_ACCOUNT = "На счету:"
ENVELOPE_LEFT = "Остаётся:"
ENVELOPE_SHORT = "Не хватает:"
PILLOW_BLOCK_TITLE = "Подушка безопасности:"
PILLOW_MIN_LINE = "  Минимум {amount} ₽ — {status}"
PILLOW_OPT_LINE = "  Оптимум {amount} ₽ — {status}"
PILLOW_HAVE = "есть"
PILLOW_MISSING = "нет"
ENVELOPE_FREE = "Свободно (сверх подушки):"
ENVELOPE_PREPAY_ARROW = "  → на досрочное погашение кредитов {date}"
PREPAY_CORE_LIMIT = "Максимум для досрочного погашения кредитов сейчас"

# --- Честные формулировки нулевого лимита (Б.8) ---
EMERGENCY_ZERO_BUDGET = (
    "Свободных денег на жизнь нет: лимит 0 ₽/день до {date}. "
    "Минус закроет доход {income}."
)
EMERGENCY_STRUCTURAL_FAIL = (
    "Обязательства и доход без минуса не сходятся — лимита нет. "
    "Минус закроет доход {date}."
)


# --- Доклад §14.2, человеческий слой (Б.9) ---
REPORT_TITLE = "Доклад на {date}"
SECTION_LIVING_NOW = "Жизнь в этом месяце"
LIVING_PER_DAY = "(≈ {amount} ₽ в день до конца месяца)"
NORM_VERIFIED = "Норма проверена: {n} полных месяцев"
NORM_LOW_DATA = "Собрано мало данных: {n} полных месяцев"
SECTION_NEXT = "Что дальше"
NEXT_NOTE = "Учтены доходы «планируется» и «подтверждаю»; «ориентировочно» — нет."
MONTH_SINCE = "с {day}"
MONTH_TRUNCATED = "конец прогноза {day}"
NEXT_INCOME = "Доходы:"
NEXT_OBLIGATIONS = "Обязательные платежи:"
NEXT_LIVING = "Жизнь:"
NEXT_CLOSING = "Остаток на {day}:"
NEXT_OVER = "Сверх подушки:"
NEXT_REGULAR_R = "Регулярные платежи в месяц"
