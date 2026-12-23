"""Testes do HTML do dossiê em PDF (regressão do sombreamento de ``html``)."""
from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402

pytest.importorskip("PySide6")

from src.ui.dialogs.profile import html_dossie  # noqa: E402


def _despesa(**extra):
    base = {
        "data_documento": "2025-03-04",
        "categoria": "Passagens Aéreas",
        "fornecedor": "EMPRESA A",
        "documento": "123",
        "valor_documento": 1200.0,
        "valor_liquido": 1000.0,
        "valor_glosa": 200.0,
        "valor_glosa_fmt": "R$ 200,00",
        "indicio_resumo": "Documento repetido",
        "tem_indicio": True,
    }
    base.update(extra)
    return base


def test_html_dossie_nao_falha_ao_sombrear_o_modulo_html():
    # Antes a lista local se chamava ``html`` e o primeiro ``html.escape``
    # estourava com UnboundLocalError.
    conteudo = html_dossie(
        {"nome": "Fulana de Tal", "partido": "PT", "uf": "SP", "cargo": "Deputada"},
        [
            {
                "regra": "documento_duplicado",
                "regra_titulo": "Documento fiscal repetido",
                "severidade": "alta",
                "evidencia": "Duas notas com o mesmo documento.",
            }
        ],
        [_despesa()],
        "2025",
    )
    assert "Fulana de Tal" in conteudo
    assert "Documento fiscal repetido" in conteudo
    assert "R$ 1.000,00" in conteudo
    assert "Documento repetido" in conteudo


def test_html_dossie_escapa_campos_livres():
    conteudo = html_dossie(
        {"nome": "<script>alert(1)</script>", "partido": "PT", "uf": "SP"},
        [],
        [_despesa(fornecedor="<b>EMPRESA</b>", indicio_resumo="<i>x</i>")],
        "2025",
    )
    assert "<script>" not in conteudo
    assert "&lt;script&gt;" in conteudo
    assert "<b>EMPRESA</b>" not in conteudo


def test_html_dossie_lista_regras_acionadas():
    conteudo = html_dossie(
        {"nome": "Ciclano"},
        [
            {
                "regra": "documento_duplicado",
                "regra_titulo": "Documento fiscal repetido",
                "severidade": "alta",
                "evidencia": "a",
            },
            {
                "regra": "documento_duplicado",
                "regra_titulo": "Documento fiscal repetido",
                "severidade": "alta",
                "evidencia": "b",
            },
            {
                "regra": "valor_atipico",
                "regra_titulo": "Valor fora do padrão da categoria",
                "severidade": "media",
                "evidencia": "c",
            },
        ],
        [],
        "2025",
    )
    assert "Regras acionadas no recorte" in conteudo
    assert "Documento fiscal repetido: 2" in conteudo
    assert "Valor fora do padrão da categoria: 1" in conteudo
    assert "Nenhuma nota com indício no recorte." in conteudo


def test_html_dossie_sem_indicios_nao_quebra():
    conteudo = html_dossie({"nome": "Beltrano"}, [], [], "")
    assert "Nenhum indício registrado para o recorte." in conteudo
    assert "Glosa não informada ≠ glosa zero." in conteudo


def test_html_dossie_traz_resumo_fornecedores_e_checklist():
    despesas = [
        _despesa(
            cnpj_cpf_fornecedor="11222333000144",
            fornecedor="EMPRESA PRIORITÁRIA",
            fornecedor_situacao="INAPTA",
            fornecedor_abertura="2025-01-01",
            valor_documento=10000.0,
            valor_liquido=9000.0,
        )
    ]
    indicios = [
        {
            "regra": "fornecedor_sancionado",
            "regra_titulo": "Fornecedor sancionado",
            "severidade": "alta",
            "evidencia": "Sanção ativa.",
            "cnpj_cpf_fornecedor": "11222333000144",
        }
    ]
    conteudo = html_dossie({"nome": "Fulana"}, indicios, despesas, "2025")
    assert "Sumário executivo" in conteudo
    assert "Fornecedores prioritários" in conteudo
    assert "EMPRESA PRIORITÁRIA" in conteudo
    assert "INAPTA" in conteudo
    assert "Checklist de conferência" in conteudo
    assert "Cobertura e limitações" in conteudo
    assert "Linha do tempo do recorte" in conteudo
    assert "03/2025" in conteudo
