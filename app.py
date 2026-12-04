import sys
from pathlib import Path

import pandas as pd
import streamlit as st

# Путь к папке с Python-модулями
PROJECT_DIR = Path(__file__).resolve().parent
SRC_DIR = PROJECT_DIR / "src"

sys.path.insert(0, str(SRC_DIR))

# Импортируем функции из вашего проекта
from segmentation import get_segments
from recommendations import generate_recommendations
from economics import calculate_economics


# Настройки страницы
st.set_page_config(
    page_title="ILFA — Аналитика пациентов",
    page_icon="🦷",
    layout="wide"
)


# Названия сегментов для отображения
SEGMENT_NAMES = {
    "regular_valuable": "Регулярные и ценные",
    "complex_treatment_potential": "Потенциал комплексного лечения",
    "one_time": "Однократные посетители",
    "lost_return": "Потенциал возвращения",
    "new": "Новые пациенты",
    "other": "Другие профили",
}


def display_segment(value):
    return SEGMENT_NAMES.get(value, value)


# Загружаем настоящие результаты расчётов
@st.cache_data(ttl=60)
def load_project_data():
    segments = get_segments()

    recommendations = generate_recommendations(
        segments.copy()
    )

    economics = calculate_economics(
        segments.copy()
    )

    return segments, recommendations, economics


# Заголовок
st.title("🦷 ILFA — Аналитика пациентов")
st.caption(
    "Панель маркетинговой аналитики стоматологической клиники"
)

# Боковая панель
with st.sidebar:
    st.title("ILFA")
    st.caption("Маркетинг, который помнит каждого пациента")

    page = st.radio(
        "Разделы",
        [
            "Обзор",
            "Сегментация",
            "Экономика",
            "Рекомендации"
        ]
    )

    if st.button("Обновить данные"):
        st.cache_data.clear()
        st.rerun()


# Получаем данные
try:
    segments, recommendations, economics = load_project_data()

except Exception as error:
    st.error("Не удалось загрузить данные проекта.")
    st.exception(error)
    st.info(
        "Проверьте, что база DuckDB находится в папке database, "
        "а Python-модули — в папке src."
    )
    st.stop()


# Проверяем наличие основных данных
if segments.empty:
    st.warning("В проекте пока нет данных для отображения.")
    st.stop()

if "segment" not in segments.columns:
    st.error("В таблице сегментов отсутствует колонка segment.")
    st.stop()


# Общие показатели
patients_count = len(segments)
segments_count = segments["segment"].nunique()

regular_count = (
    segments["segment"] == "regular_valuable"
).sum()

documented_total = (
    economics["observed_ltv_total"].sum()
    if "observed_ltv_total" in economics.columns
    else segments["monetary_documented"].sum()
    if "monetary_documented" in segments.columns
    else 0
)


# --------------------------------------------------
# СТРАНИЦА 1. ОБЗОР
# --------------------------------------------------

if page == "Обзор":

    st.header("Общая картина")

    col1, col2, col3, col4 = st.columns(4)

    col1.metric(
        "Профили пациентов",
        f"{patients_count:,}".replace(",", " ")
    )

    col2.metric(
        "Количество сегментов",
        segments_count
    )

    col3.metric(
        "Регулярные и ценные",
        regular_count
    )

    col4.metric(
        "Документированная сумма",
        f"{documented_total:,.0f} ₽".replace(",", " ")
    )

    st.divider()

    st.subheader("Распределение профилей по сегментам")

    segment_counts = (
        segments["segment"]
        .value_counts()
        .rename_axis("Сегмент")
        .reset_index(name="Количество")
    )

    segment_counts["Сегмент"] = (
        segment_counts["Сегмент"].map(display_segment)
    )

    col1, col2 = st.columns([1, 2])

    with col1:
        st.dataframe(
            segment_counts,
            hide_index=True,
            use_container_width=True
        )

    with col2:
        st.bar_chart(
            segment_counts.set_index("Сегмент"),
            color="#3987E8"
        )

    st.divider()

    st.subheader("Экономические показатели")

    if "observed_ltv_total" in economics.columns:
        st.bar_chart(
            economics.set_index("segment")[
                "observed_ltv_total"
            ],
            color="#20A879"
        )

    if "retention_180_percent" in economics.columns:
        st.subheader("Удержание за 180 дней")

        retention = economics[
            ["segment", "retention_180_percent"]
        ].dropna()

        retention = retention.set_index("segment")

        st.bar_chart(
            retention,
            color="#8B68D8"
        )


