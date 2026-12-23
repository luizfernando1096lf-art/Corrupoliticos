import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE))

from PySide6.QtGui import QFontDatabase
from PySide6.QtWidgets import QApplication

from src.config import Settings
from src.demo import DemoRepository
from src.ui import theme
from src.ui.main_window import MainWindow

app = QApplication([])
for fonte in ("C:/Windows/Fonts/segoeui.ttf", "C:/Windows/Fonts/segoeuib.ttf", "C:/Windows/Fonts/seguisb.ttf"):
    QFontDatabase.addApplicationFont(fonte)
theme.apply_theme(app)
repo = DemoRepository()
janela = MainWindow(repo, Settings.load(), demo=True)
janela.resize(1440, 900)
janela.show()
for _ in range(20):
    app.processEvents()
janela._ir(2)
for _ in range(12):
    app.processEvents()

tabela = janela.pagina_categorias.tabela_forn
print("viewport", tabela.viewport().width(), "table", tabela.width())
for i in range(tabela.model().columnCount()):
    print(i, tabela.model().headerData(i, 1), "largura", tabela.columnWidth(i), "modo", tabela.horizontalHeader().sectionResizeMode(i))
print("scroll h", tabela.horizontalScrollBar().value(), tabela.horizontalScrollBar().maximum())
print("rows", len(tabela.rows))
print("row0", tabela.rows[0])
for i in range(tabela.model().columnCount()):
    print(" display", i, repr(tabela.model().index(0, i).data()))
print("visible cols", [tabela.isColumnHidden(i) for i in range(tabela.model().columnCount())])
