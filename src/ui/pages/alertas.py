"""Página de alertas proativos."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from src.ui.widgets.table import Column, DataTable
from src.utils.formatting import format_int


class AlertasPage(QWidget):
    def __init__(self, repo, parent=None) -> None:
        super().__init__(parent)
        self.repo = repo
        self._construir()

    def _construir(self) -> None:
        raiz = QVBoxLayout(self)
        raiz.setContentsMargins(24, 20, 24, 20)
        raiz.setSpacing(12)

        topo = QHBoxLayout()
        titulo = QLabel("Alertas proativos")
        titulo.setStyleSheet("font-size: 20px; font-weight: 800;")
        topo.addWidget(titulo, 1)
        self.btn_marcar_todos = QPushButton("Marcar todos como lidos")
        self.btn_marcar_todos.setProperty("variant", "ghost")
        self.btn_marcar_todos.clicked.connect(self._marcar_todos)
        topo.addWidget(self.btn_marcar_todos)
        self.btn_atualizar = QPushButton("Atualizar")
        self.btn_atualizar.setProperty("variant", "primary")
        self.btn_atualizar.clicked.connect(self.refresh)
        topo.addWidget(self.btn_atualizar)
        raiz.addLayout(topo)

        self.status = QLabel("")
        self.status.setObjectName("dim")
        self.status.setWordWrap(True)
        raiz.addWidget(self.status)

        self.tabela = DataTable(
            [
                Column("id", "#", 56, alinhamento=Qt.AlignmentFlag.AlignCenter),
                Column("tipo", "Tipo", 140),
                Column("titulo", "Título", 260),
                Column("parlamentar", "Parlamentar", 180),
                Column("regra", "Regra", 160),
                Column("lido_rotulo", "Lido", 70, alinhamento=Qt.AlignmentFlag.AlignCenter),
                Column("criado_fmt", "Criado em", 140),
                Column("descricao", "Descrição", esticar=True),
            ],
            altura=54,
        )
        self.tabela.linha_duplo_clique.connect(self._marcar_lido)
        raiz.addWidget(self.tabela, 1)

        self.vazio = QLabel("Nenhum alerta registrado.")
        self.vazio.setObjectName("dim")
        self.vazio.setAlignment(Qt.AlignmentFlag.AlignCenter)
        raiz.addWidget(self.vazio)

    def refresh(self) -> None:
        try:
            alertas = self.repo.listar_alertas(limite=500)
        except Exception:  # noqa: BLE001
            alertas = []
        for a in alertas:
            a["lido_rotulo"] = "Sim" if a.get("lido") else "Não"
            a["criado_fmt"] = (
                a.get("criado_em").strftime("%d/%m/%Y %H:%M")
                if hasattr(a.get("criado_em"), "strftime")
                else str(a.get("criado_em") or "—")
            )
            # parlamentar name not in alerta; leave id
            if a.get("parlamentar_id") and not a.get("parlamentar"):
                a["parlamentar"] = f"#{a.get('parlamentar_id')}"
        self.tabela.set_rows(alertas)
        self.vazio.setVisible(not alertas)
        self.tabela.setVisible(bool(alertas))
        nao_lidos = sum(1 for a in alertas if not a.get("lido"))
        self.status.setText(f"{format_int(len(alertas))} alerta(s) · {format_int(nao_lidos)} não lido(s).")

    def ao_exibir(self) -> None:
        self.refresh()

    def _marcar_lido(self, dados: dict) -> None:
        try:
            self.repo.marcar_alerta_lido(int(dados.get("id")), True)
        except Exception:  # noqa: BLE001
            pass
        self.refresh()

    def _marcar_todos(self) -> None:
        try:
            self.repo.marcar_todos_alertas_lidos()
        except Exception:  # noqa: BLE001
            pass
        self.refresh()