# --------------------------------------------------
# СТРАНИЦА 2. СЕГМЕНТАЦИЯ
# --------------------------------------------------

elif page == "Сегментация":

    st.header("Сегментация пациентов")

    st.write(
        "Распределение предварительных профилей "
        "на основе RFM-оценок и дополнительных критериев."
    )

    selected_segment = st.selectbox(
        "Выберите сегмент",
        ["Все сегменты"] + list(segments["segment"].unique()),
        format_func=lambda x: (
            x if x == "Все сегменты" else display_segment(x)
        )
    )

    if selected_segment == "Все сегменты":
        filtered = segments.copy()
    else:
        filtered = segments[
            segments["segment"] == selected_segment
        ].copy()

    st.metric(
        "Количество профилей",
        len(filtered)
    )

    st.dataframe(
        filtered,
        hide_index=True,
        use_container_width=True
    )


# --------------------------------------------------
# СТРАНИЦА 3. ЭКОНОМИКА
# --------------------------------------------------

elif page == "Экономика":

    st.header("Экономика и удержание")

    st.write(
        "Экономические показатели рассчитаны "
        "по документированным суммам услуг."
    )

    economics_display = economics.copy()

    if "segment" in economics_display.columns:
        economics_display["segment"] = (
            economics_display["segment"].map(display_segment)
        )

    st.dataframe(
        economics_display,
        hide_index=True,
        use_container_width=True
    )

    if "observed_ltv_total" in economics.columns:
        st.subheader("Документированные суммы по сегментам")

        chart_data = economics[
            ["segment", "observed_ltv_total"]
        ].copy()

        chart_data["segment"] = (
            chart_data["segment"].map(display_segment)
        )

        st.bar_chart(
            chart_data.set_index("segment"),
            color="#20A879"
        )

    retention_columns = [
        "retention_30_percent",
        "retention_90_percent",
        "retention_180_percent"
    ]

    available_columns = [
        column for column in retention_columns
        if column in economics.columns
    ]

    if available_columns:
        st.subheader("Удержание пациентов")

        retention_data = economics[
            ["segment"] + available_columns
        ].copy()

        retention_data["segment"] = (
            retention_data["segment"].map(display_segment)
        )

        retention_data = retention_data.set_index("segment")

        retention_data = retention_data.rename(
            columns={
                "retention_30_percent": "30 дней",
                "retention_90_percent": "90 дней",
                "retention_180_percent": "180 дней"
            }
        )

        st.bar_chart(retention_data)


# --------------------------------------------------
# СТРАНИЦА 4. РЕКОМЕНДАЦИИ
# --------------------------------------------------

elif page == "Рекомендации":

    st.header("Маркетинговые рекомендации")

    st.write(
        "Рекомендации формируются на основе "
        "принадлежности профиля к сегменту."
    )

    if "segment" not in recommendations.columns:
        st.error("В таблице рекомендаций нет колонки segment.")

    else:
        recommendation_column = (
            "recommendation"
            if "recommendation" in recommendations.columns
            else None
        )

        if recommendation_column is None:
            st.dataframe(
                recommendations,
                hide_index=True,
                use_container_width=True
            )
        else:
            recommendation_table = (
                recommendations[
                    ["segment", recommendation_column]
                ]
                .drop_duplicates()
                .copy()
            )

            recommendation_table["segment"] = (
                recommendation_table["segment"].map(display_segment)
            )

            recommendation_table = recommendation_table.rename(
                columns={
                    "segment": "Сегмент",
                    recommendation_column: "Рекомендация"
                }
            )

            st.dataframe(
                recommendation_table,
                hide_index=True,
                use_container_width=True
            )


# Нижнее примечание
st.divider()

st.caption(
    "ILFA · Демонстрационный аналитический прототип. "
    "Профили являются предварительными. "
    "Документированные суммы не являются подтверждёнными оплатами "
    "или прибылью. Автоматическая отправка сообщений не реализована."
)