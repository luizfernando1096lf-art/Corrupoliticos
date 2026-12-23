"""Testes do conector da Câmara dos Deputados (sem rede)."""
from __future__ import annotations

import datetime as dt
from decimal import Decimal

from src.api.camara import CamaraClient


class FakeHttp:
    """Substitui o HttpClient para exercitar o parser sem acessar a rede."""

    def __init__(self, paginas=None, payload=None):
        self.paginas = paginas or []
        self.payload = payload
        self.chamadas: list[dict] = []

    def paginate(self, path, **kwargs):
        self.chamadas.append({"path": path, **kwargs})
        if self.payload is not None:
            return self.payload
        return self.paginas.pop(0) if self.paginas else []

    def get_json(self, path, *, params=None):
        self.chamadas.append({"path": path, "params": params})
        return self.payload


def test_listar_deputados_pagina_e_deduplica() -> None:
    cliente = CamaraClient(min_interval=0)
    cliente.http = FakeHttp(
        payload=[
            {
                "id": 204554,
                "nome": "  José D'Ávila  ",
                "siglaPartido": "PSDB",
                "siglaUf": "SP",
                "urlFoto": "http://www.camara.leg.br/foto.jpg",
                "email": "jose@camara.leg.br",
            },
            {
                "id": 204554,
                "nome": "Duplicado",
                "siglaPartido": "X",
                "siglaUf": "RJ",
            },
            {
                "id": 123456,
                "nome": "",
                "siglaPartido": "PT",
                "siglaUf": "MG",
            },
            {
                "id": 987654,
                "nome": "Maria Silva",
                "siglaPartido": "PL",
                "siglaUf": "BA",
                "urlFoto": "",
                "email": "",
            },
        ]
    )

    deputados = cliente.listar_deputados()

    assert [d.id_externo for d in deputados] == ["204554", "987654"]
    primeiro = deputados[0]
    assert primeiro.nome == "José D'Ávila"
    assert primeiro.partido == "PSDB"
    assert primeiro.uf == "SP"
    assert primeiro.url_foto == "https://www.camara.leg.br/foto.jpg"
    assert primeiro.email == "jose@camara.leg.br"
    assert primeiro.cargo == "Deputado Federal"
    assert primeiro.fonte == "camara"

    assert len(cliente.http.chamadas) == 1
    chamada = cliente.http.chamadas[0]
    assert chamada["path"] == "/deputados"
    assert chamada["params"]["itens"] == 100
    assert chamada["page_size"] == 100


def test_nome_civil_deputado_interpreta_detalhe() -> None:
    cliente = CamaraClient(min_interval=0)
    cliente.http = FakeHttp(
        payload={
            "dados": {
                "id": 220669,
                "nomeCivil": "  LUIZ EDUARDO DE QUEIROZ CAMPOS DA FONTE ALBUQUERQUE  ",
                "ultimoStatus": {"nome": "Lula da Fonte"},
            }
        }
    )

    assert (
        cliente.nome_civil_deputado("220669")
        == "LUIZ EDUARDO DE QUEIROZ CAMPOS DA FONTE ALBUQUERQUE"
    )
    assert cliente.http.chamadas[0]["path"] == "/deputados/220669"


def test_nome_civil_deputado_sem_detalhe_devolve_none() -> None:
    cliente = CamaraClient(min_interval=0)
    cliente.http = FakeHttp(payload={"dados": None})
    assert cliente.nome_civil_deputado("1") is None


