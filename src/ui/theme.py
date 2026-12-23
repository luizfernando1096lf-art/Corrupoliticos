"""Tema visual (cores, fontes e folha de estilo global)."""
from __future__ import annotations

from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import QApplication

BG = "#0B0F14"
SIDEBAR = "#0E141C"
CARD = "#141B25"
CARD_ALT = "#101720"
INPUT = "#0F1620"
BORDER = "#212C3A"
BORDER_SOFT = "#1A2432"
TEXT = "#E8EEF5"
MUTED = "#8FA0B5"
MUTED_DIM = "#5F7186"
ACCENT = "#00C48C"
ACCENT_HOVER = "#00D89B"
ACCENT_DARK = "#0A3A2C"
BLUE = "#4C8DFF"
AMBER = "#F5B546"
RED = "#FF6B6B"
PURPLE = "#A78BFA"
TEAL = "#22D3EE"

FONT_FAMILY = "Segoe UI"

_AVATAR_COLORS = (
    "#1E4D3F", "#1D3B5C", "#4A2E5C", "#5C3A1E",
    "#1E5C56", "#4D1E2E", "#2F4A1E", "#3B3B5C",
)


def cor_avatar(nome: str | None) -> str:
    import hashlib

    seed = hashlib.md5((nome or "?").encode("utf-8")).hexdigest()
    return _AVATAR_COLORS[int(seed[:2], 16) % len(_AVATAR_COLORS)]


def font(size: int = 10, weight: int = 400, *, letter_spacing: float = 0.0) -> QFont:
    f = QFont(FONT_FAMILY, size)
    f.setWeight(QFont.Weight(weight))
    if letter_spacing:
        f.setLetterSpacing(QFont.AbsoluteSpacing, letter_spacing)
    return f


def color(value: str, alpha: int | None = None) -> QColor:
    c = QColor(value)
    if alpha is not None:
        c.setAlpha(alpha)
    return c


def apply_theme(app: QApplication) -> None:
    app.setFont(font(10))
    app.setStyle("Fusion")
    app.setStyleSheet(_stylesheet())


def _asset(nome: str) -> str:
    from src.config import resource_path

    return resource_path(f"assets/{nome}").as_posix()


def _stylesheet() -> str:
    return (
        STYLESHEET.replace("@CHEVRON@", _asset("chevron.svg"))
        .replace("@CHECK@", _asset("check.svg"))
    )


def project_icon() -> str | None:
    """Caminho do ícone da aplicação (quando presente)."""
    from src.config import resource_path

    for nome in ("assets/icon.ico", "assets/icon.png"):
        caminho = resource_path(nome)
        if caminho.exists():
            return str(caminho)
    return None


