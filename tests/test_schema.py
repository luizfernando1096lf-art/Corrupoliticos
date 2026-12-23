"""Testes do esquema SQL: blocos válidos e tabelas novas em sincronia."""
from __future__ import annotations

from pathlib import Path

from src.database.connection import _TABELAS_NOVAS, _tem_sql

SCHEMA = Path(__file__).resolve().parents[1] / "schema.sql"


def _blocos() -> list[str]:
    return [bloco.strip() for bloco in SCHEMA.read_text(encoding="utf-8").split(";")]


def test_schema_nao_gera_blocos_so_de_comentario() -> None:
    # Um ``;`` dentro de comentário parte o arquivo em dois blocos e um deles
    # fica sem SQL, quebrando o connect() em bancos novos.
    sem_sql = [bloco for bloco in _blocos() if bloco and not _tem_sql(bloco)]
    assert sem_sql == []


def test_schema_tem_precos_referencia() -> None:
    sql = SCHEMA.read_text(encoding="utf-8")
    assert "CREATE TABLE IF NOT EXISTS precos_referencia" in sql
    assert "UNIQUE KEY uq_preco_categoria (categoria)" in sql


def test_tabelas_novas_cobrem_o_mesmo_conjunto_de_colunas() -> None:
    ddl_schema = next(
        bloco for bloco in _blocos()
        if "CREATE TABLE IF NOT EXISTS precos_referencia" in bloco
    )
    ddl_codigo = _TABELAS_NOVAS["precos_referencia"]
    colunas = (
        "id",
        "categoria",
        "tipo",
        "codigo",
        "nome",
        "unidade",
        "mediana",
        "p25",
        "p75",
        "minimo",
        "maximo",
        "amostra",
        "periodo_inicio",
        "periodo_fim",
        "fonte",
        "url",
        "erro",
        "consultado_em",
    )
    for coluna in colunas:
        assert coluna in ddl_schema, coluna
        assert coluna in ddl_codigo, coluna
