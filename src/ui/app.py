"""Inicialização da aplicação Qt."""
from __future__ import annotations

import logging
import sys
import traceback

from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication, QDialog, QMessageBox

from src.config import APP_NAME, APP_TITLE, APP_VERSION, DatabaseConfig, Settings
from src.database.connection import Database, DatabaseError
from src.database.repository import Repository
from src.ui import theme
from src.ui.dialogs.database import DatabaseSetupDialog
from src.ui.main_window import MainWindow
from src.utils.logging_setup import setup_logging

logger = logging.getLogger("corrupoliticos")


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    demo = "--demo" in args
    local = "--local" in args

    settings = Settings.load()
    setup_logging(settings.log_dir)
    logger.info("Iniciando %s %s (demo=%s)", APP_NAME, APP_VERSION, demo)

    app = QApplication(sys.argv[:1])
    app.setApplicationName(APP_NAME)
    app.setApplicationDisplayName(APP_TITLE)
    app.setApplicationVersion(APP_VERSION)
    theme.apply_theme(app)

    def _excepthook(tipo, valor, tb):
        texto = "".join(traceback.format_exception(tipo, valor, tb))
        logger.error("Exceção não tratada:\n%s", texto)
        QMessageBox.critical(
            None,
            "Erro inesperado",
            f"Ocorreu um erro inesperado:\n\n{valor}\n\n"
            f"Detalhes técnicos foram gravados em {settings.log_dir}",
        )

    sys.excepthook = _excepthook

    if local and not demo:
        from src.localdb import ensure_running

        try:
            cfg = ensure_running()
        except Exception as exc:  # noqa: BLE001
            logger.exception("Falha ao iniciar o MySQL local")
            QMessageBox.critical(
                None,
                "MySQL local",
                "Não foi possível iniciar o MySQL portátil do projeto.\n\n"
                f"{exc}\n\n"
                f"Detalhes em {settings.log_dir}",
            )
            return 1
        settings.db = DatabaseConfig(
            host=str(cfg["host"]),
            port=int(cfg["port"]),
            user=str(cfg["user"]),
            password=str(cfg["password"]),
            database=str(cfg["database"]),
        )
        logger.info(
            "MySQL local: %s:%s/%s",
            settings.db.host,
            settings.db.port,
            settings.db.database,
        )

    if demo:
        from src.demo import DemoRepository

        repo = DemoRepository()
    else:
        banco = Database(settings.db)
        try:
            banco.connect()
        except DatabaseError as exc:
            dialogo = DatabaseSetupDialog(settings, mensagem=str(exc))
            if dialogo.exec() != QDialog.DialogCode.Accepted or dialogo.database is None:
                return 1
            banco = dialogo.database
        except Exception as exc:  # noqa: BLE001
            dialogo = DatabaseSetupDialog(settings, mensagem=f"Erro inesperado: {exc}")
            if dialogo.exec() != QDialog.DialogCode.Accepted or dialogo.database is None:
                return 1
            banco = dialogo.database
        repo = Repository(banco)

    janela = MainWindow(repo, settings, demo=demo)
    icone = theme.project_icon()
    if icone is not None:
        janela.setWindowIcon(QIcon(icone))
        app.setWindowIcon(QIcon(icone))
    janela.showMaximized()
    return app.exec()
