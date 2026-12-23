"""Testes de identidade das despesas (hash de deduplicação)."""
from __future__ import annotations

import datetime as dt
from decimal import Decimal

import pytest

from src.api.models import DespesaDTO, FONTE_CAMARA, FONTE_SENADO


def _despesa_camara(**ajustes) -> DespesaDTO:
    dados = dict(
        fonte=FONTE_CAMARA,
        id_externo_parlamentar="204554",
        ano=2024,
        mes=1,
        descricao_original="PASSAGENS AÉREAS",
        fornecedor="GOL LINHAS AÉREAS S.A.",
        cnpj_cpf="07575651000186",
        documento="123456",
        cod_documento="987654-1",
        data_documento=dt.date(2024, 1, 16),
        valor_documento=Decimal("1234.56"),
        valor_liquido=Decimal("1234.56"),
    )
    dados.update(ajustes)
    return DespesaDTO(**dados)


def test_hash_estavel_e_formato_sha256() -> None:
    primeira = _despesa_camara().hash_unico()
    segunda = _despesa_camara().hash_unico()
    assert primeira == segunda
    assert len(primeira) == 64
    assert all(ch in "0123456789abcdef" for ch in primeira)


@pytest.mark.parametrize(
    "ajuste",
    [
        {"cod_documento": "987654-2"},
        {"documento": "999999"},
        {"valor_documento": Decimal("1234.57")},
        {"data_documento": dt.date(2024, 1, 17)},
        {"fornecedor": "OUTRA EMPRESA"},
        {"descricao_original": "HOSPEDAGEM"},
        {"id_externo_parlamentar": "204555"},
        {"ano": 2023},
        {"mes": 2},
    ],
)
def test_hash_muda_quando_a_nota_muda(ajuste: dict) -> None:
    assert _despesa_camara().hash_unico() != _despesa_camara(**ajuste).hash_unico()


def test_hash_ignora_glosa_para_atualizar_a_mesma_nota() -> None:
    sem_glosa = _despesa_camara(valor_glosa=Decimal("0.00")).hash_unico()
    com_glosa = _despesa_camara(valor_glosa=Decimal("300.00")).hash_unico()
    assert sem_glosa == com_glosa


def test_hash_ignora_dados_de_voo_para_complementar_a_mesma_nota() -> None:
    sem_voo = _despesa_camara().hash_unico()
    com_voo = _despesa_camara(
        passageiro="MARIA SILVA",
        trecho="BSB/GRU/BSB",
        localizador="ABC123",
        voo="8084",
        data_voo=dt.date(2024, 1, 16),
        detalhe_voo="detalhe publicado",
    ).hash_unico()
    assert sem_voo == com_voo


def test_hash_do_senado_usa_nome_normalizado() -> None:
    base = dict(
        fonte=FONTE_SENADO,
        id_externo_parlamentar="",
        ano=2024,
        mes=3,
        descricao_original="Locomoção, Hospedagem e Alimentação",
        fornecedor="EMPRESA A",
        cnpj_cpf="12345678000199",
        documento="77",
        cod_documento="CODSENADO",
        data_documento=dt.date(2024, 3, 5),
        valor_documento=Decimal("250.00"),
        valor_liquido=Decimal("250.00"),
        nome_parlamentar="José D'Ávila",
    )
    primeira = DespesaDTO(**base).hash_unico()
    com_acento_diferente = DespesaDTO(**{**base, "nome_parlamentar": "JOSE D AVILA"}).hash_unico()
    outro_senador = DespesaDTO(**{**base, "nome_parlamentar": "Maria Silva"}).hash_unico()
    assert primeira == com_acento_diferente
    assert primeira != outro_senador
