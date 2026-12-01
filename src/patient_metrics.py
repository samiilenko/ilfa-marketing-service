from pathlib import Path
import duckdb

PROJECT_DIR = Path(__file__).resolve().parents[1]
DB_PATH = PROJECT_DIR / "database" / "ilfa.duckdb"
SNAPSHOT_DATE = "2026-09-30"

def get_patient_metrics():

    # Формирует таблицу метрик пациентов
    # Одна строка = один предварительный профиль

    con = duckdb.connect(str(DB_PATH), read_only=True)

    query = """
        WITH visit_metrics AS (
            SELECT
                patient_id,
                COUNT(DISTINCT visit_id) AS visits_count,
                MIN(visit_date) AS first_visit_date,
                MAX(visit_date) AS last_visit_date,
                DATE_DIFF(
                    'day',
                    MAX(visit_date),
                    CAST(? AS DATE)
                ) AS days_since_last_visit
            FROM visits
            GROUP BY patient_id
        ),

        money_metrics AS (
            SELECT
                v.patient_id,

                COUNT(sl.service_line_id)
                    AS service_lines_count,

                COUNT(sl.total)
                    AS service_lines_with_total_count,

                SUM(sl.total)
                    AS monetary_documented

            FROM visits v
            LEFT JOIN service_lines sl
                ON v.visit_id = sl.visit_id

            GROUP BY v.patient_id
        )

        SELECT
            vm.patient_id,
            vm.visits_count,
            vm.first_visit_date,
            vm.last_visit_date,
            vm.days_since_last_visit,

            mm.service_lines_count,
            mm.service_lines_with_total_count,
            mm.monetary_documented,

            CASE
                WHEN mm.service_lines_count = 0
                    THEN 'no_service_lines'

                WHEN mm.service_lines_with_total_count = 0
                    THEN 'no_document_amounts'

                WHEN mm.service_lines_with_total_count
                     < mm.service_lines_count
                    THEN 'partial_documented_amounts'

                ELSE 'documented_amounts'
            END AS monetary_status

        FROM visit_metrics vm

        LEFT JOIN money_metrics mm
            ON vm.patient_id = mm.patient_id

        ORDER BY vm.visits_count DESC
    """

    try:
        metrics = con.execute(
            query,
            [SNAPSHOT_DATE]
        ).fetchdf()

    finally:
        con.close()

    return metrics

if __name__ == "__main__":
    df = get_patient_metrics()

    print("Количество профилей:", len(df))
    print("\nПроверка уникальности:")
    print("Уникальных ID:", df["patient_id"].nunique())
    print("Всего строк:", len(df))
    print("\nСтатусы денежных данных:")
    print(df["monetary_status"].value_counts())
    print("\nПервые 10 профилей:")
    print(
        df[
            [
                "patient_id",
                "visits_count",
                "days_since_last_visit",
                "monetary_documented",
                "monetary_status"
            ]
        ].head(10).to_string(index=False)
    )
