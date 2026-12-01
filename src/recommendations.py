from segmentation import get_segments

def generate_recommendation(row):
    segment = row["segment"]

    if segment == "new":
        return "Предложить следующий визит и напомнить о продолжении наблюдения."

    if segment == "one_time":
        return "Напомнить о повторном визите и предложить записаться."

    if segment == "regular_valuable":
        return "Поддерживать регулярность визитов и предложить персональные условия."

    if segment == "lost_return":
        return "Связаться с пациентом и предложить вернуться на повторный визит."

    if segment == "complex_treatment_potential":
        return "Предложить консультацию врача для оценки комплексного плана лечения."

    if segment == "unfinished_treatment":
        return "Проверить статус лечения и предложить продолжить его."

    return "Необходима дополнительная аналитика."


def generate_recommendations(df):
    result = df.copy()

    result["recommendation"] = result.apply(
        generate_recommendation,
        axis=1
    )

    return result


if __name__ == "__main__":
    df = get_segments()

    result = generate_recommendations(df)

    print(
        result[
            [
                "patient_id",
                "segment",
                "recommendation"
            ]
        ]
        .groupby("segment")
        .head(3)
        .to_string(index=False)
    )