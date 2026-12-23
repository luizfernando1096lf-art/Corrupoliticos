"""Diálogo com a metodologia, limiares e limites da auditoria."""
from __future__ import annotations

from PySide6.QtWidgets import QDialog, QDialogButtonBox, QTextBrowser, QVBoxLayout, QWidget

from src.audit.regras import metodologia_markdown


class MetodologiaDialog(QDialog):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Metodologia da auditoria")
        self.resize(780, 680)
        self.setMinimumSize(620, 480)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 18, 18, 14)
        layout.setSpacing(12)

        texto = QTextBrowser()
        texto.setObjectName("analiseTexto")
        texto.setOpenExternalLinks(False)
        texto.setMarkdown(metodologia_markdown())
        layout.addWidget(texto, 1)

        botoes = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        botoes.rejected.connect(self.reject)
        botoes.accepted.connect(self.accept)
        layout.addWidget(botoes)
