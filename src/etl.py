"""Import anonymized ILFA .xls visit cards into a local DuckDB database.

Run from the project root:
    python src/etl.py

The script preserves raw money fields, keeps visits with no services, and records
quality issues instead of silently correcting source values.
"""

from __future__ import annotations

import hashlib
import json
import re
import sys
import unicodedata
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

import duckdb
import pandas as pd


PROJECT_DIR = Path(__file__).resolve().parents[1]
RAW_DIR = PROJECT_DIR / "data" / "raw"
DB_PATH = PROJECT_DIR / "database" / "ilfa.duckdb"
SCHEMA_PATH = PROJECT_DIR / "database" / "schema.sql"
SUMMARY_PATH = PROJECT_DIR / "reports" / "etl_summary.json"

# Labels actually found in the supplied export format.
FIELD_LABELS = {
    "№": "visit_number",
    "дата визита": "visit_date",
    "фамилия": "surname",
    "имя": "first_name",
    "пол": "gender",
    "автор": "author",
    "комментарий": "comment",
}


@dataclass
class ServiceLine:
    source_row_number: int
    service_raw: str | None
    service_key: str | None
    doctor_raw: str | None
    quantity_raw: str | None
    quantity: Decimal | None
    price_raw: str | None
    price: Decimal | None
    total_raw: str | None
    total: Decimal | None


@dataclass
class ParsedVisit:
    source_visit_number: str
    visit_date: date
    surname_raw: str
    first_name_raw: str
    gender_raw: str | None
    author_raw: str | None
    comment_raw: str | None
    services: list[ServiceLine]


def cell_value(value: Any) -> str | None:
    """Return a trimmed display string without turning missing cells into 'nan'."""
    if value is None:
        return None
    try:
        if pd.isna(value):
            return None
    except (TypeError, ValueError):
        pass

    if isinstance(value, bool):
        return str(value)
    if isinstance(value, (int,)):
        return str(value)
    if isinstance(value, float) and value.is_integer():
        return str(int(value))

    result = str(value).strip()
    return result if result else None


def normalized_text(value: str | None) -> str:
    """Normalize case and whitespace only; do not merge spelling variants semantically."""
    if not value:
        return ""
    value = unicodedata.normalize("NFC", value)
    return " ".join(value.casefold().split())


def service_key(value: str | None) -> str | None:
    normalized = normalized_text(value)
    return normalized or None


