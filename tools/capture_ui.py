"""Gera capturas das telas em modo demonstração (QA visual).

Executar:  python tools/capture_ui.py [diretorio]
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE))

from PySide6.QtGui import QFontDatabase  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from src.config import Settings  # noqa: E402
from src.demo import DemoRepository  # noqa: E402
from src.ui import theme  # noqa: E402
from src.ui.dialogs.profile import ProfileDialog  # noqa: E402
from src.ui.main_window import MainWindow  # noqa: E402


def bombear(app: QApplication, vezes: int = 8) -> None:
    for _ in range(vezes):
        app.processEvents()


def main() -> int:
    destino = Path(sys.argv[1]) if len(sys.argv) > 1 else BASE / "docs"
    destino.mkdir(parents=True, exist_ok=True)

    app = QApplication([])
    # O plugin "offscreen" do Windows não carrega o banco de fontes do sistema;
    # registramos as fontes manualmente apenas para as capturas de QA.
    for fonte in (
        "C:/Windows/Fonts/segoeui.ttf",
        "C:/Windows/Fonts/segoeuib.ttf",
        "C:/Windows/Fonts/seguisb.ttf",
        "C:/Windows/Fonts/consola.ttf",
    ):
        QFontDatabase.addApplicationFont(fonte)
    theme.apply_theme(app)
    repo = DemoRepository()
    janela = MainWindow(repo, Settings.load(), demo=True)
    janela.resize(1440, 900)
    janela.show()
    bombear(app, 20)

    nomes = ["dashboard", "parlamentares", "categorias", "sincronizacao"]
    for indice, nome in enumerate(nomes):
        janela._ir(indice)
        bombear(app, 12)
        caminho = destino / f"ui_{nome}.png"
        janela.grab().save(str(caminho))
        print("salvo", caminho)

    # Perfil do parlamentar (primeiro do ranking)
    ranking = repo.ranking(None, None, limite=1)
    if ranking:
        dialogo = ProfileDialog(repo, ranking[0]["id"], janela)
        dialogo.show()
        bombear(app, 15)
        caminho = destino / "ui_perfil.png"
        dialogo.grab().save(str(caminho))
        print("salvo", caminho)
        dialogo.close()

    janela.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
