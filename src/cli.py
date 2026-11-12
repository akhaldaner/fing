"""Цифровые развилки диалогов (Б.10).

Единый стиль всех развилок: варианты пронумерованы, ответ — цифра +
Enter; слово-алиас тоже принимается (обратная совместимость). Ввод-вывод
на краях (D-010): resolve_choice — чистая функция, покрыта тестами.

Формат меню: кортежи (алиасы, подпись, значение).
"""

import messages


def print_options(options):
    """Пронумеровать варианты меню: «  1. Подпись»."""
    for i, (_aliases, label, *_rest) in enumerate(options, start=1):
        print(f"  {i}. {label}")


def resolve_choice(raw, options, default=0):
    """Ответ -> индекс варианта; None — не распознан.

    Цифра 1..n — по позиции; слово — по алиасам (регистр не важен);
    пустой ввод -> default (по умолчанию — первый вариант).
    """
    text = raw.strip().lower()
    if not text:
        return default
    if text.isdigit():
        n = int(text)
        return n - 1 if 1 <= n <= len(options) else None
    for i, (aliases, _label, *_rest) in enumerate(options):
        if text in aliases:
            return i
    return None


def choose(options, default=None):
    """Развилка с повтором вопроса: печатает варианты и спрашивает, пока
    выбор не будет из списка. Мусор — вопрос задаётся снова, без ругани.

    Возвращает значение варианта (3-й элемент кортежа) либо его индекс
    (короткие меню без значений). default — ответ на пустой ввод; None —
    пустой ввод означает отмену."""
    while True:
        print_options(options)
        raw = input(messages.COMMAND_PROMPT)
        if not raw.strip() and default is None:
            return None
        idx = resolve_choice(raw, options, default=default)
        if idx is not None:
            option = options[idx]
            return option[2] if len(option) > 2 else idx
