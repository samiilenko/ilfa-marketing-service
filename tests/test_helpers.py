from decimal import Decimal
from datetime import date

from src.etl import parse_date, parse_decimal, normalized_text, service_key, patient_identity_key


def test_parse_date_russian_format():
    assert parse_date("06.11.2025") == date(2025, 11, 6)


def test_parse_decimal_comma():
    assert parse_decimal("1 250,50") == Decimal("1250.50")


def test_normalized_text_collapses_whitespace_and_case():
    assert normalized_text("  ОРТО   Услуга ") == "орто услуга"


def test_service_key_keeps_punctuation():
    assert service_key("Гигиена (временная)") == "гигиена (временная)"


def test_patient_identity_key_is_deterministic():
    assert patient_identity_key("Иванов", "Иван") == patient_identity_key(" Иванов ", "ИВАН")
