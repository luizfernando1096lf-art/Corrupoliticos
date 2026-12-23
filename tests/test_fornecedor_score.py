"""Testes do ranking explicável de fornecedores do dossiê."""
from __future__ import annotations

from src.audit.fornecedor_score import (
    contagem_por_nivel,
    ranking_fornecedores,
    resumo_fatores,
)


def _nota(cnpj: str, valor: float, **extra) -> dict:
    base = {
        "cnpj_cpf_fornecedor": cnpj,
        "fornecedor": f"FORNECEDOR {cnpj[-4:]}",
        "valor_liquido": valor,
        "valor_documento": valor,
        "valor_glosa": 0.0,
        "data_documento": "2025-03-10",
        "categoria": "Consultoria e Assessoria",
    }
    base.update(extra)
    return base


def test_ranking_soma_notas_e_exclui_sem_cnpj():
    despesas = [
        _nota("11222333000144", 1000.0),
        _nota("11222333000144", 500.0),
        _nota("", 9000.0),
    ]
    ranking = ranking_fornecedores(despesas, [])
    assert len(ranking) == 1
    item = ranking[0]
    assert item["cnpj"] == "11222333000144"
    assert item["notas"] == 2
    assert item["total"] == 1500.0


def test_sancao_ativa_entra_como_fator_e_pontua():
    despesas = [_nota("11222333000144", 5000.0)]
    indicios = [
        {
            "regra": "fornecedor_sancionado",
            "severidade": "alta",
            "cnpj_cpf_fornecedor": "11222333000144",
        }
    ]
    item = ranking_fornecedores(despesas, indicios)[0]
    assert item["score"] == 30
    assert any(fator["chave"] == "sancao_ativa" for fator in item["fatores"])
    assert "Sanção" in resumo_fatores(item)


def test_situacao_irregular_e_documento_cruzado_somam():
    despesas = [
        _nota(
            "11222333000144",
            10000.0,
            fornecedor_situacao="INAPTA",
            fornecedor_abertura="2025-01-01",
        )
    ]
    indicios = [
        {
            "regra": "documento_entre_parlamentares",
            "severidade": "alta",
            "cnpj_cpf_fornecedor": "11222333000144",
        }
    ]
    item = ranking_fornecedores(despesas, indicios)[0]
    chaves = {fator["chave"] for fator in item["fatores"]}
    assert {"situacao_inapta", "documento_entre_parlamentares"} <= chaves
    assert item["situacao"] == "INAPTA"
    assert item["score"] == 40


def test_ranking_ordena_por_score_e_limita():
    despesas = [
        _nota("11222333000144", 100.0),
        _nota("22333444000155", 200.0),
    ]
    indicios = [
        {
            "regra": "fornecedor_sancionado",
            "severidade": "alta",
            "cnpj_cpf_fornecedor": "22333444000155",
        }
    ]
    ranking = ranking_fornecedores(despesas, indicios, limite=1)
    assert len(ranking) == 1
    assert ranking[0]["cnpj"] == "22333444000155"
    assert ranking[0]["nivel"] in {"Atenção", "Alto", "Crítico"}


def test_contagem_por_nivel():
    ranking = [
        {"nivel": "Crítico"},
        {"nivel": "Atenção"},
        {"nivel": "Atenção"},
    ]
    assert contagem_por_nivel(ranking) == {
        "Crítico": 1,
        "Alto": 0,
        "Atenção": 2,
        "Baixo": 0,
    }
