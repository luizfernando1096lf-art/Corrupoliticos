"""Diálogo de configuração inicial do MySQL."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (
    QDialog,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
)

from src.config import DatabaseConfig, Settings
from src.database.connection import Database, DatabaseError, test_connection
from src.ui import theme
from src.ui.widgets.common import Card, HeaderBlock
from src.ui.widgets.filters import LabeledField


class DatabaseSetupDialog(QDialog):
    def __init__(self, settings: Settings, parent=None, *, mensagem: str = "") -> None:
        super().__init__(parent)
        self.settings = settings
        self.database: Database | None = None
        self.setWindowTitle("Configurar MySQL")
        self.setMinimumWidth(560)
        self.setModal(True)
        self._construir(mensagem)

    def _construir(self, mensagem: str) -> None:
        raiz = QVBoxLayout(self)
        raiz.setContentsMargins(26, 24, 26, 24)
        raiz.setSpacing(16)

        raiz.addWidget(
            HeaderBlock(
                "Conecte o banco de dados",
                "O Corrupoliticos usa MySQL para armazenar parlamentares e despesas.",
            )
        )

        if mensagem:
            erro = QLabel(mensagem)
            erro.setObjectName("errorBanner")
            erro.setWordWrap(True)
            raiz.addWidget(erro)

        card = Card()
        cfg = self.settings.db
        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(12)
        self.host = QLineEdit(cfg.host)
        self.porta = QSpinBox()
        self.porta.setRange(1, 65535)
        self.porta.setValue(int(cfg.port))
        self.usuario = QLineEdit(cfg.user)
        self.senha = QLineEdit(cfg.password)
        self.senha.setEchoMode(QLineEdit.EchoMode.Password)
        self.banco = QLineEdit(cfg.database)

        grid.addWidget(LabeledField("Host", self.host), 0, 0, 1, 2)
        grid.addWidget(LabeledField("Porta", self.porta), 0, 2)
        grid.addWidget(LabeledField("Usuário", self.usuario), 1, 0)
        grid.addWidget(LabeledField("Senha", self.senha), 1, 1)
        grid.addWidget(LabeledField("Banco de dados", self.banco), 2, 0, 1, 3)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        card.body.addLayout(grid)

        dica = QLabel(
            "O banco e as tabelas são criados automaticamente se o usuário tiver permissão. "
            "Caso contrário, execute o schema.sql no MySQL antes de conectar."
        )
        dica.setObjectName("dim")
        dica.setWordWrap(True)
        card.body.addWidget(dica)

        self.status = QLabel("")
        self.status.setWordWrap(True)
        self.status.setObjectName("dim")
        card.body.addWidget(self.status)
        raiz.addWidget(card)

        botoes = QHBoxLayout()
        self.btn_testar = QPushButton("Testar conexão")
        self.btn_testar.setProperty("variant", "ghost")
        self.btn_testar.clicked.connect(self._testar)
        botoes.addWidget(self.btn_testar)
        botoes.addStretch(1)
        btn_sair = QPushButton("Sair")
        btn_sair.setProperty("variant", "ghost")
        btn_sair.clicked.connect(self.reject)
        botoes.addWidget(btn_sair)
        self.btn_conectar = QPushButton("Conectar e abrir")
        self.btn_conectar.setProperty("variant", "primary")
        self.btn_conectar.setFixedHeight(38)
        self.btn_conectar.clicked.connect(self._conectar)
        botoes.addWidget(self.btn_conectar)
        raiz.addLayout(botoes)

    def _cfg(self) -> DatabaseConfig:
        return DatabaseConfig(
            host=self.host.text().strip() or "127.0.0.1",
            port=int(self.porta.value()),
            user=self.usuario.text().strip() or "root",
            password=self.senha.text(),
            database=self.banco.text().strip() or "corrupoliticos",
        )

    def _testar(self) -> None:
        QGuiApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            ok, msg = test_connection(self._cfg())
        finally:
            QGuiApplication.restoreOverrideCursor()
        self.status.setStyleSheet(f"color: {theme.ACCENT if ok else theme.RED}; font-size: 11px;")
        self.status.setText(msg)

    def _conectar(self) -> None:
        cfg = self._cfg()
        QGuiApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            banco = Database(cfg)
            banco.connect()
        except (DatabaseError, Exception) as exc:  # noqa: BLE001
            self.status.setStyleSheet(f"color: {theme.RED}; font-size: 11px;")
            self.status.setText(str(exc))
            QMessageBox.critical(self, "Não foi possível conectar", str(exc))
            return
        finally:
            QGuiApplication.restoreOverrideCursor()

        self.database = banco
        self.settings.db = cfg
        try:
            self.settings.save_database(cfg)
        except OSError:
            pass
        self.accept()
