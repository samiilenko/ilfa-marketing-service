from pathlib import Path
from collections import Counter
from datetime import date, datetime
import math
import re

import pandas as pd

# Корневая папка проекта
PROJECT_DIR = Path(__file__).resolve().parent.parent

# Папка с исходными Excel-файлами
RAW_DIR = PROJECT_DIR / "data" / "raw"

# Поля, которые мы хотим исследовать
METADATA_FIELDS = [
    "№",
    "дата визита",
    "фамилия",
    "имя",
    "отчество",
    "телефон",
    "пол",
    "склад",
    "контрагент",
    "автор",
    "комментарий",
]


def clean_value(value):
    """Преобразует значение в строку и убирает лишние пробелы."""

    if value is None:
        return ""

    try:
        if pd.isna(value):
            return ""
    except (TypeError, ValueError):
        pass

    return str(value).strip()


def normalize(value):
    """Нормализует текст для сравнения."""

    return " ".join(clean_value(value).casefold().split())


def parse_number(value):
    """Преобразует значение Excel в число."""

    if value is None or pd.isna(value):
        return None

    if isinstance(value, bool):
        return None

    if isinstance(value, (int, float)):
        return float(value)

    text = clean_value(value)
    text = text.replace("\xa0", "").replace(" ", "")
    text = text.replace(",", ".")

    try:
        return float(text)
    except ValueError:
        return None


def parse_date(value):
    """Пытается преобразовать значение в дату."""

    if value is None or pd.isna(value):
        return None

    if isinstance(value, (datetime, date, pd.Timestamp)):
        return pd.Timestamp(value)

    result = pd.to_datetime(
        clean_value(value),
        dayfirst=True,
        errors="coerce"
    )

    if pd.isna(result):
        return None

    return result


def get_cell(row, index):
    """Безопасно получает ячейку по номеру столбца."""

    if index >= len(row):
        return None

    return row.iloc[index]


def get_excel_files():
    """Находит все файлы .xls в исходной папке."""

    return sorted(
        [
            file
            for file in RAW_DIR.rglob("*")
            if file.is_file() and file.suffix.lower() == ".xls"
        ],
        key=lambda file: file.name
    )


def audit_file(file_path, stats, counters, patient_visits):
    """Проверяет одну карточку визита."""

    data = pd.read_excel(
        file_path,
        sheet_name=0,
        header=None,
        dtype=object,
        engine="calamine"
    )

    stats["success"] += 1

    metadata = {}
    service_header_index = None

    # Ищем поля пациента и визита
    for index, row in data.iterrows():

        label = normalize(get_cell(row, 0))

        if label in METADATA_FIELDS:
            metadata[label] = get_cell(row, 1)

        # Определяем начало таблицы услуг
        if (
                label == "наименование"
                and normalize(get_cell(row, 1)) == "врач"
        ):
            service_header_index = index

    # Проверяем номер визита
    visit_number = clean_value(metadata.get("№"))

    if not visit_number:
        match = re.search(r"№\s*(\d+)", file_path.stem)

        if match:
            visit_number = match.group(1)

    if not visit_number:
        stats["missing_visit_number"] += 1
    else:
        counters["visit_numbers"][visit_number] += 1

    # Проверяем дату
    visit_date = parse_date(metadata.get("дата визита"))

    if visit_date is None:
        stats["missing_or_invalid_dates"] += 1
    else:
        counters["dates"].append(visit_date)

    # Проверяем данные пациента
    surname = normalize(metadata.get("фамилия"))
    first_name = normalize(metadata.get("имя"))

    if not surname:
        stats["missing_surname"] += 1

    if not first_name:
        stats["missing_first_name"] += 1

    if surname and first_name:
        patient_key = (surname, first_name)
        patient_visits[patient_key] += 1

    # Проверяем остальные поля
    for field in METADATA_FIELDS:
        if clean_value(metadata.get(field)):
            counters["fields"][field] += 1

    gender = clean_value(metadata.get("пол"))

    counters["genders"][gender if gender else "<пусто>"] += 1

    # Проверяем таблицу услуг
    if service_header_index is None:
        stats["files_without_service_table"] += 1
        stats["visits_without_services"] += 1
        return

    service_count = 0

    for index in range(service_header_index + 1, len(data)):

        row = data.iloc[index]

        service_name = clean_value(get_cell(row, 0))
        doctor = clean_value(get_cell(row, 1))
        quantity = parse_number(get_cell(row, 2))
        price = parse_number(get_cell(row, 3))
        total = parse_number(get_cell(row, 4))

        # Пропускаем полностью пустые строки
        if not any(
                [
                    service_name,
                    doctor,
                    quantity is not None,
                    price is not None,
                    total is not None,
                ]
        ):
            continue

        # Если название услуги отсутствует,
        # но остальные поля заполнены, фиксируем аномалию
        if not service_name:
            stats["service_rows_without_name"] += 1
            continue

        service_count += 1
        stats["total_service_rows"] += 1

        if not doctor:
            stats["service_rows_without_doctor"] += 1

        if quantity is None:
            stats["service_rows_without_quantity"] += 1

        if price is None:
            stats["service_rows_without_price"] += 1

        if total is None:
            stats["service_rows_without_total"] += 1

        # Проверяем расхождение цены и итоговой суммы.
        # Это не обязательно ошибка: возможна скидка.
        if (
                quantity is not None
                and price is not None
                and total is not None
        ):
            calculated = price * quantity

            if not math.isclose(
                    calculated,
                    total,
                    rel_tol=0,
                    abs_tol=0.01
            ):
                stats["price_total_differences"] += 1

    if service_count == 0:
        stats["visits_without_services"] += 1

    if service_count > 1:
        stats["visits_with_multiple_services"] += 1


