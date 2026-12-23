"""Testes do enriquecimento de fornecedores (BrasilAPI) e do lote."""
from __future__ import annotations

import datetime as dt

import pytest

from src.services.fornecedores import (
    BrasilApiClient,
    FornecedorError,
    FornecedorInfo,
    cnpj_valido,
    enriquecer_fornecedores,
    normalizar_cnpj,
    somente_cnpj,
)


def test_cnpj_valido_confere_digitos_verificadores():
    assert cnpj_valido("11.222.333/0001-81")
    assert cnpj_valido("60.746.948/0001-12")
    assert not cnpj_valido("11.222.333/0001-44")
    assert not cnpj_valido("11111111111111")
    assert not cnpj_valido("00000000000010")
    assert not cnpj_valido("12345678900")


class RespostaFalsa:
    def __init__(self, status_code: int, dados=None, texto: str = "") -> None:
        self.status_code = status_code
        self._dados = dados
        self.text = texto
        self.headers: dict[str, str] = {}

    def json(self):
        if self._dados is None:
            raise ValueError("sem json")
        return self._dados


class SessaoFalsa:
    def __init__(self, respostas) -> None:
        self.respostas = list(respostas)
        self.chamadas: list[str] = []

    def get(self, url, headers=None, timeout=None):  # noqa: A002
        self.chamadas.append(url)
        resposta = self.respostas.pop(0)
        if isinstance(resposta, Exception):
            raise resposta
        return resposta


def test_normalizar_e_validar_cnpj():
    assert normalizar_cnpj("11.222.333/0001-81") == "11222333000181"
    assert somente_cnpj("11.222.333/0001-81")
    assert not somente_cnpj("123.456.789-00")
    assert not somente_cnpj("")


def test_consultar_cnpj_inexistente_retorna_none():
    sessao = SessaoFalsa([RespostaFalsa(404)])
    cliente = BrasilApiClient(session=sessao, min_interval=0, sleep=lambda _s: None)
    assert cliente.consultar("11222333000181") is None


def test_consultar_parseia_campos_da_brasilapi():
    dados = {
        "razao_social": "EMPRESA TESTE LTDA",
        "nome_fantasia": "TESTE",
        "uf": "sp",
        "municipio": "SAO PAULO",
        "descricao_situacao_cadastral": "ATIVA",
        "data_inicio_atividade": "2020-01-02",
        "cnae_fiscal": "1234567",
        "cnae_fiscal_descricao": "Serviço de teste",
    }
    cliente = BrasilApiClient(
        session=SessaoFalsa([RespostaFalsa(200, dados)]),
        min_interval=0,
        sleep=lambda _s: None,
    )
    info = cliente.consultar("11.222.333/0001-81")
    assert isinstance(info, FornecedorInfo)
    assert info.cnpj == "11222333000181"
    assert info.razao_social == "EMPRESA TESTE LTDA"
    assert info.uf == "SP"
    assert info.municipio == "SAO PAULO"
    assert info.situacao == "ATIVA"
    assert info.data_abertura == dt.date(2020, 1, 2)
    # Só o CNPJ público é enviado; a URL não carrega dados de parlamentares.
    assert len(cliente.session.chamadas) == 1
    assert cliente.session.chamadas[0].endswith("/11222333000181")


def test_consultar_429_tenta_novamente():
    dados = {"razao_social": "EMPRESA", "uf": "RJ"}
    sessao = SessaoFalsa([RespostaFalsa(429), RespostaFalsa(200, dados)])
    cliente = BrasilApiClient(
        session=sessao, min_interval=0, sleep=lambda _s: None, max_tentativas=2
    )
    info = cliente.consultar("11222333000181")
    assert info is not None
    assert info.razao_social == "EMPRESA"
    assert len(sessao.chamadas) == 2


def test_consultar_cpf_e_cnpj_invalido():
    cliente = BrasilApiClient(session=SessaoFalsa([]), min_interval=0, sleep=lambda _s: None)
    with pytest.raises(FornecedorError, match="CNPJ inválido"):
        cliente.consultar("12345678900")


class RepoFalso:
    def __init__(self, alvos) -> None:
        self.alvos = alvos
        self.gravados: list[dict] = []

    def fornecedores_para_enriquecer(self, *args, **kwargs):
        return list(self.alvos)

    def upsert_fornecedores(self, registros):
        self.gravados.extend(registros)
        return len(registros)


