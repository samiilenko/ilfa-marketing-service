import pandas as pd
import math
from patient_metrics import get_patient_metrics
import duckdb
from pathlib import Path


def calculate_score(percentile):

    #Переводит процентиль в оценку от 1 до 5.

    score = math.ceil(percentile * 5)

    if score < 1:
        score = 1

    if score > 5:
        score = 5

    return score

def calculate_f_score(df):
    result = df.copy()

    frequency_percentile = result["visits_count"].rank(
        method="average",
        pct=True
    )

    result["F_score"] = frequency_percentile.apply(calculate_score)

    return result

def calculate_r_score(df):
    result = df.copy()

    recency_percentile = result["days_since_last_visit"].rank(
        method="average",
        pct=True
    )

    result["R_score"] = 6 - recency_percentile.apply(calculate_score)

    return result

def calculate_m_score(df):
    result = df.copy()

    result["M_score"] = pd.NA

    valid_money = (
        (result["monetary_status"] == "documented_amounts")
        & result["monetary_documented"].notna()
    )

    money_percentile = result.loc[
        valid_money, "monetary_documented"
    ].rank(
        method="average",
        pct=True
    )

    result.loc[valid_money, "M_score"] = (
        money_percentile.apply(calculate_score)
    )

    return result

def calculate_rfm_scores(df):
    result = calculate_f_score(df)
    result = calculate_r_score(result)
    result = calculate_m_score(result)

    return result

def assign_segments(df, complex_patient_ids=None):
    result = df.copy()

    if complex_patient_ids is None:
        complex_patient_ids = set()

    result["complex_treatment_potential"] = (
        result["patient_id"].isin(complex_patient_ids)
    )

    result["first_visit_date"] = pd.to_datetime(
        result["first_visit_date"]
    )

    snapshot_date = pd.Timestamp("2026-09-30")

    # По умолчанию относим пациентов к остальным
    result["segment"] = "other"

    # Определяем новых пациентов
    new_patients = (
        (result["first_visit_date"] >= snapshot_date - pd.Timedelta(days=30))
        & (result["first_visit_date"] <= snapshot_date)
    )

    result.loc[new_patients, "segment"] = "new"

    # Определяем разовых посетителей
    one_time_patients = (
        (result["visits_count"] == 1)
        & (result["days_since_last_visit"] <= 90)
        & (result["days_since_last_visit"] >= 0)
        & (result["segment"] == "other")
    )

    result.loc[one_time_patients, "segment"] = "one_time"

    # Определяем регулярных и ценных пациентов
    regular_patients = (
        (result["R_score"] >= 4)
        & (result["F_score"] >= 4)
        & (result["M_score"] >= 4)
        & (result["segment"] == "other")
    )

    result.loc[regular_patients, "segment"] = "regular_valuable"

    # Пациенты, которых стоит вернуть
    recency_limit = result["days_since_last_visit"].quantile(0.9)

    lost_patients = (
        (result["visits_count"] >= 2)
        & (result["days_since_last_visit"] > recency_limit)
        & (result["segment"] == "other")
    )

    result.loc[lost_patients, "segment"] = "lost_return"

    # Потенциал комплексного лечения
    complex_patients = (
        result["complex_treatment_potential"]
        & (result["segment"] == "other")
    )

    result.loc[
        complex_patients, "segment"
    ] = "complex_treatment_potential"

    # Незавершённое лечение
    # Пока нет достоверных данных о статусе завершения плана
    result["unfinished_treatment"] = False

    return result

def get_segments():
    df = get_patient_metrics()
    df = calculate_rfm_scores(df)

    db_path = (
        Path(__file__).resolve().parents[1]
        / "database"
        / "ilfa.duckdb"
    )

    con = duckdb.connect(str(db_path), read_only=True)
    query = """
        WITH classified_services AS (
            SELECT
                v.patient_id,
                CASE
                    WHEN LOWER(sl.service_raw) LIKE '%ортодонт%'
                        OR LOWER(sl.service_raw) LIKE '%элайнер%'
                        OR LOWER(sl.service_raw) LIKE '%брекет%'
                        OR LOWER(sl.service_raw) LIKE '%аппарат хааса%'
                        THEN 'orthodontics'

                    WHEN LOWER(sl.service_raw) LIKE '%удаление%'
                        OR LOWER(sl.service_raw) LIKE '%имплантац%'
                        OR LOWER(sl.service_raw) LIKE '%костн%'
                        OR LOWER(sl.service_raw) LIKE '%синус лифтинг%'
                        OR LOWER(sl.service_raw) LIKE '%пластика десны%'
                        OR LOWER(sl.service_raw) LIKE '%кюретаж%'
                        OR LOWER(sl.service_raw) LIKE '%цистэктомия%'
                        OR LOWER(sl.service_raw) LIKE '%резекция верхушки%'
                        THEN 'surgery'

                    WHEN LOWER(sl.service_raw) LIKE '%коронк%'
                        OR LOWER(sl.service_raw) LIKE '%винир%'
                        OR LOWER(sl.service_raw) LIKE '%протез%'
                        OR LOWER(sl.service_raw) LIKE '%мостовидн%'
                        OR LOWER(sl.service_raw) LIKE '%ортопедическ%'
                        THEN 'prosthetics'

                    WHEN LOWER(sl.service_raw) LIKE '%кариес%'
                        OR LOWER(sl.service_raw) LIKE '%препарирован%'
                        OR LOWER(sl.service_raw) LIKE '%реставрац%'
                        OR LOWER(sl.service_raw) LIKE '%эндодонт%'
                        OR LOWER(sl.service_raw) LIKE '%пломбирован%'
                        OR LOWER(sl.service_raw) LIKE '%пульпит%'
                        OR LOWER(sl.service_raw) LIKE '%периодонтит%'
                        OR LOWER(sl.service_raw) LIKE '%корневого канала%'
                        OR LOWER(sl.service_raw) LIKE '%корневых каналов%'
                        OR LOWER(sl.service_raw) LIKE '%ампутация пульпы%'
                        THEN 'therapy'

                    ELSE NULL
                END AS service_group
            FROM visits v
            JOIN service_lines sl
                ON v.visit_id = sl.visit_id
            WHERE sl.service_raw IS NOT NULL
        )

        SELECT patient_id
        FROM classified_services
        WHERE service_group IS NOT NULL
        GROUP BY patient_id
        HAVING COUNT(DISTINCT service_group) >= 2
    """

    complex_patient_ids = set(
        con.execute(query).fetchdf()["patient_id"]
    )

    con.close()

    return assign_segments(df, complex_patient_ids)


if __name__ == "__main__":
    result = get_segments()
    print(result["segment"].value_counts())