def main():
    print("АУДИТ АРХИВА ILFA")
    print("=" * 60)

    if not RAW_DIR.exists():
        print(f"Папка не найдена: {RAW_DIR}")
        return

    files = get_excel_files()

    print(f"Найдено Excel-файлов: {len(files)}")

    if not files:
        return

    stats = Counter()
    counters = {
        "visit_numbers": Counter(),
        "genders": Counter(),
        "fields": Counter(),
        "dates": [],
    }

    patient_visits = Counter()
    errors = []

    # Последовательно проверяем весь архив
    for index, file_path in enumerate(files, start=1):

        try:
            audit_file(
                file_path,
                stats,
                counters,
                patient_visits
            )

        except Exception as error:
            stats["errors"] += 1

            if len(errors) < 10:
                errors.append((file_path.name, str(error)))

        # Выводим прогресс каждые 500 файлов
        if index % 500 == 0:
            print(f"Обработано: {index}/{len(files)}")

    # Проверяем повторяющиеся номера визитов
    duplicates = {
        number: count
        for number, count in counters["visit_numbers"].items()
        if count > 1
    }

    # Определяем период выгрузки
    if counters["dates"]:
        min_date = min(counters["dates"]).date()
        max_date = max(counters["dates"]).date()
    else:
        min_date = "Не определено"
        max_date = "Не определено"

    # Выводим результаты
    print("\n" + "=" * 60)
    print("РЕЗУЛЬТАТЫ АУДИТА")
    print("=" * 60)

    print(f"Всего файлов: {len(files)}")
    print(f"Успешно прочитано: {stats['success']}")
    print(f"Ошибок чтения: {stats['errors']}")

    print("\n--- ВИЗИТЫ ---")

    print(f"Без номера: {stats['missing_visit_number']}")
    print(f"Без корректной даты: {stats['missing_or_invalid_dates']}")
    print(f"Без таблицы услуг: {stats['files_without_service_table']}")
    print(f"Без оказанных услуг: {stats['visits_without_services']}")
    print(
        f"С несколькими услугами: "
        f"{stats['visits_with_multiple_services']}"
    )

    print(f"Повторяющихся номеров: {len(duplicates)}")

    print(f"\nПериод данных: {min_date} — {max_date}")

    print("\n--- ПАЦИЕНТЫ ---")

    print(
        f"Уникальных сочетаний фамилия + имя: "
        f"{len(patient_visits)}"
    )

    print(
        f"Без фамилии: {stats['missing_surname']}"
    )

    print(
        f"Без имени: {stats['missing_first_name']}"
    )

    print("\nПол:")
    for gender, count in counters["genders"].most_common():
        print(f"  {gender}: {count}")

    print("\nЗаполненность полей:")
    for field in METADATA_FIELDS:
        print(
            f"  {field}: "
            f"{counters['fields'][field]} из {stats['success']}"
        )

    print("\n--- УСЛУГИ ---")

    print(f"Всего строк с услугами: {stats['total_service_rows']}")
    print(f"Без названия услуги: {stats['service_rows_without_name']}")
    print(f"Без врача: {stats['service_rows_without_doctor']}")
    print(f"Без количества: {stats['service_rows_without_quantity']}")
    print(f"Без цены: {stats['service_rows_without_price']}")
    print(f"Без итоговой суммы: {stats['service_rows_without_total']}")

    print(
        f"Расхождений price × quantity и total: "
        f"{stats['price_total_differences']}"
    )

    if errors:
        print("\n--- ПЕРВЫЕ ОШИБКИ ЧТЕНИЯ ---")

        for filename, error in errors:
            print(f"{filename}: {error}")

    if duplicates:
        print("\n--- ПОВТОРЯЮЩИЕСЯ НОМЕРА ВИЗИТОВ ---")

        for number, count in list(duplicates.items())[:10]:
            print(f"Визит {number}: {count} файлов")


if __name__ == "__main__":
    main()
