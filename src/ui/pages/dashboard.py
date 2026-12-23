"""Dashboard geral: totais, ranking e distribuição por categoria."""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from src.api.categorias import cor_categoria
from src.ui import theme
from src.ui.widgets.charts import DonutChart
from src.ui.widgets.common import (
    Card,
    Dot,
    EmptyState,
    HeaderBlock,
    RankingRow,
    StatCard,
)
from src.ui.widgets.filters import PeriodoSelector
from src.utils.formatting import brl, brl_compact, format_int, percent


class DashboardPage(QWidget):
    abrir_perfil = Signal(int)
    ver_categorias = Signal()

    def __init__(self, repo, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.repo = repo
        self._construir()

    # ---------------------------------------------------------------- UI
    def _construir(self) -> None:
        raiz = QVBoxLayout(self)
        raiz.setContentsMargins(28, 24, 28, 24)
        raiz.setSpacing(18)

        topo = QHBoxLayout()
        topo.setSpacing(16)
        topo.addWidget(
            HeaderBlock(
                "Visão Geral",
                "Quanto os parlamentares gastaram e para onde foi o dinheiro público.",
            ),
            1,
        )
        self.periodo = PeriodoSelector(self)
        self.periodo.alterado.connect(self.refresh)
        topo.addWidget(self.periodo, 0, Qt.AlignmentFlag.AlignBottom)

        self.btn_atualizar = QPushButton("Atualizar")
        self.btn_atualizar.setProperty("variant", "ghost")
        self.btn_atualizar.clicked.connect(self.refresh)
        topo.addWidget(self.btn_atualizar, 0, Qt.AlignmentFlag.AlignBottom)
        raiz.addLayout(topo)

        self.banner_demo = QLabel("MODO DEMONSTRAÇÃO — dados fictícios para pré-visualização da interface")
        self.banner_demo.setObjectName("infoBanner")
        self.banner_demo.setVisible(False)
        raiz.addWidget(self.banner_demo)

        self.banner_vazio = QLabel(
            "Nenhum dado sincronizado ainda. Abra a tela Sincronização para "
            "baixar os gastos oficiais da Câmara e do Senado."
        )
        self.banner_vazio.setObjectName("infoBanner")
        self.banner_vazio.setVisible(False)
        raiz.addWidget(self.banner_vazio)
        self.sem_dados = False

        cards = QHBoxLayout()
        cards.setSpacing(14)
        self.card_total = StatCard("Total gasto no período", "R$ 0,00", "Nenhuma despesa carregada", theme.ACCENT)
        self.card_media = StatCard("Média por parlamentar", "R$ 0,00", "—", theme.BLUE)
        self.card_maior = StatCard("Maior gasto individual", "R$ 0,00", "—", theme.AMBER)
        self.card_notas = StatCard("Notas fiscais", "0", "—", theme.PURPLE)
        for card in (self.card_total, self.card_media, self.card_maior, self.card_notas):
            cards.addWidget(card, 1)
        raiz.addLayout(cards)

        conteudo = QHBoxLayout()
        conteudo.setSpacing(16)

        # ------------------------------------------------ ranking (esquerda)
        card_ranking = Card()
        cab = QHBoxLayout()
        titulo = QLabel("Top 10 — quem mais gastou")
        titulo.setObjectName("sectionTitle")
        cab.addWidget(titulo)
        cab.addStretch(1)
        self.legenda_ranking = QLabel("")
        self.legenda_ranking.setObjectName("dim")
        cab.addWidget(self.legenda_ranking)
        card_ranking.body.addLayout(cab)

        self.scroll_ranking = QScrollArea()
        self.scroll_ranking.setWidgetResizable(True)
        self.scroll_ranking.setFrameShape(QScrollArea.Shape.NoFrame)
        self.scroll_ranking.setStyleSheet("background: transparent; border: none;")
        self.scroll_ranking.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.ranking_host = QWidget()
        self.ranking_layout = QVBoxLayout(self.ranking_host)
        self.ranking_layout.setContentsMargins(0, 0, 4, 0)
        self.ranking_layout.setSpacing(2)
        self.scroll_ranking.setWidget(self.ranking_host)
        card_ranking.body.addWidget(self.scroll_ranking, 1)
        conteudo.addWidget(card_ranking, 58)

        # --------------------------------------------- categorias (direita)
        card_cat = Card()
        cab_cat = QHBoxLayout()
        t2 = QLabel("Distribuição por categoria")
        t2.setObjectName("sectionTitle")
        cab_cat.addWidget(t2)
        cab_cat.addStretch(1)
        btn = QPushButton("Ver análise")
        btn.setProperty("variant", "ghost")
        btn.setFixedHeight(28)
        btn.setStyleSheet("padding: 2px 10px; font-size: 11px;")
        btn.clicked.connect(self.ver_categorias.emit)
        cab_cat.addWidget(btn)
        card_cat.body.addLayout(cab_cat)

        self.grafico = DonutChart(altura=2.9)
        card_cat.body.addWidget(self.grafico, 1, Qt.AlignmentFlag.AlignHCenter)

        self.legenda_host = QWidget()
        self.legenda_grid = QGridLayout(self.legenda_host)
        self.legenda_grid.setContentsMargins(0, 0, 0, 0)
        self.legenda_grid.setHorizontalSpacing(12)
        self.legenda_grid.setVerticalSpacing(7)
        card_cat.body.addWidget(self.legenda_host)
        conteudo.addWidget(card_cat, 42)

        raiz.addLayout(conteudo, 1)

    # ------------------------------------------------------------- dados
    def set_demo(self, demo: bool) -> None:
        self.banner_demo.setVisible(demo)

    def _limpar(self, layout) -> None:
        while layout.count():
            item = layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
            elif item.layout() is not None:
                self._limpar(item.layout())

    def _popular_anos(self) -> None:
        try:
            anos = self.repo.anos_disponiveis()
        except Exception:
            anos = []
        self.sem_dados = not anos
        atual = self.periodo.ano()
        if anos:
            self.periodo.popular_anos(anos, atual or anos[0])
        else:
            self.periodo.popular_anos([], None, ano_atual_se_vazio=False)

    def refresh(self) -> None:
        self._popular_anos()
        self.banner_vazio.setVisible(self.sem_dados)
        ano, mes = self.periodo.ano(), self.periodo.mes()
        self.legenda_ranking.setText(self.periodo.rotulo())
        try:
            resumo = self.repo.resumo(ano, mes)
            ranking = self.repo.ranking(ano, mes, limite=10)
            distribuicao = self.repo.distribuicao_categorias(ano, mes)
        except Exception:
            resumo, ranking, distribuicao = {}, [], []

        self.card_total.atualizar(
            brl(resumo.get("total", 0)),
            f"{format_int(resumo.get('notas', 0))} notas fiscais no período",
        )
        self.card_media.atualizar(
            brl(resumo.get("media_por_parlamentar", 0)),
            f"{format_int(resumo.get('parlamentares', 0))} parlamentares com gastos",
        )
        maior = resumo.get("maior")
        if maior:
            self.card_maior.atualizar(
                brl(maior.get("total", 0)),
                f"{maior.get('nome')} · {maior.get('partido') or '—'}/{maior.get('uf') or '—'}",
            )
        else:
            self.card_maior.atualizar("R$ 0,00", "Nenhuma despesa no período")
        self.card_notas.atualizar(
            format_int(resumo.get("notas", 0)),
            "documentos oficiais armazenados",
        )

        self._montar_ranking(ranking)
        self._montar_categorias(distribuicao)

    def _montar_ranking(self, ranking: list[dict]) -> None:
        self._limpar(self.ranking_layout)
        if not ranking:
            self.ranking_layout.addWidget(
                EmptyState(
                    "Nenhuma despesa encontrada",
                    "Escolha outro período ou sincronize os dados na Central de Sincronização.",
                )
            )
            self.ranking_layout.addStretch(1)
            return
        maximo = float(ranking[0].get("total") or 0)
        for posicao, linha in enumerate(ranking, start=1):
            row = RankingRow(posicao, linha, maximo)
            row.clicado.connect(self._abrir)
            self.ranking_layout.addWidget(row)
        self.ranking_layout.addStretch(1)

    def _abrir(self, dados: dict) -> None:
        try:
            self.abrir_perfil.emit(int(dados.get("id")))
        except (TypeError, ValueError):
            pass

    def _montar_categorias(self, distribuicao: list[dict]) -> None:
        self._limpar(self.legenda_grid)
        total = sum(float(d.get("total") or 0) for d in distribuicao)
        self.grafico.atualizar(distribuicao)

        if not distribuicao or total <= 0:
            vazio = QLabel("Sem dados para o período selecionado.")
            vazio.setObjectName("dim")
            vazio.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self.legenda_grid.addWidget(vazio, 0, 0, 1, 4)
            return

        for linha_idx, item in enumerate(distribuicao[:6]):
            categoria = item.get("categoria") or "Outros"
            valor = float(item.get("total") or 0)
            dot = Dot(cor_categoria(categoria), 8)
            self.legenda_grid.addWidget(dot, linha_idx, 0)
            nome = QLabel(categoria)
            nome.setStyleSheet("font-size: 11px; color: #C8D3E0;")
            nome.setToolTip(categoria)
            nome.setMinimumWidth(120)
            self.legenda_grid.addWidget(nome, linha_idx, 1)
            detalhe = QLabel(f"{percent(valor / total * 100)} · {brl_compact(valor)}")
            detalhe.setStyleSheet(f"font-size: 11px; color: {theme.MUTED}; font-weight: 600;")
            detalhe.setAlignment(Qt.AlignmentFlag.AlignRight)
            self.legenda_grid.addWidget(detalhe, linha_idx, 2)
        self.legenda_grid.setColumnStretch(1, 1)
