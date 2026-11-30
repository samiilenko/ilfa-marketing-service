
from pathlib import Path
import duckdb


PROJECT_DIR = Path(__file__).resolve().parent.parent
DB_PATH = PROJECT_DIR / "database" / "ilfa.duckdb"


def main():
    con = duckdb.connect(str(DB_PATH), read_only=True)

    try:
        queries = {
            "Визитов без строк услуг": """
                SELECT COUNT(*)
                FROM visits v
                WHERE NOT EXISTS (
                    SELECT 1
                    FROM service_lines s
                    WHERE s.visit_id = v.visit_id
                )
            """,

            "Визитов без названных услуг": """
                SELECT COUNT(*)
                FROM visits v
                WHERE NOT EXISTS (
                    SELECT 1
                    FROM service_lines s
                    WHERE s.visit_id = v.visit_id
                      AND TRIM(COALESCE(s.service_raw, '')) <> ''
                )
            """,

            "Визитов только с пустыми названиями": """
                SELECT COUNT(*)
                FROM visits v
                WHERE EXISTS (
                    SELECT 1
                    FROM service_lines s
                    WHERE s.visit_id = v.visit_id
                )
                AND NOT EXISTS (
                    SELECT 1
                    FROM service_lines s
                    WHERE s.visit_id = v.visit_id
                      AND TRIM(COALESCE(s.service_raw, '')) <> ''
                )
            """,

            "Строк service_lines без названия": """
                SELECT COUNT(*)
                FROM service_lines
                WHERE TRIM(COALESCE(service_raw, '')) = ''
            """,

            "Строк услуг без соответствующего визита": """
                SELECT COUNT(*)
                FROM service_lines s
                LEFT JOIN visits v ON s.visit_id = v.visit_id
                WHERE v.visit_id IS NULL
            """,

            "Визитов без соответствующего пациента": """
                SELECT COUNT(*)
                FROM visits v
                LEFT JOIN patients p ON v.patient_id = p.patient_id
                WHERE p.patient_id IS NULL
            """,

            "Повторяющихся ID визитов": """
                SELECT COUNT(*)
                FROM (
                    SELECT visit_id
                    FROM visits
                    GROUP BY visit_id
                    HAVING COUNT(*) > 1
                ) duplicates
            """,

            "Повторяющихся ID строк услуг": """
                SELECT COUNT(*)
                FROM (
                    SELECT service_line_id
                    FROM service_lines
                    GROUP BY service_line_id
                    HAVING COUNT(*) > 1
                ) duplicates
            """
        }

        print("ПРОВЕРКА ЦЕЛОСТНОСТИ ILFA")
        print("=" * 60)

        for title, sql in queries.items():
            result = con.execute(sql).fetchone()[0]
            print(f"{title}: {result}")

        print("\n--- ПРОБЛЕМЫ КАЧЕСТВА ---")

        issues = con.execute("""
            SELECT issue_code, COUNT(*)
            FROM data_quality_issues
            GROUP BY issue_code
            ORDER BY issue_code
        """).fetchall()

        for issue_code, count in issues:
            print(f"{issue_code}: {count}")

    finally:
        con.close()


if __name__ == "__main__":
    main()
