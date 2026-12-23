"""Testes do serviço de preços públicos de referência."""
from __future__ import annotations

import datetime as dt

from src.audit.local import analisar_linhas
from src.services import precos as P


def _obs(preco: float, unidade: str = "UN", dia: str = "2025-03-01") -> dict:
    return {
        "preco": preco,
        "quantidade": 1.0,
        "unidade": unidade,
        "data": dt.date.fromisoformat(dia),
        "estado": "DF",
        "orgao": "ORGAO TESTE",
    }


def test_parse_observacoes_normaliza_campos():
    linhas = [
        {
            "precoUnitario": "123.45",
            "quantidade": "2",
            "siglaUnidadeFornecimento": "un",
            "dataCompra": "2025-02-03",
            "estado": "sp",
            "nomeOrgao": "Orgao",
        },
        {"precoUnitario": 0, "siglaUnidadeFornecimento": "UN"},
        {"precoUnitario": None, "siglaUnidadeFornecimento": "UN"},
    ]
    observacoes = P.parse_observacoes(linhas)
    assert len(observacoes) == 1
    assert observacoes[0]["preco"] == 123.45
    assert observacoes[0]["unidade"] == "UN"
    assert observacoes[0]["data"] == dt.date(2025, 2, 3)
    assert observacoes[0]["estado"] == "SP"


def test_estatisticas_winsorizam_e_escolhem_unidade_mais_frequente():
    observacoes = [_obs(100 + i) for i in range(10)]
    observacoes += [_obs(10_000, unidade="M2"), _obs(20_000, unidade="M2")]
    stats = P.estatisticas_robustas(observacoes)
    assert stats["unidade"] == "UN"
    assert stats["amostra"] == 10
    assert stats["confiavel"] is True
    assert stats["mediana"] == 104.5
    assert stats["minimo"] == 100
    assert stats["maximo"] == 109


def test_estatisticas_sem_observacoes():
    stats = P.estatisticas_robustas([])
    assert stats["amostra"] == 0
    assert stats["mediana"] is None
    assert stats["confiavel"] is False


def test_quantidade_implicita():
    assert P.quantidade_implicita(8000, 320) == 25.0
    assert P.quantidade_implicita(100, 0) is None
    assert P.quantidade_implicita(0, 10) is None


def test_aplicar_referencia_anexa_evidencia_sem_mudar_severidade():
    indicio = {
        "regra": "sobrepreco",
        "severidade": "alta",
        "valor": 8000.0,
        "evidencia": "80,0x a mediana da categoria.",
    }
    referencia = {
        "categoria": "Hospedagem",
        "tipo": "servico",
        "codigo": "9946",
        "nome": "Reserva em hotéis",
        "unidade": "UN",
        "mediana": 320.0,
        "amostra": 1460,
        "periodo_inicio": dt.date(2024, 11, 1),
        "periodo_fim": dt.date(2026, 11, 1),
        "fonte": "Compras.gov.br — Dados Abertos",
        "url": "https://dadosabertos.compras.gov.br",
    }
    resultado = P.aplicar_referencia(indicio, referencia)
    assert resultado["severidade"] == "alta"
    assert resultado["quantidade_implicita"] == 25.0
    assert resultado["referencia_preco"]["mediana"] == 320.0
    assert "Referência pública" in resultado["evidencia"]
    assert "25,00" in resultado["evidencia"]


def test_aplicar_referencia_ignora_amostra_insuficiente():
    indicio = {"valor": 500.0, "evidencia": "x"}
    referencia = {"categoria": "X", "mediana": 10.0, "amostra": 3}
    resultado = P.aplicar_referencia(indicio, referencia)
    assert "referencia_preco" not in resultado
    assert resultado["evidencia"] == "x"


