"""Testes do conector do Senado (lista JSON e CSV da CEAPS)."""
from __future__ import annotations

import datetime as dt
from decimal import Decimal

import pytest

from src.api.http import ApiError
from src.api.senado import SenadoClient, url_documento_ceaps

CSV_CEAPS = """\"Data de atualização: 01/02/2025 10:00\"
\"ANO\";\"MES\";\"SENADOR\";\"TIPO_DESPESA\";\"CNPJ_CPF\";\"FORNECEDOR\";\"DOCUMENTO\";\"DATA\";\"VALOR_REEMBOLSADO\";\"COD_DOCUMENTO\"
\"2024\";\"1\";\"JOSÉ D'ÁVILA\";\"Locomoção, Hospedagem e Alimentação\";\"12.345.678/0001-99\";\"EMPRESA A\";\"123\";\"16/01/2024\";\"1.234,56\";\"999\"
\"2024\";\"2\";\"MARIA SILVA\";\"Passagens Aéreas\";\"98.765.432/0001-10\";\"EMPRESA B\";\"456\";\"05/02/2024\";\"890,00\";\"1000\"
\"2024\";\"0\";\"MÊS INVÁLIDO\";\"Passagens Aéreas\";\"\";\"X\";\"1\";\"01/01/2024\";\"10,00\";\"1\"
\"2024\";\"3\";\"\";\"Sem senador\";\"\";\"X\";\"2\";\"01/03/2024\";\"10,00\";\"2\"
\"2024\";\"4\";\"SEM CODIGO\";\"Alimentação\";\"\";\"RESTAURANTE\";\"789\";\"10/04/2024\";\"50,00\";\"\"
"""


class FakeHttp:
    def __init__(self, *, json_payload=None, bytes_payload=b"", falhar_primeiro=False):
        self.json_payload = json_payload
        self.bytes_payload = bytes_payload
        self.falhar_primeiro = falhar_primeiro
        self.bytes_chamadas: list[str] = []
        self.json_chamadas: list[str] = []

    def get_json(self, path, *, params=None):
        self.json_chamadas.append(path)
        return self.json_payload

    def get_bytes(self, path, *, progress=None, chunk_size=65536):
        self.bytes_chamadas.append(path)
        if self.falhar_primeiro and len(self.bytes_chamadas) == 1:
            raise ApiError("HTTP 404 simulado")
        if progress:
            progress(len(self.bytes_payload), len(self.bytes_payload))
        return self.bytes_payload


def test_listar_senadores_interpreta_json() -> None:
    cliente = SenadoClient(min_interval=0)
    cliente.http = FakeHttp(
        json_payload={
            "ListaParlamentarEmExercicio": {
                "Parlamentares": {
                    "Parlamentar": [
                        {
                            "IdentificacaoParlamentar": {
                                "CodigoParlamentar": "5990",
                                "NomeParlamentar": "José D'Ávila",
                                "NomeCompletoParlamentar": "JOSÉ D'ÁVILA CARVALHO",
                                "SiglaPartidoParlamentar": "PSDB",
                                "UfParlamentar": "SP",
                                "UrlFotoParlamentar": "http://www.senado.leg.br/foto.jpg",
                                "EmailParlamentar": "jose@senado.leg.br",
                            }
                        },
                        {
                            "IdentificacaoParlamentar": {
                                "CodigoParlamentar": "5990",
                                "NomeParlamentar": "Duplicado",
                            }
                        },
                        {"IdentificacaoParlamentar": {"CodigoParlamentar": "", "NomeParlamentar": "X"}},
                    ]
                }
            }
        }
    )

    senadores = cliente.listar_senadores()

    assert len(senadores) == 1
    senador = senadores[0]
    assert senador.id_externo == "5990"
    assert senador.nome == "José D'Ávila"
    assert senador.nome_civil == "JOSÉ D'ÁVILA CARVALHO"
    assert senador.cargo == "Senador"
    assert senador.url_foto == "https://www.senado.leg.br/foto.jpg"
    assert cliente.http.json_chamadas == ["/senador/lista/atual.json"]


