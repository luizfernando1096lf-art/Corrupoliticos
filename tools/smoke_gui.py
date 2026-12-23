"""Smoke test da GUI em modo MySQL real (offscreen)."""
from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE))

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication

from src.config import Settings
from src.database.connection import Database
from src.database.repository import Repository
from src.ui import theme
from src.ui.main_window import MainWindow
from src.utils.logging_setup import setup_logging


def main() -> int:
    settings = Settings.load()
    setup_logging(settings.log_dir)
    app = QApplication([])
    theme.apply_theme(app)
    print("db:", settings.db)
    db = Database(settings.db)
    db.connect()
    janela = MainWindow(Repository(db), settings)
    janela.show()
    print("pagina inicial:", janela.stack.currentIndex())
    print("banner vazio (nao oculto):", not janela.pagina_dashboard.banner_vazio.isHidden())
    print("paginas:", len(janela.paginas), "| indice sincronizacao:", janela.indice_sync)
    indice_auditoria = janela.paginas.index(janela.pagina_auditoria)
    janela._ir(indice_auditoria)
    print("indice auditoria:", indice_auditoria)
    print("auditoria visivel:", janela.pagina_auditoria.isVisible())
    print("banner auditoria:", not janela.pagina_auditoria.banner.isHidden())
    def encerrar() -> None:
        janela.close()
        app.quit()

    QTimer.singleShot(3000, encerrar)
    print("exec:", app.exec())
    print("fim")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