def test_catalogo_e_categorias_sem_referencia():
    catalogo = P.catalogo_referencias()
    categorias = {item["categoria"] for item in catalogo}
    assert "Hospedagem" in categorias
    assert "Alimentação" in categorias
    assert "Combustíveis e Lubrificantes" not in categorias
    sem = {item["categoria"] for item in P.categorias_sem_referencia()}
    assert "Combustíveis e Lubrificantes" in sem
    assert "Locomoção, Hospedagem e Alimentação" in sem


class _RepoFalso:
    def __init__(self) -> None:
        self.gravados: list[dict] = []

    def upsert_precos_referencia(self, registros):
        self.gravados.extend(registros)
        return len(registros)


class _ClienteFalso:
    def __init__(self, quantidade: int = 10) -> None:
        self.quantidade = quantidade

    def get_json(self, path, *, params=None):
        assert params["tamanhoPagina"] >= 10
        return {
            "resultado": [
                {
                    "precoUnitario": 300 + i,
                    "quantidade": 1,
                    "siglaUnidadeFornecimento": "UN",
                    "dataCompra": "2025-06-01",
                    "estado": "DF",
                    "nomeOrgao": "ORGAO",
                }
                for i in range(self.quantidade)
            ],
            "totalRegistros": self.quantidade,
        }


def test_atualizar_referencias_grava_cache():
    repo = _RepoFalso()
    resultado = P.atualizar_referencias(
        repo, categorias=["Hospedagem"], client=_ClienteFalso(10)
    )
    assert resultado["atualizadas"] == 1
    assert resultado["falhas"] == []
    linha = repo.gravados[0]
    assert linha["categoria"] == "Hospedagem"
    assert linha["amostra"] == 10
    assert linha["mediana"] == 304.5
    assert linha["erro"] is None


def test_atualizar_referencias_sinaliza_amostra_insuficiente():
    repo = _RepoFalso()
    resultado = P.atualizar_referencias(
        repo, categorias=["Hospedagem"], client=_ClienteFalso(3)
    )
    assert resultado["atualizadas"] == 1
    assert resultado["falhas"]
    assert "amostra insuficiente" in resultado["falhas"][0]
    assert repo.gravados[0]["amostra"] == 3


def _linha_hotel(valor: float, *, categoria: str = "Hospedagem", uf: str = "SP") -> dict:
    return {
        "despesa_id": int(valor),
        "parlamentar_id": 1,
        "parlamentar": "Parlamentar Teste",
        "partido": "ABC",
        "uf": uf,
        "cargo": "Deputado Federal",
        "categoria": categoria,
        "fonte": "camara",
        "ano": 2025,
        "mes": 6,
        "data_documento": dt.date(2025, 6, 10),
        "documento": f"DOC{int(valor)}",
        "fornecedor": "HOTEL TESTE",
        "cnpj_cpf_fornecedor": "11222333000144",
        "valor": valor,
        "valor_documento": valor,
        "valor_glosa": 0,
    }


def test_auditoria_local_anexa_referencia_publica():
    linhas = [_linha_hotel(1000.0) for _ in range(12)]
    linhas.append(_linha_hotel(8000.0))
    precos = {
        "Hospedagem": {
            "categoria": "Hospedagem",
            "nome": "Reserva em hotéis",
            "tipo": "servico",
            "codigo": "9946",
            "unidade": "UN",
            "mediana": 320.0,
            "amostra": 1460,
            "periodo_inicio": dt.date(2024, 11, 1),
            "periodo_fim": dt.date(2026, 11, 1),
            "fonte": "Compras.gov.br — Dados Abertos",
            "url": "https://dadosabertos.compras.gov.br",
        }
    }
    relatorio = analisar_linhas(linhas, precos=precos)
    sobrepreco = [i for i in relatorio["indicios"] if i["regra"] == "sobrepreco"]
    assert len(sobrepreco) == 1
    item = sobrepreco[0]
    assert item["valor"] == 8000.0
    assert item["quantidade_implicita"] == 25.0
    assert item["referencia_preco"]["amostra"] == 1460
    assert "Referência pública" in item["evidencia"]
