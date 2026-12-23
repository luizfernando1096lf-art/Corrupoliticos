"""Testes da extração de passageiro, trecho e data de voo."""
from __future__ import annotations

import datetime as dt

from src.api.camara import CamaraClient
from src.api.senado import SenadoClient
from src.services.voos import (
    consolidar_voos_camara,
    documento_confiavel,
    parse_detalhamento_senado,
)
from src.utils.text import normalize_documento


def test_normalize_documento_remove_prefixo_e_espacos() -> None:
    assert normalize_documento("Bilhete: 9572213579280") == "9572213579280"
    assert normalize_documento(" BILHETE : XGEE5L ") == "XGEE5L"
    assert normalize_documento("9572213579280") == "9572213579280"
    assert normalize_documento("") == ""
    assert normalize_documento(None) == ""


def test_parse_detalhamento_senado_um_trecho() -> None:
    detalhe = parse_detalhamento_senado(
        "Companhia Aérea: Aerotur Serviços, Localizador: COKLPL. "
        "Passageiros: ALESSANDRO VIEIRA (Matrícula 341487, PARLAMENTAR), "
        "Voo: 3000 - CGH/BSB - 03/03/2026;"
    )

    assert detalhe.passageiro == "ALESSANDRO VIEIRA"
    assert detalhe.trecho == "CGH/BSB"
    assert detalhe.localizador == "COKLPL"
    assert detalhe.voo == "3000"
    assert detalhe.data_voo == dt.date(2026, 3, 3)
    assert "Localizador: COKLPL" in (detalhe.detalhe or "")


def test_parse_detalhamento_senado_varios_trechos() -> None:
    detalhe = parse_detalhamento_senado(
        "Companhia Aérea: LATAM, Localizador: HDVINK. Passageiros: "
        "JOSÉ ROBERTO OLIVEIRA FARO (Matrícula 397146, PARLAMENTAR), "
        "Voo: 3705 - BELÉM/BRASÍLIA - 07/01/2026; "
        "JOSÉ ROBERTO OLIVEIRA FARO (Matrícula 397146, PARLAMENTAR), "
        "Voo: 3706 - BRASÍLIA/BELÉM - 08/01/2026;"
    )

    assert detalhe.passageiro == "JOSÉ ROBERTO OLIVEIRA FARO"
    assert detalhe.trecho == "BELÉM/BRASÍLIA; BRASÍLIA/BELÉM"
    assert detalhe.voo == "3705; 3706"
    assert detalhe.data_voo == dt.date(2026, 1, 7)


def test_parse_detalhamento_senado_sem_dados() -> None:
    assert parse_detalhamento_senado("").vazio()
    assert parse_detalhamento_senado(None).vazio()
    assert parse_detalhamento_senado("Sem detalhamento publicado").vazio()


def test_consolidar_voos_camara_agrupa_e_deduplica() -> None:
    registros = [
        {
            "documento": "Bilhete: 123",
            "passageiro": "MARIA SILVA;",
            "trecho": "BSB/GRU/BSB",
            "url_documento": None,
            "nome_parlamentar": "Maria",
        },
        {
            "documento": "123",
            "passageiro": "MARIA SILVA",
            "trecho": "BSB/GRU/BSB",
            "url_documento": "https://exemplo.invalid/nota.pdf",
            "nome_parlamentar": "Maria",
        },
        {
            "documento": "Bilhete: 456",
            "passageiro": None,
            "trecho": None,
            "url_documento": None,
            "nome_parlamentar": "João",
        },
    ]

    detalhes = consolidar_voos_camara(registros)

    assert set(detalhes) == {"123"}
    assert detalhes["123"]["passageiro"] == "MARIA SILVA"
    assert detalhes["123"]["trecho"] == "BSB/GRU/BSB"
    assert detalhes["123"]["url_documento"] == "https://exemplo.invalid/nota.pdf"


def test_documento_confiavel_rejeita_placeholders() -> None:
    assert not documento_confiavel("SN")
    assert not documento_confiavel("S/N")
    assert not documento_confiavel("NS")
    assert not documento_confiavel("12")
    assert documento_confiavel("325")
    assert documento_confiavel("9572213579280")
    assert documento_confiavel("KQY59E")


