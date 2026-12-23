"""Testes do rastreio de notas e da conferência cadastral (sem rede)."""
from __future__ import annotations

import datetime as dt
from types import SimpleNamespace

from src.services.fornecedores import FornecedorInfo
from src.services.rastreio import (
    Conferencia,
    Consulta,
    cnpj_da_nota,
    conferir_cadastro,
    divergencias_cadastro,
    indicios_da_nota,
    montar_consultas,
    nota_com_cadastro,
)


def _nota(**overrides) -> dict:
    base = {
        "id": 42,
        "parlamentar": "Fulana de Tal",
        "categoria": "Consultoria e Assessoria",
        "data_documento": dt.date(2025, 5, 9),
        "documento": "950001",
        "fornecedor": "EDITORA BRASIL LTDA",
        "cnpj_cpf_fornecedor": "10101010000101",
        "fornecedor_uf": "DF",
        "fornecedor_municipio": "BRASÍLIA",
        "fornecedor_abertura": dt.date(2010, 1, 1),
        "fornecedor_cnae": "7311400",
        "valor_documento": 6000.0,
        "valor_glosa": 1800.0,
        "valor_liquido": 4200.0,
        "url_documento": "https://exemplo.teste/nota.pdf",
        "ano": 2025,
    }
    base.update(overrides)
    return base


def test_cnpj_da_nota_extrai_apenas_digitos():
    assert cnpj_da_nota(_nota()) == "10101010000101"
    assert cnpj_da_nota({"cnpj_cpf_fornecedor": "123.456.789-00"}) == "12345678900"


def test_montar_consultas_inclui_cnpj_e_documento():
    consultas = montar_consultas(_nota())
    assert isinstance(consultas, list)
    assert all(isinstance(item, Consulta) for item in consultas)
    urls = [item.url for item in consultas]
    assert any("10101010000101" in url for url in urls)
    titulos = [item.titulo for item in consultas]
    assert any("documento" in titulo.lower() for titulo in titulos)
    # Sem CNPJ, as consultas oficiais por CNPJ não aparecem, mas a busca por nome sim.
    sem_cnpj = montar_consultas(_nota(cnpj_cpf_fornecedor=None, fornecedor="EMPRESA X"))
    assert any("EMPRESA" in item.url for item in sem_cnpj)


def test_montar_consultas_remove_duplicatas():
    consultas = montar_consultas(_nota())
    urls = [item.url for item in consultas]
    assert len(urls) == len(set(urls))


def test_divergencias_cadastro_detecta_situacao_e_abertura():
    info = FornecedorInfo(
        cnpj="10101010000101",
        razao_social="EDITORA BRASIL LTDA",
        uf="DF",
        municipio="BRASÍLIA",
        situacao="BAIXADA",
        data_abertura=dt.date(2025, 6, 1),
        cnae="5611201",
    )
    divergencias, observacoes = divergencias_cadastro(_nota(), info)
    assert any("BAIXADA" in item for item in divergencias)
    assert any("aberto em" in item for item in divergencias)
    assert any("CNAE principal" in item for item in divergencias)
    assert len(divergencias) == 3


def test_divergencias_cadastro_aceita_cadastro_coerente():
    info = FornecedorInfo(
        cnpj="10101010000101",
        razao_social="EDITORA BRASIL LTDA",
        uf="DF",
        municipio="BRASÍLIA",
        situacao="ATIVA",
        data_abertura=dt.date(2000, 1, 1),
        cnae="7311400",
    )
    divergencias, _ = divergencias_cadastro(_nota(), info)
    assert divergencias == []


def test_divergencias_cadastro_capital_baixo_e_homônimo():
    info = FornecedorInfo(
        cnpj="10101010000101",
        razao_social="EDITORA BRASIL LTDA",
        uf="DF",
        municipio="BRASÍLIA",
        situacao="ATIVA",
        data_abertura=dt.date(2000, 1, 1),
        cnae="7311400",
        capital_social=1000.0,
        qsa=({"nome": "Fulana de Tal", "qualificacao": "sócio", "documento": "", "desde": ""},),
    )
    divergencias, observacoes = divergencias_cadastro(
        _nota(), info, total_recebido=500_000.0, parlamentar="Fulana de Tal"
    )
    assert not divergencias
    assert any("Capital social" in item for item in observacoes)
    assert any("semelhante" in item for item in observacoes)


def test_conferir_cadastro_sem_cnpj_retorna_erro():
    resultado = conferir_cadastro(_nota(cnpj_cpf_fornecedor="123"))
    assert isinstance(resultado, Conferencia)
    assert resultado.disponivel is False
    assert resultado.erro


def test_conferir_cadastro_usa_cliente_falso():
    cliente = SimpleNamespace(
        consultar=lambda cnpj: FornecedorInfo(
            cnpj=cnpj,
            razao_social="EDITORA BRASIL LTDA",
            uf="DF",
            municipio="BRASÍLIA",
            situacao="ATIVA",
            data_abertura=dt.date(2000, 1, 1),
            cnae="7311400",
        )
    )
    resultado = conferir_cadastro(_nota(), client=cliente)
    assert resultado.disponivel is True
    assert resultado.ok is True
    assert resultado.info is not None
    assert resultado.info.cnpj == "10101010000101"


def test_conferir_cadastro_trata_404():
    cliente = SimpleNamespace(consultar=lambda cnpj: None)
    resultado = conferir_cadastro(_nota(), client=cliente)
    assert resultado.disponivel is False
    assert "não encontrado" in resultado.erro


def test_indicios_da_nota_filtra_por_despesa():
    indicios = [
        {"regra": "a", "despesas_ids": [42, 2]},
        {"regra": "b", "despesa_id": 42},
        {"regra": "c", "despesas_ids": [99]},
    ]
    selecionados = indicios_da_nota(_nota(id=42), indicios)
    assert {item["regra"] for item in selecionados} == {"a", "b"}


def test_nota_com_cadastro_preenche_campos_ausentes():
    nota = _nota(fornecedor_uf=None, fornecedor_cnae=None)
    cache = {"uf": "DF", "cnae": "7311400", "cnae_descricao": "Publicidade"}
    enriquecida = nota_com_cadastro(nota, cache)
    assert enriquecida["fornecedor_uf"] == "DF"
    assert enriquecida["fornecedor_cnae"] == "7311400"
    assert enriquecida["fornecedor_cnae_descricao"] == "Publicidade"
    # A nota original não é mutada.
    assert nota["fornecedor_uf"] is None