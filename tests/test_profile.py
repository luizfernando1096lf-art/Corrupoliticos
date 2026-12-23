"""Testes do perfil do parlamentar (indícios usados no dossiê e na tabela)."""
from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication  # noqa: E402

from src.demo import DemoRepository  # noqa: E402
from src.ui.dialogs.profile import ProfileDialog, html_dossie  # noqa: E402


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def test_perfil_sem_indicios_recebidos_busca_a_propria_analise(app):
    repo = DemoRepository()
    relatorio = repo.auditar()
    por_parlamentar = {}
    for item in relatorio["indicios"]:
        por_parlamentar.setdefault(item.get("parlamentar_id"), 0)
        por_parlamentar[item.get("parlamentar_id")] += 1
    alvo = max(por_parlamentar, key=por_parlamentar.get)

    # Aberto pelo painel (sem a lista da Auditoria), o perfil precisa buscar os
    # indícios do recorte: antes o dossiê saía com "Nenhum indício registrado".
    dialogo = ProfileDialog(repo, alvo)
    try:
        assert dialogo._indicios
        assert any(linha.get("tem_indicio") for linha in dialogo._despesas)

        conteudo = html_dossie(
            dialogo.dados,
            dialogo._indicios,
            dialogo._despesas,
            dialogo.periodo.rotulo(),
        )
        assert "Nenhum indício registrado para o recorte." not in conteudo
        assert "Regras acionadas no recorte" in conteudo
    finally:
        dialogo.close()
