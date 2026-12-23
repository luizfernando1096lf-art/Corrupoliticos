"""Testes da taxonomia de categorias com descrições reais observadas."""
from __future__ import annotations

import pytest

from src.api.categorias import (
    CATEGORIAS,
    CORES,
    OUTROS,
    cor_categoria,
    normalizar_categoria,
)


@pytest.mark.parametrize(
    ("descricao", "esperado"),
    [
        ("PASSAGENS AÉREAS", "Passagens Aéreas"),
        ("Passagem aérea", "Passagens Aéreas"),
        ("PASSAGENS TERRESTRES, MARÍTIMAS E FLUVIAIS", "Passagens Terrestres, Marítimas e Fluviais"),
        ("COMBUSTÍVEIS E LUBRIFICANTES", "Combustíveis e Lubrificantes"),
        ("LOCAÇÃO DE VEÍCULOS E AERONAVES", "Locação de Veículos e Aeronaves"),
        ("TÁXI, PEDÁGIO E ESTACIONAMENTO", "Táxi, Pedágio e Estacionamento"),
        ("ALIMENTAÇÃO", "Alimentação"),
        ("HOSPEDAGEM", "Hospedagem"),
        ("ALUGUEL DE IMÓVEIS", "Aluguel de Escritório"),
        ("MANUTENÇÃO DE ESCRITÓRIO", "Manutenção de Escritório"),
        ("MATERIAL DE CONSUMO", "Material de Escritório e Serviços Postais"),
        ("DIVULGAÇÃO DA ATIVIDADE PARLAMENTAR", "Divulgação"),
        ("CONSULTORIA E ASSESSORIA", "Consultoria e Assessoria"),
        ("TELEFONIA", "Telefonia e Internet"),
        ("SEGURANÇA PRIVADA", "Segurança"),
        ("AUXÍLIO-MORADIA", "Auxílio-Moradia"),
        ("CURSOS, PALESTRAS E EVENTOS", "Cursos e Eventos"),
        ("DESPESA NÃO MAPEADA", OUTROS),
        ("", OUTROS),
        (None, OUTROS),
    ],
)
def test_normalizar_categoria(descricao: str | None, esperado: str) -> None:
    assert normalizar_categoria(descricao) == esperado


def test_categoria_agregada_do_senado_nao_infla_combustiveis() -> None:
    """A CEAPS publica locomoção/hospedagem/alimentação em uma única rubrica."""
    descricao = "Locomoção, Hospedagem e Alimentação"
    assert normalizar_categoria(descricao) == "Locomoção, Hospedagem e Alimentação"
    assert normalizar_categoria(descricao) != "Combustíveis e Lubrificantes"


def test_cores_unicas_e_fallback() -> None:
    nomes = [info.nome for info in CATEGORIAS]
    assert len(nomes) == len(set(nomes))
    assert all(cor_categoria(nome) for nome in nomes)
    assert len(set(CORES.values())) == len(CORES)
    assert cor_categoria("categoria inexistente") == CORES[OUTROS]
