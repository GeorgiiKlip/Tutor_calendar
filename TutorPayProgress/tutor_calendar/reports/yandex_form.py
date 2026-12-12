import datetime
from playwright.sync_api import sync_playwright


from .settings import FORM_URL


# ================= ВАРИАНТЫ ОТВЕТОВ =================

LESSON_STATUS_OPTIONS = [
    "Да",
    "Нет, отмена занятия меньше чем за 4 часа",
    "Перенос занятия более чем за 4 часа до занятия",
    "Перенос по инициативе педагога",
]

LATENESS_OPTIONS = [
    "пришел вовремя",
    "опоздал до 5 минут",
    "опоздал до 10 минут",
    "опоздал до 15 минут",
]

HOMEWORK_OPTIONS = [
    "Да, работа выполнена хорошо",
    "Да, работа выполнена, но плохо или сделано не все",
    "Нет, работа не выполнена",
    "Нет, работа списана или выполнена с помощью ИИ",
    "не задано",
]


# ================= ПОИСК ПОЛЕЙ =================

def find_input(page, question):
    """Находит поле по подписи или ближайшему контейнеру вопроса."""

    field = page.get_by_label(question, exact=True)

    if field.count() == 1:
        return field

    # Запасной вариант, если подпись не связана с полем через label.
    heading = page.get_by_text(question, exact=True)

    if heading.count() != 1:
        raise RuntimeError(
            f"Не удалось однозначно найти вопрос: «{question}»."
        )

    container = heading.locator(
        "xpath=ancestor::*["
        ".//input[not(@type='hidden') "
        "and not(@type='radio') "
        "and not(@type='checkbox')] "
        "or .//textarea"
        "][1]"
    )

    field = container.locator(
        "input:not([type='hidden']):not([type='radio'])"
        ":not([type='checkbox']), textarea"
    )

    if field.count() != 1:
        raise RuntimeError(
            f"Не удалось однозначно найти поле вопроса: «{question}»."
        )

    return field


def fill_text(page, question, value):
    field = find_input(page, question)
    field.fill(str(value))


def select_option(page, text):
    """Выбирает вариант по точному тексту."""

    radio = page.get_by_role("radio", name=text, exact=True)

    if radio.count() == 1:
        radio.check()
        return

    # Запасной вариант для нестандартно оформленных переключателей.
    option = page.get_by_text(text, exact=True)

    if option.count() != 1:
        raise RuntimeError(
            f"Не удалось однозначно найти вариант: «{text}»."
        )

    option.click()


def get_option(options, index, question):
    if not isinstance(index, int) or not 0 <= index < len(options):
        raise ValueError(
            f"Для «{question}» индекс должен быть "
            f"от 0 до {len(options) - 1}."
        )

    return options[index]


# ================= ЗАПОЛНЕНИЕ ФОРМЫ =================

def fill_form(
    teacher,
    school,
    lesson_name,
    student_name,
    lesson_topic,
    date,
    time,
    duration,
    lesson_status_index,
    lateness_index,
    homework_index,
    on_filled=None,
    on_error=None,
):
    # Проверяем данные до открытия браузера.
    parsed_date = datetime.datetime.strptime(date, "%d.%m.%Y").date()
    datetime.datetime.strptime(time, "%H:%M")

    if school not in ("Мефодий", "UNEXT"):
        raise ValueError("school должен быть «Мефодий» или «UNEXT».")

    if duration not in (45, 60, 90):
        raise ValueError("duration должен быть 45, 60 или 90.")
    duration = int(duration)

    lesson_status = get_option(
        LESSON_STATUS_OPTIONS,
        lesson_status_index,
        "Состоялось ли занятие",
    )
    lateness = get_option(
        LATENESS_OPTIONS,
        lateness_index,
        "Опоздал ли ученик",
    )
    homework = get_option(
        HOMEWORK_OPTIONS,
        homework_index,
        "Выполнена ли домашняя работа",
    )

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=False)
        page = browser.new_page()
        page.set_default_timeout(15000)

        try:
            page.goto(FORM_URL, wait_until="domcontentloaded")

            # Ждём появления первого вопроса.
            page.get_by_text(
                "Фамилия Имя Преподавателя",
                exact=True,
            ).wait_for(state="visible")

            fill_text(page, "Фамилия Имя Преподавателя", teacher)
            fill_text(page, "Фамилия Имя Ученика", student_name)

            fill_text(page, "Какой предмет преподавали на занятии?", lesson_name)

            select_option(page, school)

            fill_text(page, "Тема занятия", lesson_topic)

            fill_date(page, "Дата занятия", date)

            fill_text(
                page,
                "Время занятия в формате 16:37",
                time,
            )

            select_option(page, str(duration))
            select_option(page, lesson_status)
            select_option(page, lateness)
            select_option(page, homework)

            if on_filled:
                on_filled()
            print("Форма заполнена. Проверь данные в браузере.")
            print("Автоматическая отправка отключена.")

        except Exception as error:
            if on_error:
                on_error(error)
            print(f"Ошибка заполнения: {error}")
            print("Браузер оставлен открытым для проверки.")

        finally:
            # Ждём, пока вы сами закроете окно браузера
            # (так форма не блокирует окно выбора ученика).
            try:
                page.wait_for_event("close", timeout=0)
            except Exception:
                pass

            try:
                browser.close()
            except Exception:
                pass


def fill_date(page, question, value):
    import re

    parsed = datetime.datetime.strptime(
        value.strip(), "%d.%m.%Y"
    ).date()

    field = find_input(page, question)
    field.wait_for(state="visible")

    def normalize(text):
        return re.sub(
            r"[\u200e\u200f\u202a-\u202e\u2066-\u2069]",
            "",
            text,
        ).strip()

    if field.get_attribute("type") == "date":
        expected = parsed.isoformat()
        field.fill(expected)
    else:
        expected = parsed.strftime("%d.%m.%Y")

        # Заполняем сначала год, затем месяц и день:
        # так день проверяется уже для нужного года и месяца.
        sections = (
            (2, f"{parsed.year:04d}"),
            (1, f"{parsed.month:02d}"),
            (0, f"{parsed.day:02d}"),
        )

        field.click()

        for section_index, text in sections:
            # Гарантированно переходим к крайней левой секции.
            # Здесь ровно три секции: день, месяц, год.
            for _ in range(3):
                field.press("ArrowLeft")

            # Выбираем нужную секцию через обработчик компонента.
            for _ in range(section_index):
                field.press("ArrowRight")

            # Очищаем только выбранную секцию.
            field.press("Backspace")
            field.press_sequentially(text, delay=120)

    field.press("Tab")

    actual = normalize(field.input_value())

    if actual != expected:
        raise RuntimeError(
            f"Не удалось заполнить «{question}»: "
            f"ожидалось {expected!r}, получилось {actual!r}."
        )

