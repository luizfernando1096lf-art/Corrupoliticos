"""Gráficos Matplotlib integrados ao Qt (tema escuro)."""
from __future__ import annotations

import matplotlib

matplotlib.use("QtAgg")

from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg  # noqa: E402
from matplotlib.figure import Figure  # noqa: E402
from PySide6.QtWidgets import QWidget  # noqa: E402

from src.api.categorias import cor_categoria  # noqa: E402
from src.ui import theme  # noqa: E402
from src.utils.formatting import brl_compact  # noqa: E402

matplotlib.rcParams.update(
    {
        "font.family": theme.FONT_FAMILY,
        "text.color": theme.TEXT,
        "axes.edgecolor": theme.BORDER,
        "axes.labelcolor": theme.MUTED,
        "xtick.color": theme.MUTED,
        "ytick.color": theme.MUTED,
        "figure.facecolor": theme.CARD,
        "axes.facecolor": theme.CARD,
        "savefig.facecolor": theme.CARD,
    }
)


class DonutChart(FigureCanvasQTAgg):
    def __init__(self, parent: QWidget | None = None, *, altura: float = 3.1) -> None:
        self.figure = Figure(figsize=(altura, altura), dpi=100, facecolor=theme.CARD)
        super().__init__(self.figure)
        self.setParent(parent)
        self.setStyleSheet("background: transparent;")
        self.setMinimumSize(260, 260)
        self.axes = self.figure.add_subplot(111)
        self._total = 0.0
        self._desenhar_vazio()

    def _configurar_eixo(self) -> None:
        self.axes.set_facecolor(theme.CARD)
        self.axes.set_aspect("equal")
        self.axes.set_axis_off()
        self.figure.subplots_adjust(left=0.02, right=0.98, top=0.98, bottom=0.02)

    def _desenhar_vazio(self) -> None:
        self.axes.clear()
        self._configurar_eixo()
        self.axes.text(
            0, 0.05, "Sem dados", ha="center", va="center",
            color=theme.MUTED, fontsize=10, fontweight="bold",
        )
        self.axes.text(
            0, -0.12, "sincronize para visualizar", ha="center", va="center",
            color=theme.MUTED_DIM, fontsize=8,
        )
        self.draw_idle()

    def atualizar(self, dados: list[dict]) -> None:
        self.axes.clear()
        self._configurar_eixo()
        dados = [d for d in dados if float(d.get("total") or 0) > 0]
        if not dados:
            self._desenhar_vazio()
            return

        # Agrupa a cauda para manter a leitura limpa.
        dados = sorted(dados, key=lambda d: float(d.get("total") or 0), reverse=True)
        principais = dados[:7]
        resto = sum(float(d.get("total") or 0) for d in dados[7:])
        valores = [float(d.get("total") or 0) for d in principais]
        rotulos = [d.get("categoria") or "Outros" for d in principais]
        cores = [cor_categoria(r) for r in rotulos]
        if resto > 0:
            valores.append(resto)
            rotulos.append("Outros")
            cores.append("#475569")

        total = sum(valores)
        self._total = total
        self.axes.pie(
            valores,
            colors=cores,
            startangle=90,
            counterclock=False,
            wedgeprops={"width": 0.30, "edgecolor": theme.CARD, "linewidth": 2.4},
        )
        self.axes.text(
            0, 0.04, brl_compact(total), ha="center", va="center",
            color=theme.TEXT, fontsize=13, fontweight="bold",
        )
        self.axes.text(
            0, -0.14, "total no período", ha="center", va="center",
            color=theme.MUTED_DIM, fontsize=8,
        )
        self.figure.subplots_adjust(left=0.02, right=0.98, top=0.98, bottom=0.02)
        self.draw_idle()