def test_consolidar_voos_camara_ignora_documento_generico() -> None:
    registros = [
        {
            "documento": "SN",
            "passageiro": "FULANO DE TAL",
            "trecho": "BSB/GRU",
            "url_documento": "https://exemplo.invalid/doc.pdf",
            "nome_parlamentar": "Fulano",
        },
        {
            "documento": "S/N",
            "passageiro": "OUTRA PESSOA",
            "trecho": "GRU/BSB",
            "url_documento": None,
            "nome_parlamentar": "Outra",
        },
    ]

    assert consolidar_voos_camara(registros) == {}


def test_consolidar_voos_camara_descarta_documento_de_varios_parlamentares() -> None:
    registros = [
        {
            "documento": "Bilhete: 777",
            "passageiro": "PESSOA A",
            "trecho": "BSB/GRU",
            "url_documento": None,
            "nome_parlamentar": "Parlamentar A",
        },
        {
            "documento": "Bilhete: 777",
            "passageiro": "PESSOA B",
            "trecho": "GRU/BSB",
            "url_documento": None,
            "nome_parlamentar": "Parlamentar B",
        },
    ]

    assert consolidar_voos_camara(registros) == {}


def test_parse_csv_voos_camara_filtra_passagens() -> None:
    texto = (
        '"txNomeParlamentar";"txtDescricao";"txtNumero";"datEmissao";'
        '"txtPassageiro";"txtTrecho";"numMes";"numAno";"urlDocumento"\n'
        '"Maria";"PASSAGEM AÉREA - SIGEPA";"9572213579280";"2025-01-01T12:00:00";'
        '"ANTONIO GOES";"BSB/MCP";"1";"2025";""\n'
        '"Maria";"PASSAGEM AÉREA - RPA";"Bilhete: XGEE5L";"2025-02-02";'
        '"MARIA SILVA";"GRU/BSB";"2";"2025";"http://www.camara.leg.br/doc/1.pdf"\n'
        '"Maria";"COMBUSTÍVEIS";"999";"2025-02-03";"";"";"2";"2025";""\n'
        '"Maria";"PASSAGEM AÉREA - RPA";"";"";"";"";"3";"2025";""\n'
    )

    registros = CamaraClient.parse_csv_voos(texto)

    assert len(registros) == 2
    assert registros[0]["documento"] == "9572213579280"
    assert registros[0]["passageiro"] == "ANTONIO GOES"
    assert registros[0]["trecho"] == "BSB/MCP"
    assert registros[0]["ano"] == 2025
    assert registros[0]["mes"] == 1
    assert registros[1]["url_documento"] == "https://www.camara.leg.br/doc/1.pdf"
    assert registros[1]["data_documento"] == dt.date(2025, 2, 2)


def test_parse_csv_senado_preenche_dados_do_voo() -> None:
    texto = (
        '"ULTIMA ATUALIZACAO";"14/11/2026 02:01"\n'
        '"ANO";"MES";"SENADOR";"TIPO_DESPESA";"CNPJ_CPF";"FORNECEDOR";'
        '"DOCUMENTO";"DATA";"DETALHAMENTO";"VALOR_REEMBOLSADO";"COD_DOCUMENTO"\n'
        '"2026";"2";"ALESSANDRO VIEIRA";"Passagens aéreas";"05.120.923/0001-09";'
        '"Aerotur Serviços";"2275496017";"26/02/2026";'
        '"Companhia Aérea: Aerotur Serviços, Localizador: COKLPL. Passageiros: '
        'ALESSANDRO VIEIRA (Matrícula 341487, PARLAMENTAR), Voo: 3000 - CGH/BSB - '
        '03/03/2026;";"1.641,54";"2275496"\n'
    )

    despesa = SenadoClient.parse_csv(texto, 2026)[0]

    assert despesa.passageiro == "ALESSANDRO VIEIRA"
    assert despesa.trecho == "CGH/BSB"
    assert despesa.localizador == "COKLPL"
    assert despesa.voo == "3000"
    assert despesa.data_voo == dt.date(2026, 3, 3)
    assert despesa.detalhe_voo