def test_listar_senadores_vazio_gera_erro() -> None:
    cliente = SenadoClient(min_interval=0)
    cliente.http = FakeHttp(json_payload={"ListaParlamentarEmExercicio": {"Parlamentares": {}}})
    with pytest.raises(ApiError):
        cliente.listar_senadores()


def test_parse_csv_ceaps() -> None:
    despesas = SenadoClient.parse_csv(CSV_CEAPS, 2024)

    assert len(despesas) == 3

    primeira = despesas[0]
    assert primeira.nome_parlamentar == "JOSÉ D'ÁVILA"
    assert primeira.ano == 2024
    assert primeira.mes == 1
    assert primeira.descricao_original == "Locomoção, Hospedagem e Alimentação"
    assert primeira.cnpj_cpf == "12345678000199"
    assert primeira.data_documento == dt.date(2024, 1, 16)
    assert primeira.valor_liquido == Decimal("1234.56")
    assert primeira.valor_documento == Decimal("1234.56")
    # O CSV do Senado não publica glosa: fica não informada, não zero.
    assert primeira.valor_glosa is None
    assert primeira.cod_documento == "999"
    assert primeira.id_externo_parlamentar == ""

    sem_codigo = despesas[-1]
    assert sem_codigo.cod_documento.startswith("789-2024-04-10-50.00-")
    assert sem_codigo.url_documento is None
    assert despesas[1].cod_documento == "1000"


@pytest.mark.parametrize(
    ("codigo", "esperado"),
    [
        ("2221244", "https://www6g.senado.leg.br/transparencia/sen/download/ceaps/documento/221244"),
        ("2248419", "https://www6g.senado.leg.br/transparencia/sen/download/ceaps/documento/248419"),
        ("2000001", "https://www6g.senado.leg.br/transparencia/sen/download/ceaps/documento/1"),
        (" 2220073 ", "https://www6g.senado.leg.br/transparencia/sen/download/ceaps/documento/220073"),
        ("2000000", None),
        ("1999999", None),
        ("", None),
        ("   ", None),
        (None, None),
        ("abc", None),
        ("2221244.0", None),
        ("22212 44", None),
    ],
)
def test_url_documento_ceaps(codigo, esperado) -> None:
    assert url_documento_ceaps(codigo) == esperado


def test_parse_csv_preenche_url_do_comprovante() -> None:
    csv_url = (
        '"ULTIMA ATUALIZACAO";"14/11/2026 02:01"\n'
        '"ANO";"MES";"SENADOR";"TIPO_DESPESA";"CNPJ_CPF";"FORNECEDOR";'
        '"DOCUMENTO";"DATA";"DETALHAMENTO";"VALOR_REEMBOLSADO";"COD_DOCUMENTO"\n'
        '"2024";"1";"ALAN RICK";"Aluguel";"66.970.229/0132-26";"CLARO";'
        '"470160";"17/01/2024";"";"583,58";"2221244"\n'
    )

    despesa = SenadoClient.parse_csv(csv_url, 2024)[0]

    assert despesa.url_documento == (
        "https://www6g.senado.leg.br/transparencia/sen/download/ceaps/documento/221244"
    )


def test_parse_csv_tolera_arquivo_vazio_ou_sem_cabecalho() -> None:
    assert SenadoClient.parse_csv("", 2024) == []
    assert SenadoClient.parse_csv("linha qualquer\noutra linha", 2024) == []


def test_baixar_despesas_ano_decodifica_latin1_e_usa_fallback() -> None:
    cliente = SenadoClient(min_interval=0)
    cliente.http = FakeHttp(
        bytes_payload=CSV_CEAPS.encode("latin-1"), falhar_primeiro=True
    )

    despesas = cliente.baixar_despesas_ano(2024)

    assert len(despesas) == 3
    assert len(cliente.http.bytes_chamadas) == 2
    assert "senado.gov.br" in cliente.http.bytes_chamadas[0]
    assert "senado.leg.br" in cliente.http.bytes_chamadas[1]