def patient_identity_key(surname: str, first_name: str) -> str:
    """Provisional key based on surname + first name (no phone/patronymic in export)."""
    normalized = f"{normalized_text(surname)}|{normalized_text(first_name)}"
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def stable_id(prefix: str, value: str) -> str:
    digest = hashlib.sha256(value.encode("utf-8")).hexdigest()[:24]
    return f"{prefix}_{digest}"


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as file:
        for chunk in iter(lambda: file.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def parse_date(value: Any) -> date | None:
    if value is None:
        return None
    try:
        if pd.isna(value):
            return None
    except (TypeError, ValueError):
        pass

    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, pd.Timestamp):
        return value.date()

    text = str(value).strip()
    for fmt in ("%d.%m.%Y", "%Y-%m-%d", "%d/%m/%Y"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue

    parsed = pd.to_datetime(text, dayfirst=True, errors="coerce")
    if pd.isna(parsed):
        return None
    return parsed.date()


def parse_decimal(value: Any) -> Decimal | None:
    if value is None:
        return None
    try:
        if pd.isna(value):
            return None
    except (TypeError, ValueError):
        pass

    if isinstance(value, bool):
        return None
    if isinstance(value, Decimal):
        return value
    if isinstance(value, (int, float)):
        return Decimal(str(value))

    text = str(value).strip().replace("\u00a0", "").replace(" ", "")
    text = text.replace("₽", "").replace("руб.", "").replace("руб", "")
    if not text:
        return None
    # Source examples use plain integers; comma is accepted as decimal separator.
    if "," in text and "." not in text:
        text = text.replace(",", ".")
    elif "," in text and "." in text:
        # For a value like 1.234,56 treat dot as thousands separator.
        if text.rfind(",") > text.rfind("."):
            text = text.replace(".", "").replace(",", ".")
        else:
            text = text.replace(",", "")
    try:
        return Decimal(text)
    except InvalidOperation:
        return None


def get_cell(row: pd.Series, position: int) -> Any:
    if position >= len(row):
        return None
    return row.iloc[position]


def parse_visit_file(path: Path) -> ParsedVisit:
    """Parse one card while preserving the original values and service rows."""
    frame = pd.read_excel(
        path,
        sheet_name=0,
        header=None,
        dtype=object,
        engine="calamine",
    )

    metadata: dict[str, Any] = {}
    service_header_row: int | None = None

    for index, row in frame.iterrows():
        label = normalized_text(cell_value(get_cell(row, 0)))
        if label in FIELD_LABELS:
            metadata[FIELD_LABELS[label]] = get_cell(row, 1)

        second_label = normalized_text(cell_value(get_cell(row, 1)))
        if label == "наименование" and second_label == "врач":
            service_header_row = int(index)

    visit_number = cell_value(metadata.get("visit_number"))
    if not visit_number:
        match = re.search(r"№\s*(\d+)", path.stem, flags=re.IGNORECASE)
        visit_number = match.group(1) if match else None
    if not visit_number:
        raise ValueError("Не найден номер визита ни в карточке, ни в имени файла")

    visit_date = parse_date(metadata.get("visit_date"))
    if visit_date is None:
        raise ValueError("Не найдена или некорректна дата визита")

    surname = cell_value(metadata.get("surname"))
    first_name = cell_value(metadata.get("first_name"))
    if not surname or not first_name:
        raise ValueError("Не заполнены фамилия или имя пациента")

    if service_header_row is None:
        raise ValueError("Не найдена строка заголовка таблицы услуг")

    services: list[ServiceLine] = []
    for index in range(service_header_row + 1, len(frame)):
        row = frame.iloc[index]
        raw_values = [cell_value(get_cell(row, col)) for col in range(5)]
        if not any(raw_values):
            continue

        service_raw, doctor_raw, quantity_raw, price_raw, total_raw = raw_values
        normalized_service = service_key(service_raw)

        services.append(
            ServiceLine(
                source_row_number=int(index) + 1,  # Excel rows are 1-based.
                service_raw=service_raw,
                service_key=normalized_service,
                doctor_raw=doctor_raw,
                quantity_raw=quantity_raw,
                quantity=parse_decimal(quantity_raw),
                price_raw=price_raw,
                price=parse_decimal(price_raw),
                total_raw=total_raw,
                total=parse_decimal(total_raw),
            )
        )

    return ParsedVisit(
        source_visit_number=visit_number,
        visit_date=visit_date,
        surname_raw=surname,
        first_name_raw=first_name,
        gender_raw=cell_value(metadata.get("gender")),
        author_raw=cell_value(metadata.get("author")),
        comment_raw=cell_value(metadata.get("comment")),
        services=services,
    )


def add_issue(
    con: duckdb.DuckDBPyConnection,
    *,
    sha: str,
    filename: str,
    visit_number: str | None,
    row_number: int | None,
    code: str,
    severity: str,
    details: str,
) -> None:
    issue_id = stable_id("Q", f"{sha}|{code}|{row_number or 0}")
    con.execute(
        """INSERT INTO data_quality_issues
           (issue_id, source_filename, source_visit_number, source_row_number,
            issue_code, severity, details)
           VALUES (?, ?, ?, ?, ?, ?, ?)""",
        [issue_id, filename, visit_number, row_number, code, severity, details],
    )


def ensure_patient(
    con: duckdb.DuckDBPyConnection,
    visit: ParsedVisit,
    sha: str,
    filename: str,
) -> str:
    key = patient_identity_key(visit.surname_raw, visit.first_name_raw)
    patient_id = stable_id("P", key)

    existing = con.execute(
        "SELECT gender_raw FROM patients WHERE identity_key = ?", [key]
    ).fetchone()

    if existing is None:
        con.execute(
            """INSERT INTO patients
               (patient_id, identity_key, identity_basis, surname_raw, first_name_raw, patronymic_raw, phone_raw, gender_raw)
               VALUES (?, ?, 'surname+first_name_provisional', ?, ?, NULL, NULL, ?)""",
            [patient_id, key, visit.surname_raw, visit.first_name_raw, visit.gender_raw],
        )
    else:
        stored_gender = existing[0]
        if not stored_gender and visit.gender_raw:
            con.execute(
                "UPDATE patients SET gender_raw = ? WHERE patient_id = ?",
                [visit.gender_raw, patient_id],
            )
        elif (
            stored_gender
            and visit.gender_raw
            and normalized_text(stored_gender) != normalized_text(visit.gender_raw)
        ):
            add_issue(
                con,
                sha=sha,
                filename=filename,
                visit_number=visit.source_visit_number,
                row_number=None,
                code="conflicting_patient_gender",
                severity="warning",
                details="В разных визитах одного предварительного ключа указано разное значение пола; исходные значения сохранены в visits.",
            )

    return patient_id


def import_one_file(con: duckdb.DuckDBPyConnection, path: Path) -> str:
    filename = path.name
    sha = file_sha256(path)

    prior = con.execute(
        "SELECT status FROM import_files WHERE file_sha256 = ?", [sha]
    ).fetchone()
    if prior and prior[0] != "error":
        return "skipped_duplicate_file"
    if prior and prior[0] == "error":
        con.execute("DELETE FROM import_files WHERE file_sha256 = ?", [sha])

    visit: ParsedVisit | None = None
    try:
        visit = parse_visit_file(path)
        con.execute("BEGIN TRANSACTION")

        existing_visit = con.execute(
            "SELECT visit_id FROM visits WHERE source_visit_number = ?",
            [visit.source_visit_number],
        ).fetchone()
        if existing_visit:
            add_issue(
                con,
                sha=sha,
                filename=filename,
                visit_number=visit.source_visit_number,
                row_number=None,
                code="duplicate_visit_number_different_file",
                severity="error",
                details="Номер визита уже есть в базе из другого файла. Второй файл не импортирован.",
            )
            con.execute(
                """INSERT INTO import_files
                   (file_sha256, source_filename, source_visit_number, status, error_message)
                   VALUES (?, ?, ?, 'rejected_duplicate_visit_number', ?)""",
                [sha, filename, visit.source_visit_number, "Повтор номера визита"],
            )
            con.execute("COMMIT")
            return "rejected_duplicate_visit_number"

        patient_id = ensure_patient(con, visit, sha, filename)
        visit_id = f"V_{visit.source_visit_number}"

        con.execute(
            """INSERT INTO visits
               (visit_id, source_visit_number, patient_id, visit_date, gender_raw,
                author_raw, comment_raw, source_filename, source_sha256)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            [
                visit_id,
                visit.source_visit_number,
                patient_id,
                visit.visit_date,
                visit.gender_raw,
                visit.author_raw,
                visit.comment_raw,
                filename,
                sha,
            ],
        )

        issue_count = 0
        if visit.visit_date > date.today():
            add_issue(
                con,
                sha=sha,
                filename=filename,
                visit_number=visit.source_visit_number,
                row_number=None,
                code="future_visit_date",
                severity="warning",
                details="Дата визита позже текущей даты; исходная дата сохранена для ручной проверки.",
            )
            issue_count += 1
        if not visit.services:
            add_issue(
                con,
                sha=sha,
                filename=filename,
                visit_number=visit.source_visit_number,
                row_number=None,
                code="visit_without_services",
                severity="info",
                details="Карточка сохранена как визит без строк оказанных услуг; визит не удаляется.",
            )
            issue_count += 1

        for line in visit.services:
            line_id = stable_id(
                "S", f"{visit.source_visit_number}|{line.source_row_number}"
            )

            if line.service_key:
                dictionary_row = con.execute(
                    "SELECT service_key FROM service_dictionary WHERE service_key = ?",
                    [line.service_key],
                ).fetchone()
                if dictionary_row is None:
                    con.execute(
                        """INSERT INTO service_dictionary
                           (service_key, first_seen_raw, canonical_name, mapping_status)
                           VALUES (?, ?, NULL, 'unclassified')""",
                        [line.service_key, line.service_raw],
                    )

            con.execute(
                """INSERT INTO service_lines
                   (service_line_id, visit_id, source_row_number, service_raw, service_key,
                    doctor_raw, quantity_raw, quantity, price_raw, price, total_raw, total)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                [
                    line_id,
                    visit_id,
                    line.source_row_number,
                    line.service_raw,
                    line.service_key,
                    line.doctor_raw,
                    line.quantity_raw,
                    str(line.quantity) if line.quantity is not None else None,
                    line.price_raw,
                    str(line.price) if line.price is not None else None,
                    line.total_raw,
                    str(line.total) if line.total is not None else None,
                ],
            )

            if not line.service_raw:
                add_issue(
                    con,
                    sha=sha,
                    filename=filename,
                    visit_number=visit.source_visit_number,
                    row_number=line.source_row_number,
                    code="service_name_missing",
                    severity="warning",
                    details="Строка услуги сохранена, но название отсутствует; не включать её в группировку услуг до проверки.",
                )
                issue_count += 1

            if (
                line.quantity is not None
                and line.price is not None
                and line.total is not None
                and abs(line.price * line.quantity - line.total) > Decimal("0.01")
            ):
                add_issue(
                    con,
                    sha=sha,
                    filename=filename,
                    visit_number=visit.source_visit_number,
                    row_number=line.source_row_number,
                    code="price_quantity_total_mismatch",
                    severity="warning",
                    details="Цена, количество и итоговая сумма сохранены независимо; причина расхождения не предполагается автоматически.",
                )
                issue_count += 1

        con.execute(
            """INSERT INTO import_files
               (file_sha256, source_filename, source_visit_number, status,
                service_rows_count, issues_count)
               VALUES (?, ?, ?, 'imported', ?, ?)""",
            [sha, filename, visit.source_visit_number, len(visit.services), issue_count],
        )
        con.execute("COMMIT")
        return "imported"

    except Exception as error:
        try:
            con.execute("ROLLBACK")
        except Exception:
            pass
        message = f"{type(error).__name__}: {error}"[:2000]
        con.execute(
            """INSERT INTO import_files
               (file_sha256, source_filename, source_visit_number, status, error_message)
               VALUES (?, ?, ?, 'error', ?)""",
            [sha, filename, visit.source_visit_number if visit else None, message],
        )
        return "error"



def create_database() -> duckdb.DuckDBPyConnection:
    """Создаёт базу данных и выполняет SQL-схему."""

    DB_PATH.parent.mkdir(parents=True, exist_ok=True)

    con = duckdb.connect(str(DB_PATH))

    schema = SCHEMA_PATH.read_text(encoding="utf-8")

    # Удаляем комментарии SQL перед разделением команд.
    # Иначе точка с запятой внутри комментария
    # может ошибочно разделить SQL-запрос.

    schema_without_comments = "\n".join(
        line
        for line in schema.splitlines()
        if not line.lstrip().startswith("--")
    )

    # Выполняем каждую SQL-команду отдельно.
    for statement in schema_without_comments.split(";"):

        statement = statement.strip()

        if statement:
            con.execute(statement)

    return con



def build_summary(con: duckdb.DuckDBPyConnection, files_found: int) -> dict[str, Any]:
    def scalar(query: str) -> Any:
        row = con.execute(query).fetchone()
        return row[0] if row else None

    period = con.execute(
        "SELECT MIN(visit_date), MAX(visit_date) FROM visits"
    ).fetchone()

    issue_rows = con.execute(
        """SELECT issue_code, COUNT(*)
           FROM data_quality_issues
           GROUP BY issue_code ORDER BY issue_code"""
    ).fetchall()

    return {
        "files_found": files_found,
        "files_imported": scalar("SELECT COUNT(*) FROM import_files WHERE status = 'imported'"),
        "files_with_error": scalar("SELECT COUNT(*) FROM import_files WHERE status = 'error'"),
        "files_rejected_duplicate_visit": scalar("SELECT COUNT(*) FROM import_files WHERE status = 'rejected_duplicate_visit_number'"),
        "patients_provisional": scalar("SELECT COUNT(*) FROM patients"),
        "visits": scalar("SELECT COUNT(*) FROM visits"),
        "service_lines_including_missing_names": scalar("SELECT COUNT(*) FROM service_lines"),
        "service_lines_with_name": scalar("SELECT COUNT(*) FROM service_lines WHERE service_raw IS NOT NULL"),
        "visits_without_services": scalar("SELECT COUNT(*) FROM visits v WHERE NOT EXISTS (SELECT 1 FROM service_lines s WHERE s.visit_id = v.visit_id)"),
        "period_start": str(period[0]) if period and period[0] else None,
        "period_end": str(period[1]) if period and period[1] else None,
        "quality_issues_by_code": {code: count for code, count in issue_rows},
        "database_file": str(DB_PATH.name),
        "patient_identity_note": "patient_id временно формируется по нормализованным фамилии и имени; совпадения разных людей неразличимы без дополнительного идентификатора.",
        "financial_note": "price, quantity и total сохраняются независимо; ETL не выбирает итоговое поле выручки.",
    }


def main() -> int:
    if not RAW_DIR.exists():
        print(f"Папка исходных файлов не найдена: {RAW_DIR}")
        return 1

    files = sorted(
        (p for p in RAW_DIR.rglob("*") if p.is_file() and p.suffix.lower() == ".xls"),
        key=lambda p: p.name.casefold(),
    )
    if not files:
        print(f"В папке {RAW_DIR} не найдено файлов .xls")
        return 1

    print(f"Найдено файлов: {len(files)}")
    print(f"База данных: {DB_PATH}")
    con = create_database()

    counts = {
        "imported": 0,
        "skipped_duplicate_file": 0,
        "rejected_duplicate_visit_number": 0,
        "error": 0,
    }

    try:
        for index, path in enumerate(files, start=1):
            status = import_one_file(con, path)
            counts[status] = counts.get(status, 0) + 1
            if index % 250 == 0 or index == len(files):
                print(f"Обработано {index}/{len(files)} | {status}")
    finally:
        summary = build_summary(con, len(files))
        con.close()

    SUMMARY_PATH.parent.mkdir(parents=True, exist_ok=True)
    SUMMARY_PATH.write_text(
        json.dumps(summary, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    print("\nИТОГ ИМПОРТА")
    for key, value in counts.items():
        print(f"{key}: {value}")
    print(f"\nВизитов в БД: {summary['visits']}")
    print(f"Предварительных профилей пациентов: {summary['patients_provisional']}")
    print(f"Строк услуг (включая строки без названия): {summary['service_lines_including_missing_names']}")
    print(f"Визитов без услуг: {summary['visits_without_services']}")
    print(f"Отчёт: {SUMMARY_PATH}")

    if counts["error"] or counts["rejected_duplicate_visit_number"]:
        print("\nВНИМАНИЕ: проверьте ошибки и конфликты в таблицах import_files и data_quality_issues.")
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
