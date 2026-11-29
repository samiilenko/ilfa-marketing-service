
from pathlib import Path

import pandas as pd


PROJECT_DIR = Path(__file__).resolve().parent.parent
RAW_DIR = PROJECT_DIR / "data" / "raw"


def get_excel_files():
    """Находит все Excel-файлы .xls."""

    files = [
        file
        for file in RAW_DIR.rglob("*")
        if file.is_file() and file.suffix.lower() == ".xls"
    ]

    return sorted(files, key=lambda file: file.name)


def print_excel_content(file_path):
    """Читает и выводит содержимое Excel-файла."""

    print("\n" + "=" * 70)
    print(f"ФАЙЛ: {file_path.name}")
    print("=" * 70)

    try:
        excel = pd.ExcelFile(file_path, engine="calamine")

        print("Листы Excel:", excel.sheet_names)

        data = pd.read_excel(
            file_path,
            sheet_name=0,
            header=None,
            engine="calamine",
            dtype=object
        )

        print("Размер таблицы:", data.shape)

        for index, row in data.iterrows():

            values = []

            for value in row.tolist():
                if pd.isna(value):
                    values.append("")
                else:
                    values.append(str(value).strip())

            if any(values):
                print(f"Строка {index + 1}: {values}")

    except Exception as error:
        print(f"ОШИБКА ЧТЕНИЯ: {error}")


def main():

    print("ПРОВЕРКА ИСХОДНЫХ ДАННЫХ ILFA")
    print("-" * 70)

    if not RAW_DIR.exists():
        print(f"Папка не найдена: {RAW_DIR}")
        return

    files = get_excel_files()

    print(f"Всего найдено файлов .xls: {len(files)}")

    if not files:
        print("Excel-файлы не найдены.")
        return

    # Выбираем 8 файлов из разных частей архива
    sample_count = min(8, len(files))

    if sample_count == 1:
        sample_files = files[:1]
    else:
        indices = [
            round(i * (len(files) - 1) / (sample_count - 1))
            for i in range(sample_count)
        ]

        sample_files = [files[i] for i in indices]

    # Выводим содержимое выбранных карточек
    for file_path in sample_files:
        print_excel_content(file_path)


if __name__ == "__main__":
    main()