def test_parse_despesa_normaliza_valores_e_url() -> None:
    despesa = CamaraClient._parse_despesa(
        {
            "ano": 2024,
            "mes": 1,
            "tipoDespesa": "PASSAGENS AÉREAS",
            "nomeFornecedor": "GOL LINHAS AÉREAS S.A.",
            "cnpjCpfFornecedor": "07.575.651/0001-86",
            "numDocumento": "123456",
            "codDocumento": 987654,
            "parcela": 1,
            "dataDocumento": "2024-01-16",
            "valorDocumento": "1.234,56",
            "valorLiquido": "-1.234,56",
            "urlDocumento": "http://www.camara.leg.br/doc/123",
        },
        "204554",
        2024,
    )

    assert despesa is not None
    assert despesa.ano == 2024
    assert despesa.mes == 1
    assert despesa.valor_documento == Decimal("1234.56")
    # A API devolve valorLiquido negativo; o banco guarda sempre positivo.
    assert despesa.valor_liquido == Decimal("1234.56")
    # Sem valorGlosa, a diferença entre face e líquido é a glosa derivada.
    assert despesa.valor_glosa == Decimal("0.00")
    assert despesa.data_documento == dt.date(2024, 1, 16)
    assert despesa.cnpj_cpf == "07575651000186"
    assert despesa.cod_documento == "987654-1"
    assert despesa.url_documento.startswith("https://")
    assert despesa.id_externo_parlamentar == "204554"


def test_parse_despesa_le_valor_glosa_informado() -> None:
    despesa = CamaraClient._parse_despesa(
        {
            "mes": 3,
            "tipoDespesa": "HOSPEDAGEM",
            "valorDocumento": "1.000,00",
            "valorLiquido": "-700,00",
            "valorGlosa": "300,00",
        },
        "1",
        2024,
    )
    assert despesa is not None
    assert despesa.valor_documento == Decimal("1000.00")
    assert despesa.valor_liquido == Decimal("700.00")
    assert despesa.valor_glosa == Decimal("300.00")


def test_parse_despesa_deriva_glosa_quando_campo_ausente() -> None:
    despesa = CamaraClient._parse_despesa(
        {
            "mes": 3,
            "tipoDespesa": "HOSPEDAGEM",
            "valorDocumento": "1.000,00",
            "valorLiquido": "-700,00",
        },
        "1",
        2024,
    )
    assert despesa is not None
    assert despesa.valor_glosa == Decimal("300.00")


def test_parse_despesa_parcelas_tem_hashes_diferentes() -> None:
    base = {
        "ano": 2024,
        "mes": 2,
        "tipoDespesa": "HOSPEDAGEM",
        "nomeFornecedor": "HOTEL X",
        "numDocumento": "77",
        "codDocumento": "555",
        "valorDocumento": 300,
        "valorLiquido": -300,
    }
    parcela_1 = CamaraClient._parse_despesa({**base, "parcela": 1}, "1", 2024)
    parcela_2 = CamaraClient._parse_despesa({**base, "parcela": 2}, "1", 2024)
    assert parcela_1 is not None and parcela_2 is not None
    assert parcela_1.cod_documento == "555-1"
    assert parcela_2.cod_documento == "555-2"
    assert parcela_1.hash_unico() != parcela_2.hash_unico()


def test_parse_despesa_invalida_retorna_none() -> None:
    assert CamaraClient._parse_despesa({"mes": 0}, "1", 2024) is None
    assert CamaraClient._parse_despesa({"mes": 13}, "1", 2024) is None
    sem_descricao = CamaraClient._parse_despesa(
        {"mes": 5, "valorDocumento": 10}, "1", 2024
    )
    assert sem_descricao is not None
    assert sem_descricao.descricao_original == "Despesa sem descrição"


def test_despesas_deputado_monta_dtos() -> None:
    cliente = CamaraClient(min_interval=0)
    cliente.http = FakeHttp(
        paginas=[
            [
                {
                    "ano": 2024,
                    "mes": 1,
                    "tipoDespesa": "COMBUSTÍVEIS E LUBRIFICANTES",
                    "nomeFornecedor": "POSTO A",
                    "valorDocumento": "100,00",
                    "valorLiquido": "-100,00",
                },
                {"ano": 2024, "mes": 0, "tipoDespesa": "IGNORAR"},
            ]
        ]
    )

    despesas = cliente.despesas_deputado("204554", 2024)

    assert len(despesas) == 1
    assert despesas[0].valor_liquido == Decimal("100.00")
    chamada = cliente.http.chamadas[0]
    assert chamada["path"] == "/deputados/204554/despesas"
    assert chamada["params"]["ano"] == 2024
    assert chamada["params"]["itens"] == 100
