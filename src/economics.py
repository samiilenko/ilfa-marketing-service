from segmentation import get_segments
import pandas as pd
import duckdb

def calculate_economics(df):
    result = (
        df.groupby("segment")
        .agg(
            patients_count=("patient_id", "count"),
            observed_ltv_total=("monetary_documented", "sum"),
            observed_ltv_average=("monetary_documented", "mean"),
            observed_ltv_median=("monetary_documented", "median"),
            average_visits_per_patient=("visits_count", "mean")
        )
        .reset_index()
    )

    total_ltv = result["observed_ltv_total"].sum()

    result["observed_ltv_share_percent"] = (
        result["observed_ltv_total"]
        / total_ltv
        * 100
    )

    total_patients = result["patients_count"].sum()

    result["patients_share_percent"] = (
            result["patients_count"]
            / total_patients
            * 100
    )

    result["documented_amount_per_visit"] = (
            result["observed_ltv_total"]
            / (
                    result["patients_count"]
                    * result["average_visits_per_patient"]
            )
    )

    result["economic_value_index"] = (
            result["observed_ltv_share_percent"]
            / result["patients_share_percent"]
    )

    repeat_counts = (
        df.assign(
            is_repeat=df["visits_count"] >= 2
        )
        .groupby("segment")["is_repeat"]
        .mean()
        * 100
    )

    result["repeat_rate_percent"] = (
        result["segment"]
        .map(repeat_counts)
    )

    result["priority_score"] = (
            result["economic_value_index"]
            * (
                    result["repeat_rate_percent"] / 100
            )
    )

    result["priority"] = "low"

    result.loc[
        result["priority_score"] >= 2,
        "priority"
    ] = "high"

    result.loc[
        (result["priority_score"] >= 0.5)
        & (result["priority_score"] < 2),
        "priority"
    ] = "medium"

    # Получаем даты всех визитов
    db_path = (
        __import__("pathlib").Path(__file__).resolve().parents[1]
        / "database"
        / "ilfa.duckdb"
    )

    con = duckdb.connect(str(db_path), read_only=True)

    visits = con.execute(
        """
        SELECT
            patient_id,
            visit_date
        FROM visits
        WHERE visit_date IS NOT NULL
        """
    ).fetchdf()

    con.close()

    visits["visit_date"] = pd.to_datetime(visits["visit_date"])

    # Сортируем визиты каждого профиля по дате
    visits = visits.sort_values(
        ["patient_id", "visit_date"]
    )

    # Первый визит каждого профиля
    first_visit = (
        visits
        .groupby("patient_id")["visit_date"]
        .min()
        .rename("first_visit")
    )

    visits = visits.join(
        first_visit,
        on="patient_id"
    )

    # Оставляем только визиты после первого
    repeat_visits = visits[
        visits["visit_date"] > visits["first_visit"]
    ].copy()

    # Первый повторный визит
    first_repeat = (
        repeat_visits
        .groupby("patient_id")["visit_date"]
        .min()
        .rename("first_repeat")
    )

    retention_df = df[
        ["patient_id", "segment"]
    ].copy()

    retention_df = retention_df.join(
        first_repeat,
        on="patient_id"
    )

    retention_df["first_visit"] = (
        retention_df["patient_id"]
        .map(first_visit)
    )

    retention_df["days_to_repeat"] = (
            retention_df["first_repeat"]
            - retention_df["first_visit"]
    ).dt.days

    snapshot_date = pd.Timestamp("2026-09-30")

    retention_df["retention_30"] = (
            (retention_df["first_visit"] <= snapshot_date - pd.Timedelta(days=30))
            & (retention_df["days_to_repeat"] <= 30)
    )

    retention_df["retention_90"] = (
            (retention_df["first_visit"] <= snapshot_date - pd.Timedelta(days=90))
            & (retention_df["days_to_repeat"] <= 90)
    )

    retention_df["retention_180"] = (
            (retention_df["first_visit"] <= snapshot_date - pd.Timedelta(days=180))
            & (retention_df["days_to_repeat"] <= 180)
    )

    retention_30_eligible = (
            retention_df["first_visit"]
            <= snapshot_date - pd.Timedelta(days=30)
    )

    retention_90_eligible = (
            retention_df["first_visit"]
            <= snapshot_date - pd.Timedelta(days=90)
    )

    retention_180_eligible = (
            retention_df["first_visit"]
            <= snapshot_date - pd.Timedelta(days=180)
    )

    retention_30 = (
            retention_df.loc[
                retention_30_eligible
            ]
            .groupby("segment")["retention_30"]
            .mean()
            * 100
    )

    retention_90 = (
            retention_df.loc[
                retention_90_eligible
            ]
            .groupby("segment")["retention_90"]
            .mean()
            * 100
    )

    retention_180 = (
            retention_df.loc[
                retention_180_eligible
            ]
            .groupby("segment")["retention_180"]
            .mean()
            * 100
    )

    result["retention_30_percent"] = (
        result["segment"]
        .map(retention_30)
    )

    result["retention_90_percent"] = (
        result["segment"]
        .map(retention_90)
    )

    result["retention_180_percent"] = (
        result["segment"]
        .map(retention_180)
    )

    return result


if __name__ == "__main__":
    df = get_segments()

    result = calculate_economics(df)

    print(result.to_string(index=False))