"""Testes do grafo de vínculos (fornecedor, contatos, sócios e parlamentar)."""
from __future__ import annotations

from src.audit.grafo import componentes_conexas, construir_grafo


def test_grafo_liga_parlamentar_fornecedor_e_socio_do_cache():
    despesas = [
        {
            "parlamentar_id": 7,
            "parlamentar": "DEPUTADO TESTE",
            "cnpj_cpf_fornecedor": "11222333000181",
            "fornecedor": "EMPRESA A",
            "valor_liquido": 1000.0,
        },
        {
            "parlamentar_id": 8,
            "parlamentar": "OUTRO DEPUTADO",
            "cnpj_cpf_fornecedor": "60746948000112",
            "fornecedor": "EMPRESA B",
            "valor_liquido": 500.0,
        },
    ]
    cache = {
        "11222333000181": {
            "endereco": "RUA UM, 10",
            "telefone": "6133334444",
            "email": "contato@a.com",
            "socios": [{"nome": "SOCIO COMUM"}],
        },
        "60746948000112": {"socios": [{"nome": "SOCIO COMUM"}]},
    }

    nos, arestas = construir_grafo(despesas, cache)
    tipos = {no.tipo for no in nos}
    assert {"parlamentar", "fornecedor", "socio", "endereco", "telefone", "email"} <= tipos
    assert any(a.tipo == "socio" for a in arestas)

    # O sócio comum aproxima os dois fornecedores na mesma componente.
    componentes = componentes_conexas(nos, arestas)
    maior = max(componentes, key=len)
    assert len(maior) >= 5


def test_grafo_sem_cache_ainda_liga_parlamentar_ao_fornecedor():
    despesas = [
        {
            "parlamentar_id": 1,
            "parlamentar": "A",
            "cnpj_cpf_fornecedor": "11222333000181",
            "fornecedor": "EMPRESA",
            "valor_liquido": 10.0,
        }
    ]
    nos, arestas = construir_grafo(despesas)
    assert len(nos) == 2
    assert [(a.origem, a.destino, a.tipo) for a in arestas] == [
        ("parlamentar:1", "fornecedor:11222333000181", "contrato")
    ]