STYLESHEET = f"""
* {{
    font-family: "{FONT_FAMILY}";
    outline: none;
}}
QWidget {{
    color: {TEXT};
    font-size: 13px;
}}
QMainWindow, QWidget#root {{
    background: {BG};
}}
QWidget#sidebar {{
    background: {SIDEBAR};
    border-right: 1px solid {BORDER_SOFT};
}}
QLabel#brandTitle {{
    color: {TEXT};
    font-size: 19px;
    font-weight: 800;
}}
QLabel#brandSub {{
    color: {MUTED_DIM};
    font-size: 9px;
    letter-spacing: 1.0px;
}}
QLabel#pageTitle {{
    font-size: 25px;
    font-weight: 800;
    color: {TEXT};
}}
QLabel#pageSubtitle {{
    color: {MUTED};
    font-size: 12px;
}}
QLabel#sectionTitle {{
    font-size: 14px;
    font-weight: 700;
    color: {TEXT};
}}
QLabel#muted {{ color: {MUTED}; }}
QLabel#dim {{ color: {MUTED_DIM}; font-size: 11px; }}
QLabel#statLabel {{
    color: {MUTED};
    font-size: 10px;
    font-weight: 700;
    letter-spacing: 1.1px;
}}
QLabel#statValue {{
    color: {TEXT};
    font-size: 25px;
    font-weight: 800;
}}
QLabel#statHint {{ color: {MUTED_DIM}; font-size: 11px; }}
QLabel#errorBanner {{
    background: #2A1416;
    border: 1px solid #5A2226;
    border-radius: 8px;
    color: #FFB4B4;
    padding: 10px 14px;
}}
QLabel#infoBanner {{
    background: #12251F;
    border: 1px solid #1D4A3A;
    border-radius: 8px;
    color: #9BE9C9;
    padding: 10px 14px;
}}

QFrame#card {{
    background: {CARD};
    border: 1px solid {BORDER};
    border-radius: 14px;
}}
QFrame#cardSoft {{
    background: {CARD_ALT};
    border: 1px solid {BORDER_SOFT};
    border-radius: 12px;
}}
QFrame#separator {{
    background: {BORDER_SOFT};
    max-height: 1px;
    min-height: 1px;
    border: none;
}}
QFrame#rankRow {{
    background: transparent;
    border-radius: 10px;
}}
QFrame#rankRow:hover {{
    background: {CARD_ALT};
}}

QPushButton {{
    background: {INPUT};
    border: 1px solid {BORDER};
    border-radius: 9px;
    padding: 8px 16px;
    color: {TEXT};
    font-weight: 600;
}}
QPushButton:hover {{ background: #18222E; border-color: #2E3B4D; }}
QPushButton:pressed {{ background: #0C1219; }}
QPushButton:disabled {{ color: {MUTED_DIM}; border-color: {BORDER_SOFT}; }}
QPushButton[variant="primary"] {{
    background: {ACCENT};
    color: #04140E;
    border: 1px solid {ACCENT};
    font-weight: 800;
}}
QPushButton[variant="primary"]:hover {{ background: {ACCENT_HOVER}; border-color: {ACCENT_HOVER}; }}
QPushButton[variant="primary"]:disabled {{ background: #173A2E; border-color: #173A2E; color: #5F8175; }}
QPushButton[variant="ghost"] {{
    background: transparent;
    border: 1px solid {BORDER};
    color: {MUTED};
}}
QPushButton[variant="ghost"]:hover {{ color: {TEXT}; border-color: #34445A; }}
QPushButton[variant="danger"] {{
    background: transparent;
    border: 1px solid #5A2226;
    color: #FF9B9B;
}}
QPushButton[variant="danger"]:hover {{ background: #2A1416; }}
QPushButton[nav="true"] {{
    background: transparent;
    border: none;
    border-left: 3px solid transparent;
    border-radius: 0px;
    padding: 11px 18px;
    text-align: left;
    color: {MUTED};
    font-weight: 600;
}}
QPushButton[nav="true"]:hover {{ background: #131C27; color: {TEXT}; }}
QPushButton[nav="true"]:checked {{
    background: #10241D;
    border-left: 3px solid {ACCENT};
    color: {TEXT};
}}

QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox {{
    background: {INPUT};
    border: 1px solid {BORDER};
    border-radius: 9px;
    padding: 8px 10px;
    color: {TEXT};
    selection-background-color: {ACCENT};
    selection-color: #04140E;
}}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus {{ border-color: {ACCENT}; }}
QLineEdit:disabled, QComboBox:disabled, QDoubleSpinBox:disabled {{ color: {MUTED_DIM}; }}
QComboBox::drop-down {{ border: none; width: 26px; }}
QComboBox::down-arrow {{
    image: url("@CHEVRON@");
    width: 11px;
    height: 7px;
    margin-right: 9px;
}}
QComboBox QAbstractItemView {{
    background: {CARD};
    border: 1px solid {BORDER};
    border-radius: 8px;
    padding: 4px;
    selection-background-color: {ACCENT_DARK};
    selection-color: {TEXT};
    outline: none;
}}
QComboBox QAbstractItemView::item {{ padding: 7px 10px; border-radius: 6px; }}

QCheckBox {{ spacing: 8px; color: {TEXT}; }}
QCheckBox:disabled {{ color: {MUTED_DIM}; }}
QCheckBox::indicator {{
    width: 16px; height: 16px;
    border-radius: 5px;
    border: 1px solid #3A4A5E;
    background: {INPUT};
}}
QCheckBox::indicator:hover {{ border-color: {ACCENT}; }}
QCheckBox::indicator:checked {{
    background: transparent;
    border: none;
    image: url("@CHECK@");
}}

QTableView {{
    background: transparent;
    border: none;
    gridline-color: transparent;
    selection-background-color: #10281F;
    selection-color: {TEXT};
    alternate-background-color: #101720;
}}
QTableView::item {{
    border-bottom: 1px solid {BORDER_SOFT};
    padding: 0px 8px;
}}
QTableView::item:selected {{ background: #10281F; }}
QHeaderView::section {{
    background: {BG};
    color: {MUTED_DIM};
    border: none;
    border-bottom: 1px solid {BORDER};
    padding: 9px 8px;
    font-size: 10px;
    font-weight: 700;
    letter-spacing: 0.8px;
}}
QTableCornerButton::section {{ background: {BG}; border: none; }}

QScrollBar:vertical {{
    background: transparent; width: 10px; margin: 2px;
}}
QScrollBar::handle:vertical {{
    background: #2A3646; border-radius: 4px; min-height: 28px;
}}
QScrollBar::handle:vertical:hover {{ background: #3A4A5E; }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{ background: transparent; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
QScrollBar::handle:horizontal {{ background: #2A3646; border-radius: 4px; min-width: 28px; }}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{ width: 0; }}
QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal {{ background: transparent; }}

QProgressBar {{
    background: {INPUT};
    border: 1px solid {BORDER};
    border-radius: 6px;
    height: 12px;
    text-align: center;
    color: transparent;
}}
QProgressBar::chunk {{ background: {ACCENT}; border-radius: 5px; }}

QTabWidget::pane {{
    border: 1px solid {BORDER};
    border-radius: 12px;
    background: {CARD};
    top: -1px;
}}
QTabBar::tab {{
    background: transparent;
    color: {MUTED};
    padding: 9px 18px;
    margin-right: 4px;
    border: none;
    border-bottom: 2px solid transparent;
    font-weight: 600;
}}
QTabBar::tab:hover {{ color: {TEXT}; }}
QTabBar::tab:selected {{
    color: {TEXT};
    border-bottom: 2px solid {ACCENT};
}}
QTabBar::tab:disabled {{ color: {MUTED_DIM}; }}

QTextBrowser#analiseTexto {{
    background: {INPUT};
    border: 1px solid {BORDER};
    border-radius: 10px;
    color: {TEXT};
    padding: 14px 16px;
    font-family: "{FONT_FAMILY}";
    font-size: 12.5px;
}}

QPlainTextEdit, QTextEdit {{
    background: {INPUT};
    border: 1px solid {BORDER};
    border-radius: 10px;
    color: {MUTED};
    padding: 8px;
    font-family: "Cascadia Mono", "Consolas", monospace;
    font-size: 11px;
}}

QToolTip {{
    background: {CARD};
    color: {TEXT};
    border: 1px solid {BORDER};
    padding: 6px 8px;
    border-radius: 6px;
}}
QDialog {{ background: {BG}; }}
QMessageBox {{ background: {CARD}; }}
QMessageBox QLabel {{ color: {TEXT}; }}
QFileDialog {{ background: {BG}; }}
QSplitter::handle {{ background: transparent; }}
QMenu {{
    background: {CARD}; border: 1px solid {BORDER}; border-radius: 8px; padding: 6px;
}}
QMenu::item {{ padding: 7px 18px; border-radius: 6px; }}
QMenu::item:selected {{ background: {ACCENT_DARK}; }}
"""