class ClienteFalso:
    def __init__(self) -> None:
        self.consultados: list[str] = []

    def consultar(self, cnpj):
        self.consultados.append(cnpj)
        if cnpj == "33000167000101":
            raise FornecedorError("falha simulada")
        if cnpj == "07976147000160":
            return None
        return FornecedorInfo(
            cnpj=cnpj,
            razao_social="FORNECEDOR OK",
            uf="MG",
            municipio="BELO HORIZONTE",
            data_abertura=dt.date(2024, 2, 3),
            qsa=({"nome": "SOCIO TESTE", "qualificacao": "Sócio"},),
        )


def test_enriquecer_em_lote_resume_e_grava_erros():
    repo = RepoFalso(
        [
            {"cnpj": "60746948000112", "fornecedor": "A", "total": 10.0},
            {"cnpj": "33000167000101", "fornecedor": "B", "total": 9.0},
            {"cnpj": "07976147000160", "fornecedor": "C", "total": 8.0},
        ]
    )
    cliente = ClienteFalso()
    progresso = []
    resumo = enriquecer_fornecedores(
        repo,
        client=cliente,
        progresso=lambda *args: progresso.append(args),
        lote=2,
    )
    assert resumo["total"] == 3
    assert resumo["consultados"] == 2
    assert resumo["encontrados"] == 1
    assert resumo["nao_encontrados"] == 1
    assert resumo["erros"] == 1
    assert resumo["gravados"] == 3
    assert len(progresso) == 3
    assert any(item.get("erro") == "CNPJ não encontrado na BrasilAPI" for item in repo.gravados)
    assert any("falha simulada" in (item.get("erro") or "") for item in repo.gravados)


def test_enriquecer_ignora_cpf_e_nao_grava_documento_invalido():
    """CPF (11 dígitos) não é consultável e não deve entrar no cadastro."""
    repo = RepoFalso(
        [
            {"cnpj": "12345678900", "fornecedor": "PESSOA FÍSICA", "total": 100.0},
            {"cnpj": "60746948000112", "fornecedor": "A", "total": 90.0},
        ]
    )
    cliente = ClienteFalso()
    resumo = enriquecer_fornecedores(repo, client=cliente)
    assert resumo["ignorados"] == 1
    assert resumo["consultados"] == 1
    assert cliente.consultados == ["60746948000112"]
    assert all(item.get("cnpj") != "12345678900" for item in repo.gravados)


def test_enriquecer_deduplica_cnpjs_repetidos():
    repo = RepoFalso([])
    cliente = ClienteFalso()
    resumo = enriquecer_fornecedores(
        repo,
        cnpjs=["60746948000112", "60.746.948/0001-12", "60746948000112"],
        client=cliente,
    )
    assert resumo["total"] == 1
    assert resumo["consultados"] == 1
    assert cliente.consultados == ["60746948000112"]


def test_cnpj_invalido_de_14_digitos_recebe_marcador_para_nao_repetir():
    repo = RepoFalso([{"cnpj": "00000000000010", "fornecedor": "?", "total": 1.0}])
    resumo = enriquecer_fornecedores(repo, client=ClienteFalso())
    assert resumo["ignorados"] == 1
    assert repo.gravados == [
        {"cnpj": "00000000000010", "erro": "CNPJ inválido (dígito verificador)"}
    ]


def test_enriquecer_pode_ser_cancelado_e_grava_o_que_fez():
    repo = RepoFalso([])
    cliente = ClienteFalso()
    chamadas = {"n": 0}

    def cancelar() -> bool:
        chamadas["n"] += 1
        return chamadas["n"] > 2

    resumo = enriquecer_fornecedores(
        repo,
        cnpjs=["60746948000112", "07976147000160", "08532429000131"],
        client=cliente,
        cancelar=cancelar,
    )
    assert resumo["cancelado"] is True
    assert resumo["consultados"] == 2
    assert len(cliente.consultados) == 2
    # O que já havia sido consultado é persistido mesmo no cancelamento.
    assert len(repo.gravados) == 2


def test_enriquecer_conta_socios_quando_repositorio_suporta():
    class RepoComSocios(RepoFalso):
        def __init__(self, alvos) -> None:
            super().__init__(alvos)
            self.socios: list[tuple[str, object]] = []

        def upsert_socios(self, cnpj, socios):
            self.socios.append((cnpj, socios))
            return 2

    repo = RepoComSocios([])
    resumo = enriquecer_fornecedores(
        repo, cnpjs=["60746948000112"], client=ClienteFalso()
    )
    assert resumo["socios"] == 2
    assert repo.socios and repo.socios[0][0] == "60746948000112"
