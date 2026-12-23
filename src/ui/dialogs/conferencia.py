"""Diálogo para registrar a conferência de um indício/nota."""
from __future__ import annotations

from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
)

from src.ui import theme


class ConferenciaDialog(QDialog):
    def __init__(
        self,
        repo,
        *,
        parlamentar_id: int | None,
        regra: str,
        despesas_ids: str | None,
        status_atual: str = "em_analise",
        justificativa_atual: str = "",
        responsavel_atual: str = "",
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.repo = repo
        self.parlamentar_id = parlamentar_id
        self.regra = regra
        self.despesas_ids = despesas_ids
        self.setWindowTitle("Conferência do indício")
        self.resize(520, 360)
        self._construir(status_atual, justificativa_atual, responsavel_atual)

    def _construir(self, status, justificativa, responsavel) -> None:
        raiz = QVBoxLayout(self)
        raiz.setContentsMargins(20, 18, 20, 18)
        raiz.setSpacing(10)

        raiz.addWidget(QLabel(f"Regra: {self.regra}"))
        if self.despesas_ids:
            raiz.addWidget(QLabel(f"Notas: {self.despesas_ids}"))

        raiz.addWidget(QLabel("Status:"))
        self.combo_status = QComboBox()
        self.combo_status.addItem("Em análise", "em_analise")
        self.combo_status.addItem("Confirmado", "confirmado")
        self.combo_status.addItem("Descartado", "descartado")
        idx = self.combo_status.findData(status)
        if idx >= 0:
            self.combo_status.setCurrentIndex(idx)
        raiz.addWidget(self.combo_status)

        raiz.addWidget(QLabel("Justificativa:"))
        self.txt_justificativa = QTextEdit()
        self.txt_justificativa.setPlainText(justificativa or "")
        self.txt_justificativa.setFixedHeight(120)
        raiz.addWidget(self.txt_justificativa)

        raiz.addWidget(QLabel("Responsável:"))
        self.txt_responsavel = QLineEdit(responsavel or "")
        raiz.addWidget(self.txt_responsavel)

        botoes = QHBoxLayout()
        botoes.addStretch(1)
        btn_cancelar = QPushButton("Cancelar")
        btn_cancelar.setProperty("variant", "ghost")
        btn_cancelar.clicked.connect(self.reject)
        botoes.addWidget(btn_cancelar)
        btn_salvar = QPushButton("Salvar")
        btn_salvar.setProperty("variant", "primary")
        btn_salvar.clicked.connect(self._salvar)
        botoes.addWidget(btn_salvar)
        raiz.addLayout(botoes)

    def _salvar(self) -> None:
        try:
            self.repo.upsert_conferencia(
                parlamentar_id=self.parlamentar_id,
                regra=self.regra,
                despesas_ids=self.despesas_ids,
                status=self.combo_status.currentData(),
                justificativa=self.txt_justificativa.toPlainText().strip() or None,
                responsavel=self.txt_responsavel.text().strip() or None,
            )
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "Conferência", str(exc))
            return
        self.accept()