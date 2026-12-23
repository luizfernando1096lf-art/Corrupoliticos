"""Testes do importador de sanções públicas (CEIS/CNEP)."""
from __future__ import annotations

import io
import zipfile

import pytest

from src.services import sancoes_publicas as S


CABECALHO = (
    '"CADASTRO";"CÓDIGO DA SANÇÃO";"TIPO DE PESSOA";'
    '"CPF OU CNPJ DO SANCIONADO";"NOME DO SANCIONADO";'
    '"NÚMERO DO PROCESSO";"CATEGORIA DA SANÇÃO";"DATA INÍCIO SANÇÃO";'
    '"DATA FINAL SANÇÃO";"ÓRGÃO SANCIONADOR";"UF ÓRGÃO SANCIONADOR";'
    '"FUNDAMENTAÇÃO LEGAL"'
)
LINHA_PF = (
    '"CEIS";"1";"F";"73554405868";"LUIZ CARLOS ROSA";'
    '"00031433020018260400";"Impedimento/proibição de contratar";'
    '"21/11/2017";"21/11/2027";"Tribunal de Justiça / TJSP";"SP";'
    '"LEI 8429 - ART. 12"'
)
LINHA_PJ = (
    '"CEIS";"2";"J";"11222333000144";"EMPRESA SANCIONADA LTDA";'
    '"0001";"Multa";"10/01/2024";"";"CGU";"DF";"LEI 12846"'
)


def test_parse_texto_guarda_cnpj_mas_nao_cpf():
    registros = S.parse_texto("\n".join([CABECALHO, LINHA_PF, LINHA_PJ]), "CEIS")
    assert len(registros) == 2
    pf, pj = registros
    assert pf["tipo_pessoa"] == "F"
    assert pf["documento"] is None
    assert pf["nome_chave"] == "LUIZ CARLOS ROSA"
    assert pf["inicio"].isoformat() == "2017-11-21"
    assert pj["tipo_pessoa"] == "J"
    assert pj["documento"] == "11222333000144"
    assert pj["fim"] is None


def test_parse_texto_aceita_coluna_extra_do_cnep():
    cabecalho = CABECALHO.replace(
        '"CATEGORIA DA SANÇÃO"',
        '"CATEGORIA DA SANÇÃO";"VALOR DA MULTA"',
    )
    linha = LINHA_PJ.replace(
        '"Multa";', '"Multa";"R$ 10.000,00";',
    )
    registros = S.parse_texto("\n".join([cabecalho, linha]), "CNEP")
    assert len(registros) == 1
    assert registros[0]["documento"] == "11222333000144"
    assert registros[0]["categoria"] == "Multa"


def test_parse_texto_deduplica_registros_repetidos():
    texto = "\n".join([CABECALHO, LINHA_PJ, LINHA_PJ])
    assert len(S.parse_texto(texto, "CEIS")) == 1


def test_extrair_texto_le_zip(tmp_path):
    conteudo = "\n".join([CABECALHO, LINHA_PJ]).encode("latin-1")
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as pacote:
        pacote.writestr("20261116_CEIS.csv", conteudo)
    nome, texto = S.extrair_texto(buffer.getvalue())
    assert nome.endswith(".csv")
    assert "EMPRESA SANCIONADA" in texto


def test_resumo_registros(tmp_path):
    registros = S.parse_texto("\n".join([CABECALHO, LINHA_PF, LINHA_PJ]), "CEIS")
    resumo = S.resumo_registros(registros)
    assert resumo == {
        "total": 2,
        "pessoas_fisicas": 1,
        "pessoas_juridicas": 1,
        "com_cnpj": 1,
    }


class _RepoFalso:
    def __init__(self) -> None:
        self.chamadas = []

    def substituir_sancoes(self, fonte, registros):
        self.chamadas.append((fonte, list(registros)))
        return {"pessoas": len(registros), "fornecedores": 1}


def test_importar_dataset_com_arquivo_e_dry_run(tmp_path):
    caminho = tmp_path / "ceis.csv"
    caminho.write_text("\n".join([CABECALHO, LINHA_PF, LINHA_PJ]), encoding="latin-1")
    repo = _RepoFalso()
    resumo = S.importar_dataset(
        repo, "ceis", arquivo=str(caminho), dry_run=True
    )
    assert resumo["total"] == 2
    assert resumo["dry_run"] is True
    assert repo.chamadas == []

    gravado = S.importar_dataset(repo, "ceis", arquivo=str(caminho))
    assert gravado["gravados"] == {"pessoas": 2, "fornecedores": 1}
    assert repo.chamadas[0][0] == "CEIS"


def test_importar_sancoes_exige_dataset_unico_com_arquivo(tmp_path):
    caminho = tmp_path / "ceis.csv"
    caminho.write_text(CABECALHO, encoding="latin-1")
    with pytest.raises(S.SancoesError):
        S.importar_sancoes(_RepoFalso(), ("ceis", "cnep"), arquivo=str(caminho))
