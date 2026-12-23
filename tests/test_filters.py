"""Testes dos seletores de período (sem MySQL, Qt offscreen)."""
from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication  # noqa: E402

from src.ui.widgets.filters import PeriodoSelector  # noqa: E402


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def seletor(app):
    return PeriodoSelector()


def test_sem_anos_nao_seleciona_ano_corrente(seletor):
    # Banco vazio: não deve cair no ano atual nem disparar alterado em loop.
    sinais: list[int] = []
    seletor.alterado.connect(lambda: sinais.append(1))

    seletor.popular_anos([], None, ano_atual_se_vazio=False)

    assert seletor.combo_ano.count() == 1
    assert seletor.combo_ano.currentIndex() == 0
    assert seletor.ano() is None
    assert sinais == []


def test_anos_ordenados_com_mais_recente_primeiro(seletor):
    seletor.popular_anos([2023, 2025, 2024])

    assert seletor.combo_ano.currentData() == 2025
    assert [seletor.combo_ano.itemData(i) for i in range(1, 4)] == [2025, 2024, 2023]


def test_ano_padrao_respeitado_quando_existe(seletor):
    seletor.popular_anos([2023, 2024, 2025], 2024)

    assert seletor.ano() == 2024


def test_ano_padrao_inexistente_cai_no_mais_recente(seletor):
    seletor.popular_anos([2023, 2024], 2021)

    assert seletor.ano() == 2024


def test_sem_anos_mantem_ano_corrente_por_padrao(seletor):
    seletor.popular_anos([])

    assert seletor.combo_ano.count() == 2
    assert seletor.ano() is not None
