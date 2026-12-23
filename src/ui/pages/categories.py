"""Análise por tipo de gasto: ranking e fornecedores por categoria."""
from __future__ import annotations

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from src.api.categorias import cor_categoria
from src.ui import theme
from src.ui.widgets.common import Card, EmptyState, HeaderBlock, StatCard
from src.ui.widgets.filters import LabeledField, PeriodoSelector
from src.ui.widgets.table import Column, DataTable
from src.utils.formatting import brl, cnpj_cpf, format_int


class CategoriesPage(QWidget):
    abrir_perfil = Signal(int)

    def __init__(self, repo, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.repo = repo
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(200)
        self._timer.timeout.connect(self.refresh)
        self._construir()

    # ---------------------------------------------------------------- UI
    def _construir(self) -> None:
        raiz = QVBoxLayout(self)
        raiz.setContentsMargins(28, 24, 28, 24)
        raiz.setSpacing(16)

        topo = QHBoxLayout()
        topo.addWidget(
            HeaderBlock(
                "Análise por Tipo de Gasto",
                "Escolha uma categoria para ver quem mais gastou e quais fornecedores foram contratados.",
            ),
            1,
        )
        raiz.addLayout(topo)

        filtros = Card(padding=16)
        linha = QHBoxLayout()
        linha.setSpacing(14)
        self.combo_categoria = QComboBox()
        self.combo_categoria.setMinimumWidth(360)
        linha.addWidget(LabeledField("Categoria de despesa", self.combo_categoria), 1)

        self.periodo = PeriodoSelector(self)
        linha.addWidget(LabeledField("Período", self.periodo), 0)

        self.btn_atualizar = QPushButton("Aplicar")
        self.btn_atualizar.setProperty("variant", "primary")
        self.btn_atualizar.setFixedHeight(38)
        linha.addWidget(self.btn_atualizar, 0, Qt.AlignmentFlag.AlignBottom)
        filtros.body.addLayout(linha)
        raiz.addWidget(filtros)

        cards = QHBoxLayout()
        cards.setSpacing(14)
        self.card_total = StatCard("Total na categoria", "R$ 0,00", "—", theme.ACCENT)
        self.card_parlamentares = StatCard("Parlamentares", "0", "que gastaram nesta rubrica", theme.BLUE)
        self.card_notas = StatCard("Notas fiscais", "0", "documentos no período", theme.PURPLE)
        self.card_fornecedores = StatCard("Fornecedores", "0", "empresas distintas", theme.AMBER)
        for card in (self.card_total, self.card_parlamentares, self.card_notas, self.card_fornecedores):
            cards.addWidget(card, 1)
        raiz.addLayout(cards)

        self.linha = QHBoxLayout()
        self.linha.setSpacing(16)

        # ------------------------------------------------- ranking esquerda
        card_rank = Card()
        cab = QHBoxLayout()
        self.titulo_rank = QLabel("Quem mais gastou")
        self.titulo_rank.setObjectName("sectionTitle")
        cab.addWidget(self.titulo_rank)
        cab.addStretch(1)
        self.badge_cat = QLabel("")
        self.badge_cat.setObjectName("dim")
        cab.addWidget(self.badge_cat)
        card_rank.body.addLayout(cab)

        self.vazio_rank = EmptyState(
            "Sem despesas nesta categoria",
            "Selecione outra categoria ou período.",
        )
        self.vazio_rank.setVisible(False)
        card_rank.body.addWidget(self.vazio_rank)

        colunas_rank = [
            Column("posicao", "#", largura=40, alinhamento=Qt.AlignmentFlag.AlignCenter, tipo="posicao"),
            Column("nome", "PARLAMENTAR", subtitulo="cargo", tipo="avatar", esticar=True),
            Column("partido", "PARTIDO", largura=74, alinhamento=Qt.AlignmentFlag.AlignCenter),
            Column("uf", "UF", largura=46, alinhamento=Qt.AlignmentFlag.AlignCenter),
            Column("notas", "NOTAS", largura=54, alinhamento=Qt.AlignmentFlag.AlignRight),
            Column("total", "TOTAL", largura=126, alinhamento=Qt.AlignmentFlag.AlignRight, tipo="dinheiro"),
        ]
        self.tabela_rank = DataTable(colunas_rank, altura=52, ordenavel=False)
        self.tabela_rank.linha_clicada.connect(self._abrir_linha)
        card_rank.body.addWidget(self.tabela_rank, 1)
        self.linha.addWidget(card_rank, 56)

        # ---------------------------------------------- fornecedores direita
        card_forn = Card()
        cab2 = QHBoxLayout()
        self.titulo_forn = QLabel("Fornecedores mais contratados")
        self.titulo_forn.setObjectName("sectionTitle")
        cab2.addWidget(self.titulo_forn)
        cab2.addStretch(1)
        card_forn.body.addLayout(cab2)

        self.vazio_forn = EmptyState(
            "Nenhum fornecedor",
            "Não há notas fiscais para os filtros escolhidos.",
        )
        self.vazio_forn.setVisible(False)
        card_forn.body.addWidget(self.vazio_forn)

        colunas_forn = [
            Column("posicao", "#", largura=34, alinhamento=Qt.AlignmentFlag.AlignCenter, tipo="posicao"),
            Column("fornecedor", "FORNECEDOR", esticar=True, tipo="texto_duplo", subtitulo="parlamentares_txt"),
            Column("cnpj", "CNPJ / CPF", largura=138, alinhamento=Qt.AlignmentFlag.AlignLeft),
            Column("notas", "NOTAS", largura=52, alinhamento=Qt.AlignmentFlag.AlignRight),
            Column("total", "TOTAL", largura=112, alinhamento=Qt.AlignmentFlag.AlignRight, tipo="dinheiro"),
        ]
        self.tabela_forn = DataTable(colunas_forn, altura=48, ordenavel=False)
        card_forn.body.addWidget(self.tabela_forn, 1)
        self.linha.addWidget(card_forn, 48)

        raiz.addLayout(self.linha, 1)

        self.combo_categoria.currentIndexChanged.connect(lambda _: self._timer.start())
        self.periodo.alterado.connect(lambda: self._timer.start())
        self.btn_atualizar.clicked.connect(self.refresh)

    # ------------------------------------------------------------- dados
    def ao_exibir(self) -> None:
        self.recarregar_opcoes()
        self.refresh()

    def recarregar_opcoes(self) -> None:
        try:
            opcoes = self.repo.opcoes_filtros()
        except Exception:
            opcoes = {"categorias": [], "anos": []}

        atual = self.combo_categoria.currentData()
        self.combo_categoria.blockSignals(True)
        self.combo_categoria.clear()
        for categoria in opcoes.get("categorias", []):
            self.combo_categoria.addItem(categoria, categoria)
        if atual:
            idx = self.combo_categoria.findData(atual)
            self.combo_categoria.setCurrentIndex(idx if idx >= 0 else 0)
        self.combo_categoria.blockSignals(False)

        try:
            anos = self.repo.anos_disponiveis()
        except Exception:
            anos = []
        self.periodo.popular_anos(anos, self.periodo.ano() or (anos[0] if anos else None))

    def refresh(self) -> None:
        categoria = self.combo_categoria.currentData()
        ano, mes = self.periodo.ano(), self.periodo.mes()
        if not categoria:
            self._limpar_tudo("Nenhuma categoria disponível", "Sincronize os dados para começar.")
            return

        try:
            resumo = self.repo.resumo_categoria(categoria, ano, mes)
            ranking = self.repo.ranking_por_categoria(categoria, ano, mes, limite=25)
            fornecedores = self.repo.fornecedores_por_categoria(categoria, ano, mes, limite=25)
        except Exception:
            resumo, ranking, fornecedores = {}, [], []

        self.card_total.atualizar(brl(resumo.get("total", 0)), self.periodo.rotulo())
        self.card_parlamentares.atualizar(
            format_int(resumo.get("parlamentares", 0)),
            f"de {format_int(self._total_parlamentares())} em exercício",
        )
        self.card_notas.atualizar(format_int(resumo.get("notas", 0)), "documentos no período")
        self.card_fornecedores.atualizar(format_int(resumo.get("fornecedores", 0)), "empresas distintas")

        self.titulo_rank.setText(f"Quem mais gastou — {categoria}")
        self.badge_cat.setText(self.periodo.rotulo())
        self.badge_cat.setStyleSheet(
            f"color: {cor_categoria(categoria)}; font-size: 11px; font-weight: 700;"
        )

        for linha in ranking:
            linha["_cor"] = theme.cor_avatar(linha.get("nome"))
            linha["total"] = float(linha.get("total") or 0)
        self.tabela_rank.set_rows(ranking)
        self.tabela_rank.setVisible(bool(ranking))
        self.vazio_rank.setVisible(not ranking)

        for linha in fornecedores:
            linha["total"] = float(linha.get("total") or 0)
            linha["cnpj"] = cnpj_cpf(linha.get("cnpj_cpf_fornecedor"))
            quantidade = int(linha.get("parlamentares") or 0)
            linha["parlamentares_txt"] = (
                f"{quantidade} parlamentar" if quantidade == 1 else f"{quantidade} parlamentares"
            )
        self.tabela_forn.set_rows(fornecedores)
        self.tabela_forn.setVisible(bool(fornecedores))
        self.vazio_forn.setVisible(not fornecedores)
        self.titulo_forn.setText(f"Fornecedores — {categoria}")

    def _total_parlamentares(self) -> int:
        try:
            return self.repo.contar_parlamentares()
        except Exception:
            return 0

    def _limpar_tudo(self, titulo: str, descricao: str) -> None:
        self.card_total.atualizar("R$ 0,00", "—")
        self.card_parlamentares.atualizar("0", "—")
        self.card_notas.atualizar("0", "—")
        self.card_fornecedores.atualizar("0", "—")
        self.tabela_rank.set_rows([])
        self.tabela_rank.setVisible(False)
        self.vazio_rank.setVisible(True)
        self.tabela_forn.set_rows([])
        self.tabela_forn.setVisible(False)
        self.vazio_forn.setVisible(True)

    def _abrir_linha(self, linha: dict) -> None:
        try:
            self.abrir_perfil.emit(int(linha.get("id")))
        except (TypeError, ValueError):
            pass
