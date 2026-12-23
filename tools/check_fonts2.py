import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtGui import QFont, QFontDatabase
from PySide6.QtWidgets import QApplication, QLabel

app = QApplication([])
for path in ("C:/Windows/Fonts/segoeui.ttf", "C:/Windows/Fonts/arial.ttf"):
    ident = QFontDatabase.addApplicationFont(path)
    print(path, "id", ident, "familias", QFontDatabase.applicationFontFamilies(ident) if ident >= 0 else None)
fam = QFontDatabase.families()
print("total agora:", len(fam), fam[:10])
if fam:
    lbl = QLabel("Olá mundo R$ 1.234,56 - ÁÉÍÓÚ çãõ")
    lbl.setFont(QFont(fam[0], 18))
    lbl.resize(600, 70)
    lbl.show()
    app.processEvents()
    lbl.grab().save("docs/font_test.png")
    print("salvo", fam[0])
