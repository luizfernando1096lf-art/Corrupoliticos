"""Testes de normalização de texto, datas e valores monetários."""
from __future__ import annotations

import datetime as dt
from decimal import Decimal

from src.utils.text import (
    clean_text,
    normalize_key,
    only_digits,
    parse_date,
    parse_money,
    slugify,
    truncate,
)


def test_normalize_key_remove_acentos_e_pontuacao() -> None:
    assert normalize_key("  João D'Ávila  ") == "JOAO D AVILA"
    assert normalize_key("Locomoção, Hospedagem e Alimentação") == (
        "LOCOMOCAO HOSPEDAGEM E ALIMENTACAO"
    )
    assert normalize_key(None) == ""


def test_slugify() -> None:
    assert slugify("José D'Ávila") == "jose-d-avila"
    assert slugify("   ") == "sem-nome"


def test_parse_money_formatos_brasileiros() -> None:
    assert parse_money("R$ 1.234,56") == Decimal("1234.56")
    assert parse_money("1.234,56") == Decimal("1234.56")
    assert parse_money("1234.56") == Decimal("1234.56")
    assert parse_money("1234") == Decimal("1234")
    assert parse_money("-R$ 120,00") == Decimal("-120.00")
    assert parse_money("(1.234,56)") == Decimal("-1234.56")
    assert parse_money("") == Decimal("0.00")
    assert parse_money(None) == Decimal("0.00")
    assert parse_money("texto inválido") == Decimal("0.00")


def test_parse_date_formatos_das_duas_casas() -> None:
    esperado = dt.date(2024, 1, 16)
    assert parse_date("2024-01-16") == esperado
    assert parse_date("2024-01-16T00:00:00") == esperado
    assert parse_date("16/01/2024") == esperado
    assert parse_date("16/01/2024 10:30") == esperado
    assert parse_date(dt.datetime(2024, 1, 16, 8, 0)) == esperado
    assert parse_date("") is None
    assert parse_date("16-01-2024") is None


def test_only_digits_e_clean_text() -> None:
    assert only_digits("12.345.678/0001-99") == "12345678000199"
    assert only_digits(None) == ""
    assert clean_text("  Empresa   LTDA \n") == "Empresa LTDA"
    assert truncate("abcdef", 4) == "abc…"
