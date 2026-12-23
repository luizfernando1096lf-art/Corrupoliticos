"""Seletores de período (ano/mês) reutilizados pelas páginas."""
from __future__ import annotations

import datetime as dt
from typing import Sequence

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QLabel, QWidget

from src.ui import theme
from src.utils.formatting import month_name


class PeriodoSelector(QWidget):
    alterado = Signal()

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        anos: Sequence[int] = (),
        ano_padrao: int | None = None,
        largura_ano: int = 132,
    ) -> None:
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)

        self.combo_ano = QComboBox()
        self.combo_ano.setFixedWidth(largura_ano)
        self.combo_ano.setToolTip("Ano de referência das despesas")
        layout.addWidget(self.combo_ano)

        self.combo_mes = QComboBox()
        self.combo_mes.setFixedWidth(158)
        self.combo_mes.setToolTip("Mês de referência das despesas")
        layout.addWidget(self.combo_mes)

        self._popular_meses()
        self.popular_anos(anos, ano_padrao)
        self.combo_ano.currentIndexChanged.connect(lambda _: self.alterado.emit())
        self.combo_mes.currentIndexChanged.connect(lambda _: self.alterado.emit())

    def _popular_meses(self) -> None:
        self.combo_mes.blockSignals(True)
        self.combo_mes.clear()
        self.combo_mes.addItem("Todos os meses", None)
        for mes in range(1, 13):
            self.combo_mes.addItem(month_name(mes), mes)
        self.combo_mes.setCurrentIndex(0)
        self.combo_mes.blockSignals(False)

    def popular_anos(
        self,
        anos: Sequence[int],
        ano_padrao: int | None = None,
        *,
        ano_atual_se_vazio: bool = True,
    ) -> None:
        self.combo_ano.blockSignals(True)
        self.combo_ano.clear()
        self.combo_ano.addItem("Todos os anos", None)
        lista = sorted({int(a) for a in anos if a}, reverse=True)
        if not lista and ano_atual_se_vazio:
            lista = [dt.date.today().year]
        for ano in lista:
            self.combo_ano.addItem(str(ano), ano)
        alvo = ano_padrao if ano_padrao in lista else (lista[0] if lista else None)
        indice = self.combo_ano.findData(alvo)
        self.combo_ano.setCurrentIndex(max(0, indice))
        self.combo_ano.blockSignals(False)

    def ano(self) -> int | None:
        valor = self.combo_ano.currentData()
        return int(valor) if valor else None

    def mes(self) -> int | None:
        valor = self.combo_mes.currentData()
        return int(valor) if valor else None

    def definir(self, ano: int | None, mes: int | None) -> None:
        self.combo_ano.blockSignals(True)
        self.combo_mes.blockSignals(True)
        idx = self.combo_ano.findData(ano) if ano else 0
        self.combo_ano.setCurrentIndex(max(0, idx))
        idxm = self.combo_mes.findData(mes) if mes else 0
        self.combo_mes.setCurrentIndex(max(0, idxm))
        self.combo_ano.blockSignals(False)
        self.combo_mes.blockSignals(False)

    def rotulo(self) -> str:
        ano = self.ano()
        mes = self.mes()
        if ano and mes:
            return f"{month_name(mes)} de {ano}"
        if ano:
            return f"Ano de {ano}"
        if mes:
            return f"Todos os anos · {month_name(mes)}"
        return "Todo o período"


class LabeledField(QWidget):
    def __init__(self, rotulo: str, campo: QWidget, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        from PySide6.QtWidgets import QVBoxLayout

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(5)
        label = QLabel(rotulo.upper())
        label.setStyleSheet(
            f"color: {theme.MUTED_DIM}; font-size: 9px; font-weight: 700; letter-spacing: 0.8px;"
        )
        layout.addWidget(label)
        layout.addWidget(campo)
