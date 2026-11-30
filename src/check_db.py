"""Print aggregate QA checks for the local ILFA DuckDB database."""

from pathlib import Path
import duckdb

PROJECT_DIR = Path(__file__).resolve().parents[1]
DB_PATH = PROJECT_DIR / "database" / "ilfa.duckdb"


def main() -> None:
    if not DB_PATH.exists():
        raise SystemExit(f"База не найдена: {DB_PATH}. Сначала запусти src/etl.py")

    con = duckdb.connect(str(DB_PATH), read_only=True)
    queries = [
        ("Импортировано файлов", "SELECT COUNT(*) FROM import_files WHERE status='imported'"),
        ("Пациентов (предварительная идентификация)", "SELECT COUNT(*) FROM patients"),
        ("Визитов", "SELECT COUNT(*) FROM visits"),
        ("Строк услуг всего", "SELECT COUNT(*) FROM service_lines"),
        ("Строк услуг с названием", "SELECT COUNT(*) FROM service_lines WHERE service_raw IS NOT NULL"),
        ("Визитов без услуг", "SELECT COUNT(*) FROM visits v WHERE NOT EXISTS (SELECT 1 FROM service_lines s WHERE s.visit_id=v.visit_id)"),
        ("Визитов без пола", "SELECT COUNT(*) FROM visits WHERE gender_raw IS NULL"),
        ("Визитов без автора", "SELECT COUNT(*) FROM visits WHERE author_raw IS NULL"),
        ("Визитов без комментария", "SELECT COUNT(*) FROM visits WHERE comment_raw IS NULL"),
        ("Будущих дат относительно даты запуска", "SELECT COUNT(*) FROM visits WHERE visit_date > CURRENT_DATE"),
        ("Проблем качества", "SELECT COUNT(*) FROM data_quality_issues"),
    ]

    print("КОНТРОЛЬ БАЗЫ ILFA")
    print("=" * 55)
    for label, query in queries:
        print(f"{label}: {con.execute(query).fetchone()[0]}")

    print("\nПроблемы качества по типам:")
    for code, count in con.execute(
        "SELECT issue_code, COUNT(*) FROM data_quality_issues GROUP BY issue_code ORDER BY issue_code"
    ).fetchall():
        print(f"  {code}: {count}")

    print("\nПериод визитов:")
    start, end = con.execute("SELECT MIN(visit_date), MAX(visit_date) FROM visits").fetchone()
    print(f"  {start} — {end}")

    duplicate_groups = con.execute(
        """SELECT COUNT(*) FROM (
               SELECT v.patient_id, v.visit_date, s.service_key, s.total, COUNT(*) AS n
               FROM service_lines s JOIN visits v ON v.visit_id = s.visit_id
               WHERE s.service_key IS NOT NULL
               GROUP BY v.patient_id, v.visit_date, s.service_key, s.total
               HAVING COUNT(*) > 1
           ) q"""
    ).fetchone()[0]
    print(f"\nКандидатов на повтор услуги по пациенту + дате + услуге + сумме: {duplicate_groups}")
    print("Это только кандидаты для проверки, автоматически ничего не удаляется.")

    print("\nПервые 10 названий услуг по числу строк:")
    for service, count in con.execute(
        """SELECT service_raw, COUNT(*) AS cnt
           FROM service_lines
           WHERE service_raw IS NOT NULL
           GROUP BY service_raw
           ORDER BY cnt DESC, service_raw
           LIMIT 10"""
    ).fetchall():
        print(f"  {count}: {service}")

    con.close()


if __name__ == "__main__":
    main()
