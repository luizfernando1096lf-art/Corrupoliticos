import os, sys
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtWidgets import QApplication, QLabel
from PySide6.QtGui import QFontDatabase
app = QApplication([])
fam = QFontDatabase.families()
print("total families:", len(fam))
print("primeiras:", fam[:20])
print("tem Segoe UI:", "Segoe UI" in fam, "Arial:", "Arial" in fam, "DejaVu:", [f for f in fam if "DejaVu" in f][:3])
for f in ("Segoe UI", "Arial", "Tahoma", "DejaVu Sans"):
    lbl = QLabel("Olá mundo R$ 1.234,56")
    lbl.setFont(__import__("PySide6.QtGui", fromlist=["QFont"]).QFont(f, 16))
    lbl.resize(400, 60); lbl.show()
    app.processEvents()
    lbl.grab().save(f"docs/font_{f.replace(' ','_')}.png")
print("done")
