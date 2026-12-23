"""Componentes visuais reutilizáveis (cards, avatares, ranking, estado vazio)."""
from __future__ import annotations

from PySide6.QtCore import QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (
    QFrame,
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QLabel,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from src.ui import theme
from src.ui.widgets.photos import PhotoService
from src.utils.formatting import brl, initials


class Card(QFrame):
    def __init__(self, parent: QWidget | None = None, *, padding: int = 18, soft: bool = False) -> None:
        super().__init__(parent)
        self.setObjectName("cardSoft" if soft else "card")
        self.body = QVBoxLayout(self)
        self.body.setContentsMargins(padding, padding, padding, padding)
        self.body.setSpacing(12)


class StatCard(Card):
    def __init__(
        self,
        titulo: str,
        valor: str = "—",
        dica: str = "",
        accent: str = theme.ACCENT,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent, padding=16)
        self._accent = accent

        header = QHBoxLayout()
        header.setSpacing(8)
        dot = QLabel()
        dot.setFixedSize(7, 7)
        dot.setStyleSheet(f"background: {accent}; border-radius: 3px;")
        header.addWidget(dot)
        label = QLabel(titulo.upper())
        label.setObjectName("statLabel")
        header.addWidget(label)
        header.addStretch(1)
        self.body.addLayout(header)

        self.valor_label = QLabel(valor)
        self.valor_label.setObjectName("statValue")
        self.body.addWidget(self.valor_label)

        self.dica_label = QLabel(dica)
        self.dica_label.setObjectName("statHint")
        self.dica_label.setWordWrap(True)
        self.dica_label.setMinimumHeight(16)
        self.body.addWidget(self.dica_label)
        self.body.addStretch(1)
        self.setMinimumHeight(118)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def atualizar(self, valor: str, dica: str = "") -> None:
        self.valor_label.setText(valor)
        self.dica_label.setText(dica)


class Avatar(QWidget):
    def __init__(self, size: int = 44, nome: str = "", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._size = size
        self._nome = nome
        self._pixmap: QPixmap | None = None
        self._url: str | None = None
        self.setFixedSize(size, size)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(self._size, self._size)

    def definir_nome(self, nome: str) -> None:
        self._nome = nome or ""
        self.update()

    def carregar_foto(self, url: str | None) -> None:
        if not url or url == self._url:
            return
        self._url = url
        PhotoService.instance().request(url, self._aplicar)

    def _aplicar(self, pixmap: QPixmap | None) -> None:
        if pixmap is not None and not pixmap.isNull():
            self._pixmap = pixmap
            self.update()

    def _cor(self) -> QColor:
        return QColor(theme.cor_avatar(self._nome))

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(0, 0, self._size, self._size)
        path = QPainterPath()
        path.addEllipse(rect)
        painter.setClipPath(path)

        if self._pixmap is not None:
            scaled = self._pixmap.scaled(
                int(self._size * 1.6),
                int(self._size * 1.6),
                Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                Qt.TransformationMode.SmoothTransformation,
            )
            x = (scaled.width() - self._size) / 2
            y = (scaled.height() - self._size) / 2
            painter.drawPixmap(int(-x), int(-y), scaled)
        else:
            gradient = QLinearGradient(0, 0, self._size, self._size)
            base = self._cor()
            gradient.setColorAt(0.0, base.lighter(118))
            gradient.setColorAt(1.0, base.darker(112))
            painter.fillRect(rect, gradient)
            painter.setPen(QColor("#EAF3EF"))
            f = QFont(theme.FONT_FAMILY, max(8, int(self._size * 0.32)))
            f.setWeight(QFont.Weight.DemiBold)
            painter.setFont(f)
            painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, initials(self._nome))

        painter.setClipping(False)
        painter.setPen(QPen(QColor(255, 255, 255, 28), 1))
        painter.drawEllipse(rect.adjusted(0.5, 0.5, -0.5, -0.5))


class Badge(QLabel):
    def __init__(self, texto: str, cor: str = theme.MUTED, parent: QWidget | None = None) -> None:
        super().__init__(texto, parent)
        self.set_cor(cor)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setFixedHeight(22)

    def set_cor(self, cor: str) -> None:
        self.setStyleSheet(
            f"color: {cor}; background: {cor}22; border: 1px solid {cor}44;"
            "border-radius: 11px; padding: 0 9px; font-size: 10px; font-weight: 700;"
        )


class Dot(QLabel):
    def __init__(self, cor: str, size: int = 9, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedSize(size, size)
        self.setStyleSheet(f"background: {cor}; border-radius: {size // 2}px;")


class HLine(QFrame):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("separator")
        self.setFixedHeight(1)


class RankingRow(QFrame):
    clicado = Signal(dict)

    def __init__(self, posicao: int, dados: dict, maximo: float = 0.0, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.dados = dados
        self.setObjectName("rankRow")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(54)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 5, 8, 5)
        layout.setSpacing(12)

        cor_posicao = theme.ACCENT if posicao == 1 else theme.TEXT if posicao <= 3 else theme.MUTED_DIM
        rank = QLabel(f"{posicao:02d}")
        rank.setFixedWidth(24)
        rank.setStyleSheet(
            f"color: {cor_posicao}; font-size: 12px; font-weight: 800;"
        )
        rank.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(rank)

        avatar = Avatar(36, dados.get("nome") or "")
        avatar.carregar_foto(dados.get("url_foto"))
        layout.addWidget(avatar)

        textos = QVBoxLayout()
        textos.setSpacing(1)
        nome = QLabel(dados.get("nome") or "—")
        nome.setStyleSheet("font-size: 12.5px; font-weight: 700; color: #E8EEF5;")
        nome.setMaximumWidth(260)
        nome.setTextInteractionFlags(Qt.TextInteractionFlag.NoTextInteraction)
        textos.addWidget(nome)
        detalhe = " · ".join(
            item for item in (dados.get("partido"), dados.get("uf"), dados.get("cargo")) if item
        )
        sub = QLabel(detalhe or "—")
        sub.setStyleSheet("font-size: 10.5px; color: #8FA0B5;")
        textos.addWidget(sub)
        layout.addLayout(textos, 1)

        valor = QLabel(brl(dados.get("total")))
        valor.setStyleSheet("font-size: 13px; font-weight: 800; color: #E8EEF5;")
        valor.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        layout.addWidget(valor)

        self._maximo = maximo or float(dados.get("total") or 0)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicado.emit(self.dados)
        super().mouseReleaseEvent(event)


class CategoryBar(QWidget):
    """Linha de categoria com nome, valor e barra proporcional."""

    def __init__(self, nome: str, valor: float, total: float, cor: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._nome = nome
        self._valor = valor
        self._total = max(total, 0.0001)
        self._cor = QColor(cor)
        self.setFixedHeight(42)

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w = self.width()
        painter.setPen(QPen(QColor("#E8EEF5")))
        painter.setFont(theme.font(9))
        painter.drawText(0, 14, self._nome[:58])
        painter.setPen(QPen(QColor(theme.MUTED)))
        painter.setFont(theme.font(9, 600))
        painter.drawText(
            QRectF(0, 0, w, 16),
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
            brl(self._valor),
        )
        ratio = min(1.0, self._valor / self._total)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(theme.BORDER_SOFT))
        painter.drawRoundedRect(QRectF(0, 26, w, 5), 2.5, 2.5)
        painter.setBrush(self._cor)
        painter.drawRoundedRect(QRectF(0, 26, max(4.0, w * ratio), 5), 2.5, 2.5)


class EmptyState(QWidget):
    def __init__(self, titulo: str, descricao: str = "", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.setSpacing(6)

        marca = QLabel("◌")
        marca.setAlignment(Qt.AlignmentFlag.AlignCenter)
        marca.setStyleSheet(f"color: {theme.BORDER}; font-size: 44px;")
        layout.addWidget(marca)

        t = QLabel(titulo)
        t.setAlignment(Qt.AlignmentFlag.AlignCenter)
        t.setStyleSheet("font-size: 14px; font-weight: 700;")
        layout.addWidget(t)
        if descricao:
            d = QLabel(descricao)
            d.setAlignment(Qt.AlignmentFlag.AlignCenter)
            d.setWordWrap(True)
            d.setObjectName("muted")
            layout.addWidget(d)


def sombra(widget: QWidget, blur: int = 28, alpha: int = 90, dy: int = 6) -> None:
    effect = QGraphicsDropShadowEffect(widget)
    effect.setBlurRadius(blur)
    effect.setOffset(0, dy)
    effect.setColor(QColor(0, 0, 0, alpha))
    widget.setGraphicsEffect(effect)


class HeaderBlock(QWidget):
    """Título + subtítulo de uma página."""

    def __init__(self, titulo: str, subtitulo: str = "", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(3)
        self.titulo = QLabel(titulo)
        self.titulo.setObjectName("pageTitle")
        layout.addWidget(self.titulo)
        self.subtitulo = QLabel(subtitulo)
        self.subtitulo.setObjectName("pageSubtitle")
        layout.addWidget(self.subtitulo)
