"""Explorador de parlamentares com filtros combináveis e exportação."""
from __future__ import annotations

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from src.ui import theme
from src.ui.widgets.common import Card, EmptyState, HeaderBlock
from src.ui.widgets.filters import LabeledField, PeriodoSelector
from src.ui.widgets.table import Column, DataTable
from src.utils.export import exportar
from src.utils.formatting import brl, format_int


class ExplorerPage(QWidget):
    abrir_perfil = Signal(int)

    def __init__(self, repo, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.repo = repo
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(230)
        self._timer.timeout.connect(self.refresh)
        self._construir()
        self._conectar()

    # ---------------------------------------------------------------- UI
    def _construir(self) -> None:
        raiz = QVBoxLayout(self)
        raiz.setContentsMargins(28, 24, 28, 24)
        raiz.setSpacing(16)

        topo = QHBoxLayout()
        topo.addWidget(
            HeaderBlock(
                "Parlamentares",
                "Deputados federais e senadores em exercício, com gastos consolidados por período.",
            ),
            1,
        )
        self.btn_exportar = QPushButton("Exportar")
        self.btn_exportar.setProperty("variant", "primary")
        self.btn_exportar.setFixedHeight(38)
        self.btn_exportar.clicked.connect(self.exportar)
        topo.addWidget(self.btn_exportar, 0, Qt.AlignmentFlag.AlignBottom)
        raiz.addLayout(topo)

        # ------------------------------------------------------- filtros
        filtros = Card(padding=16)
        linha1 = QHBoxLayout()
        linha1.setSpacing(12)
        self.busca = QLineEdit()
        self.busca.setPlaceholderText("Buscar por nome…")
        self.busca.setClearButtonEnabled(True)
        linha1.addWidget(LabeledField("Nome", self.busca), 3)

        self.cargo = QComboBox()
        self.cargo.addItem("Todos", None)
        self.cargo.addItem("Deputado Federal", "Deputado Federal")
        self.cargo.addItem("Senador", "Senador")
        linha1.addWidget(LabeledField("Cargo", self.cargo), 0)

        self.partido = QComboBox()
        self.partido.addItem("Todos", None)
        linha1.addWidget(LabeledField("Partido", self.partido), 1)

        self.uf = QComboBox()
        self.uf.addItem("Todas", None)
        linha1.addWidget(LabeledField("Estado", self.uf), 0)
        filtros.body.addLayout(linha1)

        linha2 = QHBoxLayout()
        linha2.setSpacing(12)
        self.periodo = PeriodoSelector(self)
        linha2.addWidget(LabeledField("Período", self.periodo), 0)

        self.ordenacao = QComboBox()
        self.ordenacao.addItem("Maior gasto total", "total_desc")
        self.ordenacao.addItem("Menor gasto total", "total_asc")
        self.ordenacao.addItem("Nome (A–Z)", "nome_asc")
        self.ordenacao.addItem("Nome (Z–A)", "nome_desc")
        self.ordenacao.addItem("Maior número de notas", "notas_desc")
        self.ordenacao.setFixedWidth(210)
        linha2.addWidget(LabeledField("Ordenar por", self.ordenacao), 0)

        linha2.addStretch(1)
        self.btn_limpar = QPushButton("Limpar filtros")
        self.btn_limpar.setProperty("variant", "ghost")
        self.btn_limpar.setFixedHeight(38)
        linha2.addWidget(self.btn_limpar, 0, Qt.AlignmentFlag.AlignBottom)
        filtros.body.addLayout(linha2)
        raiz.addWidget(filtros)

        # ------------------------------------------------------- resumo
        resumo = QHBoxLayout()
        self.resumo_label = QLabel("Carregando…")
        self.resumo_label.setObjectName("muted")
        resumo.addWidget(self.resumo_label)
        resumo.addStretch(1)
        self.dica_label = QLabel("Clique em um parlamentar para ver o histórico completo")
        self.dica_label.setObjectName("dim")
        resumo.addWidget(self.dica_label)
        raiz.addLayout(resumo)

        # -------------------------------------------------------- tabela
        card = Card(padding=6)
        self.vazio = EmptyState(
            "Nenhum parlamentar encontrado",
            "Ajuste os filtros ou sincronize os dados na Central de Sincronização.",
        )
        self.vazio.setVisible(False)
        card.body.addWidget(self.vazio)
        colunas = [
            Column("posicao", "#", largura=48, alinhamento=Qt.AlignmentFlag.AlignCenter, tipo="posicao"),
            Column("nome", "PARLAMENTAR", subtitulo="cargo", tipo="avatar", esticar=True),
            Column("partido", "PARTIDO", largura=92, alinhamento=Qt.AlignmentFlag.AlignCenter),
            Column("uf", "UF", largura=54, alinhamento=Qt.AlignmentFlag.AlignCenter),
            Column("notas", "NOTAS", largura=74, alinhamento=Qt.AlignmentFlag.AlignRight),
            Column("total", "TOTAL GASTO", largura=150, alinhamento=Qt.AlignmentFlag.AlignRight, tipo="dinheiro"),
            Column("media", "MÉDIA / NOTA", largura=126, alinhamento=Qt.AlignmentFlag.AlignRight, tipo="dinheiro"),
        ]
        self.tabela = DataTable(colunas, altura=54, ordenavel=False)
        self.tabela.linha_clicada.connect(self._abrir_linha)
        card.body.addWidget(self.tabela, 1)
        raiz.addWidget(card, 1)

    def _conectar(self) -> None:
        self.busca.textChanged.connect(lambda _: self._timer.start())
        for combo in (self.cargo, self.partido, self.uf, self.ordenacao):
            combo.currentIndexChanged.connect(lambda _: self._timer.start())
        self.periodo.alterado.connect(lambda: self._timer.start())
        self.btn_limpar.clicked.connect(self.limpar_filtros)

    # ------------------------------------------------------------- dados
    def recarregar_opcoes(self) -> None:
        try:
            opcoes = self.repo.opcoes_filtros()
        except Exception:
            opcoes = {"partidos": [], "ufs": [], "anos": []}
        for combo, valores, rotulo_todos in (
            (self.partido, opcoes.get("partidos", []), "Todos"),
            (self.uf, opcoes.get("ufs", []), "Todas"),
        ):
            atual = combo.currentData()
            combo.blockSignals(True)
            combo.clear()
            combo.addItem(rotulo_todos, None)
            for valor in valores:
                combo.addItem(str(valor), valor)
            if atual:
                idx = combo.findData(atual)
                combo.setCurrentIndex(idx if idx >= 0 else 0)
            combo.blockSignals(False)

        try:
            anos = self.repo.anos_disponiveis()
        except Exception:
            anos = []
        atual_ano = self.periodo.ano()
        self.periodo.popular_anos(anos, atual_ano or (anos[0] if anos else None))

    def ao_exibir(self) -> None:
        self.recarregar_opcoes()
        self.refresh()

    def limpar_filtros(self) -> None:
        for widget in (self.busca,):
            widget.blockSignals(True)
            widget.clear()
            widget.blockSignals(False)
        for combo in (self.cargo, self.partido, self.uf):
            combo.blockSignals(True)
            combo.setCurrentIndex(0)
            combo.blockSignals(False)
        self.periodo.definir(self.periodo.ano(), 0)
        self.ordenacao.setCurrentIndex(0)
        self.refresh()

    def refresh(self) -> None:
        try:
            linhas = self.repo.explorar(
                nome=self.busca.text().strip() or None,
                cargo=self.cargo.currentData(),
                partido=self.partido.currentData(),
                uf=self.uf.currentData(),
                ano=self.periodo.ano(),
                mes=self.periodo.mes(),
                ordenacao=self.ordenacao.currentData() or "total_desc",
            )
        except Exception as exc:  # noqa: BLE001
            linhas = []
            self.resumo_label.setText(f"Erro ao consultar o banco: {exc}")

        for linha in linhas:
            total = float(linha.get("total") or 0)
            notas = int(linha.get("notas") or 0)
            linha["media"] = (total / notas) if notas else 0.0
            linha["_cor"] = theme.cor_avatar(linha.get("nome"))
            linha["total"] = total

        self.tabela.set_rows(linhas)
        self.tabela.setVisible(bool(linhas))
        self.vazio.setVisible(not linhas)

        total_geral = sum(float(l.get("total") or 0) for l in linhas)
        if linhas:
            self.resumo_label.setText(
                f"{format_int(len(linhas))} parlamentares · {brl(total_geral)} no total · "
                f"{self.periodo.rotulo()}"
            )
        elif "Erro" not in self.resumo_label.text():
            self.resumo_label.setText(f"Nenhum resultado para {self.periodo.rotulo()}")

    # ----------------------------------------------------------- ações
    def _abrir_linha(self, linha: dict) -> None:
        try:
            self.abrir_perfil.emit(int(linha.get("id")))
        except (TypeError, ValueError):
            pass

    def exportar(self) -> None:
        if not self.tabela.rows:
            QMessageBox.information(self, "Exportar", "Não há resultados para exportar.")
            return
        padrao = f"parlamentares_{self.periodo.ano() or 'todos'}.xlsx"
        caminho, filtro = QFileDialog.getSaveFileName(
            self,
            "Exportar resultados",
            padrao,
            "Planilha Excel (*.xlsx);;Arquivo CSV (*.csv)",
        )
        if not caminho:
            return
        if not caminho.lower().endswith((".xlsx", ".csv")):
            caminho += ".xlsx" if "Excel" in filtro or not filtro else ".csv"
        colunas = [
            ("posicao", "Posição"),
            ("nome", "Parlamentar"),
            ("cargo", "Cargo"),
            ("partido", "Partido"),
            ("uf", "UF"),
            ("notas", "Notas fiscais"),
            ("total", "Total gasto (R$)"),
            ("media", "Média por nota (R$)"),
        ]
        try:
            destino = exportar(caminho, colunas, self.tabela.rows, titulo="Parlamentares")
            QMessageBox.information(self, "Exportação concluída", f"Arquivo salvo em:\n{destino}")
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "Erro ao exportar", str(exc))
