"""Tabela de alto desempenho com modelo próprio, avatar e ordenação."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Sequence

from PySide6.QtCore import QAbstractTableModel, QModelIndex, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFrame,
    QHeaderView,
    QStyle,
    QStyledItemDelegate,
    QTableView,
    QWidget,
)

from src.ui import theme
from src.utils.formatting import brl, initials

SUBTITLE_ROLE = int(Qt.ItemDataRole.UserRole) + 1
COLOR_ROLE = int(Qt.ItemDataRole.UserRole) + 2
RAW_ROLE = int(Qt.ItemDataRole.UserRole) + 3


@dataclass
class Column:
    chave: str
    titulo: str
    largura: int | None = None
    alinhamento: Qt.AlignmentFlag = Qt.AlignmentFlag.AlignLeft
    formato: Callable[[Any], str] | None = None
    subtitulo: str | None = None
    tipo: str = "texto"  # texto | dinheiro | avatar | posicao | texto_duplo | severidade
    esticar: bool = False
    dica: str | None = None
    cor_chave: str | None = None


class TableModel(QAbstractTableModel):
    def __init__(self, colunas: Sequence[Column], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.colunas = list(colunas)
        self.rows: list[dict[str, Any]] = []

    # ---------------------------------------------------------- interface
    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:  # noqa: N802
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent: QModelIndex = QModelIndex()) -> int:  # noqa: N802
        return 0 if parent.isValid() else len(self.colunas)

    def headerData(self, section: int, orientation: Qt.Orientation, role: int = 0) -> Any:  # noqa: N802
        if role != Qt.ItemDataRole.DisplayRole:
            return None
        if orientation == Qt.Orientation.Horizontal and 0 <= section < len(self.colunas):
            return self.colunas[section].titulo
        return None

    def data(self, index: QModelIndex, role: int = 0) -> Any:  # noqa: C901
        if not index.isValid():
            return None
        linha = self.rows[index.row()]
        coluna = self.colunas[index.column()]
        valor = linha.get(coluna.chave)

        if role == Qt.ItemDataRole.DisplayRole:
            if coluna.formato:
                return coluna.formato(valor)
            if coluna.tipo == "dinheiro":
                return brl(valor)
            return "" if valor is None else str(valor)

        if role == Qt.ItemDataRole.ToolTipRole:
            if coluna.dica:
                detalhe = linha.get(coluna.dica)
                if detalhe:
                    return str(detalhe)
            texto = coluna.formato(valor) if coluna.formato else valor
            if texto is None:
                return None
            return str(texto)

        if role == Qt.ItemDataRole.BackgroundRole:
            fundo = linha.get("_fundo")
            return QColor(str(fundo)) if fundo else None

        if role == Qt.ItemDataRole.TextAlignmentRole:
            return int(coluna.alinhamento | Qt.AlignmentFlag.AlignVCenter)

        if role == RAW_ROLE:
            return valor

        if role == SUBTITLE_ROLE and coluna.subtitulo:
            return linha.get(coluna.subtitulo) or ""

        if role == COLOR_ROLE:
            return linha.get("_cor")

        if role == Qt.ItemDataRole.ForegroundRole:
            if coluna.cor_chave:
                cor = linha.get(coluna.cor_chave)
                if cor:
                    return QColor(str(cor))
            if coluna.tipo == "posicao":
                try:
                    posicao = int(valor)
                except (TypeError, ValueError):
                    posicao = 0
                return QColor(theme.ACCENT if posicao <= 3 else theme.MUTED_DIM)
            if coluna.chave in {"uf", "partido", "cargo"}:
                return QColor(theme.MUTED)
            if coluna.tipo == "dinheiro":
                return QColor(theme.TEXT)
            return QColor(theme.TEXT)

        if role == Qt.ItemDataRole.FontRole:
            if coluna.tipo in {"dinheiro", "posicao", "severidade"}:
                f = theme.font(9, 700)
                return f
        return None

    def set_rows(self, rows: Sequence[dict[str, Any]]) -> None:
        self.beginResetModel()
        self.rows = list(rows)
        self.endResetModel()

    def sort(self, column: int, order: Qt.SortOrder = Qt.SortOrder.AscendingOrder) -> None:
        if not self.rows or column < 0 or column >= len(self.colunas):
            return
        chave = self.colunas[column].chave

        def _key(row: dict[str, Any]):
            valor = row.get(chave)
            if valor is None:
                return (1, 0, "")
            if isinstance(valor, (int, float)):
                return (0, float(valor), "")
            return (2, 0, str(valor).lower())

        self.layoutAboutToBeChanged.emit()
        self.rows.sort(key=_key, reverse=order == Qt.SortOrder.DescendingOrder)
        self.layoutChanged.emit()


class TextDelegate(QStyledItemDelegate):
    """Texto padrão, mas respeitando o fundo por linha (notas com indício)."""

    def paint(self, painter: QPainter, option, index: QModelIndex) -> None:
        fundo = index.data(Qt.ItemDataRole.BackgroundRole)
        selecionado = bool(option.state & QStyle.StateFlag.State_Selected)
        if not isinstance(fundo, QColor) or selecionado:
            super().paint(painter, option, index)
            return

        painter.save()
        painter.fillRect(option.rect, fundo)
        painter.setPen(QPen(QColor(theme.BORDER_SOFT)))
        painter.drawLine(option.rect.bottomLeft(), option.rect.bottomRight())

        texto = index.data(Qt.ItemDataRole.DisplayRole)
        if texto not in (None, ""):
            fonte = index.data(Qt.ItemDataRole.FontRole) or option.font
            painter.setFont(fonte)
            cor = index.data(Qt.ItemDataRole.ForegroundRole)
            painter.setPen(QPen(cor if isinstance(cor, QColor) else QColor(theme.TEXT)))
            alinhamento = index.data(Qt.ItemDataRole.TextAlignmentRole)
            if alinhamento is None:
                alinhamento = int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
            area = option.rect.adjusted(8, 0, -8, 0)
            recortado = painter.fontMetrics().elidedText(
                str(texto), Qt.TextElideMode.ElideRight, area.width()
            )
            painter.drawText(area, int(alinhamento), recortado)
        painter.restore()


class NameDelegate(QStyledItemDelegate):
    """Desenha círculo com iniciais + nome + subtítulo."""

    def paint(self, painter: QPainter, option, index: QModelIndex) -> None:
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = option.rect
        nome = index.data(Qt.ItemDataRole.DisplayRole) or ""
        subtitulo = index.data(SUBTITLE_ROLE) or ""
        cor_hex = index.data(COLOR_ROLE) or theme.cor_avatar(nome)

        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        fundo = index.data(Qt.ItemDataRole.BackgroundRole)
        if selected:
            painter.fillRect(rect, QColor("#10281F"))
        elif isinstance(fundo, QColor):
            painter.fillRect(rect, fundo)

        d = 30
        x = rect.left() + 10
        y = rect.top() + (rect.height() - d) / 2
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(cor_hex))
        painter.drawEllipse(QRectF(x, y, d, d))
        f = QFont(theme.FONT_FAMILY, 8)
        f.setWeight(QFont.Weight.Bold)
        painter.setFont(f)
        painter.setPen(QPen(QColor("#EAF3EF")))
        painter.drawText(QRectF(x, y, d, d), Qt.AlignmentFlag.AlignCenter, initials(nome))

        texto_x = x + d + 10
        largura = rect.right() - texto_x - 6
        painter.setFont(theme.font(9, 600))
        painter.setPen(QPen(QColor(theme.TEXT)))
        nome_elidido = painter.fontMetrics().elidedText(str(nome), Qt.TextElideMode.ElideRight, largura)
        painter.drawText(
            QRectF(texto_x, rect.top() + 7, largura, 16),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            nome_elidido,
        )
        if subtitulo:
            painter.setFont(theme.font(8))
            painter.setPen(QPen(QColor(theme.MUTED)))
            sub = painter.fontMetrics().elidedText(str(subtitulo), Qt.TextElideMode.ElideRight, largura)
            painter.drawText(
                QRectF(texto_x, rect.top() + rect.height() - 24, largura, 16),
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                sub,
            )
        painter.restore()


class SubtitleDelegate(QStyledItemDelegate):
    """Duas linhas de texto: título e subtítulo (sem avatar)."""

    def paint(self, painter: QPainter, option, index: QModelIndex) -> None:
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = option.rect
        titulo = index.data(Qt.ItemDataRole.DisplayRole) or ""
        subtitulo = index.data(SUBTITLE_ROLE) or ""
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        fundo = index.data(Qt.ItemDataRole.BackgroundRole)
        if selected:
            painter.fillRect(rect, QColor("#10281F"))
        elif isinstance(fundo, QColor):
            painter.fillRect(rect, fundo)

        largura = rect.width() - 18
        painter.setFont(theme.font(9, 600))
        painter.setPen(QPen(QColor(theme.TEXT)))
        texto = painter.fontMetrics().elidedText(str(titulo), Qt.TextElideMode.ElideRight, largura)
        painter.drawText(
            QRectF(rect.left() + 8, rect.top() + 5, largura, 17),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            texto,
        )
        if subtitulo:
            painter.setFont(theme.font(8))
            painter.setPen(QPen(QColor(theme.MUTED)))
            sub = painter.fontMetrics().elidedText(str(subtitulo), Qt.TextElideMode.ElideRight, largura)
            painter.drawText(
                QRectF(rect.left() + 8, rect.top() + rect.height() - 23, largura, 16),
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                sub,
            )
        painter.restore()


class DataTable(QTableView):
    linha_clicada = Signal(dict)
    linha_duplo_clique = Signal(dict)

    def __init__(
        self,
        colunas: Sequence[Column],
        parent: QWidget | None = None,
        *,
        altura: int = 52,
        ordenavel: bool = True,
    ) -> None:
        super().__init__(parent)
        self._colunas = list(colunas)
        self.modelo = TableModel(self._colunas, self)
        self.setModel(self.modelo)
        self._altura = altura
        self._ordenavel = ordenavel
        self._configurar()

    @property
    def rows(self) -> list[dict[str, Any]]:
        return self.modelo.rows

    def _configurar(self) -> None:
        self.setAlternatingRowColors(True)
        self.setShowGrid(False)
        self.setWordWrap(False)
        self.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setSortingEnabled(self._ordenavel)
        if self._ordenavel:
            self.horizontalHeader().setSortIndicatorShown(False)
        self.setMouseTracking(True)
        self.verticalHeader().setVisible(False)
        self.verticalHeader().setDefaultSectionSize(self._altura)
        self.horizontalHeader().setHighlightSections(False)
        self.horizontalHeader().setFixedHeight(38)
        self.setHorizontalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.setFrameShape(QFrame.Shape.NoFrame)

        for idx, coluna in enumerate(self._colunas):
            if coluna.esticar:
                self.horizontalHeader().setSectionResizeMode(idx, QHeaderView.ResizeMode.Stretch)
            elif coluna.largura:
                self.setColumnWidth(idx, coluna.largura)
                self.horizontalHeader().setSectionResizeMode(idx, QHeaderView.ResizeMode.Fixed)
            else:
                self.horizontalHeader().setSectionResizeMode(idx, QHeaderView.ResizeMode.ResizeToContents)

        for idx, coluna in enumerate(self._colunas):
            if coluna.tipo == "avatar":
                self.setItemDelegateForColumn(idx, NameDelegate(self))
                if not coluna.largura:
                    self.setColumnWidth(idx, 260)
            elif coluna.tipo == "texto_duplo":
                self.setItemDelegateForColumn(idx, SubtitleDelegate(self))
            else:
                self.setItemDelegateForColumn(idx, TextDelegate(self))

        self.clicked.connect(self._ao_clicar)
        self.doubleClicked.connect(self._ao_duplo_clique)

    def _linha_de(self, index) -> dict[str, Any] | None:
        if not index.isValid() or index.row() >= len(self.modelo.rows):
            return None
        return self.modelo.rows[index.row()]

    def _ao_clicar(self, index) -> None:
        linha = self._linha_de(index)
        if linha is not None:
            self.linha_clicada.emit(linha)

    def _ao_duplo_clique(self, index) -> None:
        linha = self._linha_de(index)
        if linha is not None:
            self.linha_duplo_clique.emit(linha)

    def selecionar_por(self, chave: str, valor: Any) -> dict[str, Any] | None:
        """Seleciona e centraliza a primeira linha cujo campo casa com ``valor``."""
        if valor is None:
            return None
        for indice_linha, linha in enumerate(self.modelo.rows):
            atual = linha.get(chave)
            if atual == valor or (atual is not None and str(atual) == str(valor)):
                indice = self.modelo.index(indice_linha, 0)
                self.setCurrentIndex(indice)
                self.scrollTo(indice, QAbstractItemView.ScrollHint.PositionAtCenter)
                return linha
        return None

    def set_rows(self, rows: Sequence[dict[str, Any]], *, ordenar_por: str | None = None) -> None:
        if ordenar_por:
            self.setSortingEnabled(False)
        dados = list(rows)
        for posicao, linha in enumerate(dados, start=1):
            linha.setdefault("posicao", posicao)
        self.modelo.set_rows(dados)
        if ordenar_por:
            self.setSortingEnabled(True)

    def limpar(self) -> None:
        self.modelo.set_rows([])
