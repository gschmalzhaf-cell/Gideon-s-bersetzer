"""Kuscheliges saisonales Design im „Cozy Literary Atelier“-Stil (Qt-Stylesheet & Assets).

Modus "seasonal" (Standard): die Palette wechselt mit der Jahreszeit –
  Herbst  (Sep–Nov): warmes Creme/Amber, Akzent Kastanie      🍂
  Winter  (Dez–Feb): eisiges Blau, Akzent warmes Kerzenrot     ❄️
  Frühling (Mär–Mai): frisches Grün, Akzent Blattgrün           🌸
  Sommer  (Jun–Aug): warmes Sand, Akzent Gold/Teal             ☀️
Daneben fest wählbar: "light" (hell) und "dark" (kuschelig-warmes Dunkel).

Einstellung: Feld "theme" in settings.json, wählbar in den Einstellungen.
"""

from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

APP_TITLE = "Gideon's Übersetzer"

# wählbare Modi: (id, Label für die Combo in den Einstellungen)
THEME_CHOICES = [
    ("seasonal", "Automatisch – kuschelig-saisonal"),
    ("light", "Hell"),
    ("dark", "Dunkel (kuschelig)"),
]
THEME_IDS = {tid for tid, _label in THEME_CHOICES}

SEASON_EMOJI = {"autumn": "\U0001F342", "winter": "\u2744\uFE0F", "spring": "\U0001F338", "summer": "\u2600\uFE0F"}
SEASON_NAME_DE = {"autumn": "Herbst", "winter": "Winter", "spring": "Frühling", "summer": "Sommer"}

# Paletten: warme, dezente Töne + semantische Statusfarben; Akzentfarbe für primäre Buttons/Auswahl/Fortschritt.
PALETTES = {
    "autumn": {
        "bg_top": "#f8ede0", "bg_bottom": "#edd4b4", "window": "#f9f0e2", "text": "#3f2b1c", "muted": "#755941",
        "accent": "#b5651d", "accent_hover": "#cc7628", "accent_pressed": "#8f4d14", "accent_soft": "#f4dec2",
        "btn_bg": "#fff9f0", "btn_hover": "#f5e4ca", "btn_pressed": "#ebd2ae",
        "field": "#fffcf6", "border": "#d7be9e", "disabled": "#c6b092", "group": "#f6ead7",
        "card_bg": "#fdf6ea", "surface_subtle": "#fbf1e2", "badge_bg": "#f2dec3",
        "success": "#2e6b3e", "success_bg": "#e7f4e9", "success_border": "#a7d1af",
        "warning": "#9a5210", "warning_bg": "#fdf0dc", "warning_border": "#dfb379",
        "danger": "#a63628", "danger_bg": "#fceae7", "danger_border": "#df9f96", "danger_hover": "#f8dad5",
        "scroll_handle": "#cfb493", "scroll_hover": "#b5651d",
    },
    "winter": {
        "bg_top": "#edf2f8", "bg_bottom": "#d4e1ec", "window": "#eff4f9", "text": "#253342", "muted": "#566a7f",
        "accent": "#b04a3a", "accent_hover": "#c65d4c", "accent_pressed": "#8d382b", "accent_soft": "#f2deda",
        "btn_bg": "#f9fbfd", "btn_hover": "#e4edf5", "btn_pressed": "#d4e1ed",
        "field": "#fcfdff", "border": "#b9c9d8", "disabled": "#a5b5c4", "group": "#e6eef5",
        "card_bg": "#f5f9fc", "surface_subtle": "#edf3f8", "badge_bg": "#dce7f1",
        "success": "#2b6944", "success_bg": "#e5f3ea", "success_border": "#a2cfa9",
        "warning": "#9c5514", "warning_bg": "#fcf0de", "warning_border": "#dfb782",
        "danger": "#a6342a", "danger_bg": "#fbe9e7", "danger_border": "#dfa099", "danger_hover": "#f6d8d4",
        "scroll_handle": "#a9bccd", "scroll_hover": "#b04a3a",
    },
    "spring": {
        "bg_top": "#f0f7ec", "bg_bottom": "#d9ebcf", "window": "#f3f9ee", "text": "#2c3b26", "muted": "#586e4d",
        "accent": "#6d9444", "accent_hover": "#81aa55", "accent_pressed": "#567834", "accent_soft": "#e1efd4",
        "btn_bg": "#f9fdf5", "btn_hover": "#e7f2dc", "btn_pressed": "#d7e8c8",
        "field": "#fdfff9", "border": "#c0d6ae", "disabled": "#adc19d", "group": "#e9f3e0",
        "card_bg": "#f6fbf1", "surface_subtle": "#eef6e7", "badge_bg": "#dcecd0",
        "success": "#2b6a3c", "success_bg": "#e5f4e8", "success_border": "#9fcfa9",
        "warning": "#9a5712", "warning_bg": "#fcf1de", "warning_border": "#deb87e",
        "danger": "#a8382b", "danger_bg": "#fceae7", "danger_border": "#dfa29a", "danger_hover": "#f7dad5",
        "scroll_handle": "#b0c99d", "scroll_hover": "#6d9444",
    },
    "summer": {
        "bg_top": "#fef6e2", "bg_bottom": "#f5dfB3", "window": "#fdf8ec", "text": "#45361b", "muted": "#786239",
        "accent": "#c48426", "accent_hover": "#d99a3c", "accent_pressed": "#9e681b", "accent_soft": "#f9e7be",
        "btn_bg": "#fffcf2", "btn_hover": "#f7e9c6", "btn_pressed": "#eedaa9",
        "field": "#fffef8", "border": "#e0ca9b", "disabled": "#cfb98a", "group": "#faf0d9",
        "card_bg": "#fef9ec", "surface_subtle": "#fcf4e1", "badge_bg": "#f5e4be",
        "success": "#2d6b3e", "success_bg": "#e8f4e9", "success_border": "#a6d1ae",
        "warning": "#9c5410", "warning_bg": "#fdf0db", "warning_border": "#e0b377",
        "danger": "#aa3829", "danger_bg": "#fcebe8", "danger_border": "#e0a198", "danger_hover": "#f7dcd7",
        "scroll_handle": "#d5bc89", "scroll_hover": "#c48426",
    },
    "light": {
        "bg_top": "#fcf9f4", "bg_bottom": "#efe8de", "window": "#fdfaf5", "text": "#352f2a", "muted": "#6e6358",
        "accent": "#467bb0", "accent_hover": "#5a90c6", "accent_pressed": "#356392", "accent_soft": "#dde9f5",
        "btn_bg": "#ffffff", "btn_hover": "#efe8df", "btn_pressed": "#e2d8cc",
        "field": "#ffffff", "border": "#d6cdc2", "disabled": "#c2b9ad", "group": "#f5f0e8",
        "card_bg": "#fcfaf6", "surface_subtle": "#f8f4ee", "badge_bg": "#eae2d7",
        "success": "#286b3e", "success_bg": "#e6f4ea", "success_border": "#a2cfa9",
        "warning": "#995412", "warning_bg": "#fdf1de", "warning_border": "#deb67e",
        "danger": "#aa352b", "danger_bg": "#fceae8", "danger_border": "#dfa09a", "danger_hover": "#f7dad6",
        "scroll_handle": "#c7beb2", "scroll_hover": "#467bb0",
    },
    "dark": {
        "bg_top": "#352e27", "bg_bottom": "#25201b", "window": "#2e2822", "text": "#f2e8da", "muted": "#b8aa97",
        "accent": "#e09858", "accent_hover": "#f0ad70", "accent_pressed": "#c37c3f", "accent_soft": "#4a392a",
        "btn_bg": "#443d34", "btn_hover": "#534a3f", "btn_pressed": "#3a342c",
        "field": "#3c362e", "border": "#5b5145", "disabled": "#6c6255", "group": "#352f28",
        "card_bg": "#3b342c", "surface_subtle": "#322c25", "badge_bg": "#494035",
        "success": "#8fd4a0", "success_bg": "#273b2d", "success_border": "#3f6348",
        "warning": "#f0ba73", "warning_bg": "#443422", "warning_border": "#735431",
        "danger": "#f09086", "danger_bg": "#442825", "danger_border": "#7a433d", "danger_hover": "#54312d",
        "scroll_handle": "#665c4f", "scroll_hover": "#e09858",
    },
}

_QSS_TEMPLATE = """
QMainWindow, QDialog, QWizard {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 __BG_TOP__, stop:1 __BG_BOTTOM__);
}
#central { background: transparent; }
QWidget {
    color: __TEXT__;
    background: transparent;
    font-family: "Segoe UI", "Noto Sans", "DejaVu Sans", sans-serif;
    font-size: 10pt;
}
QLabel, QCheckBox, QRadioButton { background: transparent; color: __TEXT__; }

/* --- Brand Header --- */
QFrame#brandHeader {
    background-color: __CARD_BG__;
    border: 1px solid __BORDER__;
    border-radius: 14px;
}
QLabel#headerTitle {
    font-size: 15.5pt;
    font-weight: 700;
    color: __TEXT__;
}
QLabel#headerSubtitle, QLabel#hintLabel {
    color: __MUTED__;
    font-size: 9.2pt;
}
QLabel#versionBadge {
    background-color: __BADGE_BG__;
    color: __MUTED__;
    border: 1px solid __BORDER__;
    border-radius: 9px;
    padding: 2px 8px;
    font-size: 8.5pt;
    font-weight: 600;
}
QLabel#langChip {
    background-color: __ACCENT_SOFT__;
    color: __ACCENT__;
    border: 1px solid __BORDER__;
    border-radius: 10px;
    padding: 2px 10px;
    font-size: 8.8pt;
    font-weight: 700;
}
QLabel#seasonBadge {
    background-color: __BTN_BG__;
    color: __ACCENT__;
    border: 1px solid __BORDER__;
    border-radius: 10px;
    padding: 2px 10px;
    font-size: 8.8pt;
    font-weight: 600;
}

/* --- Status & Mode Badges --- */
QLabel#modeBadge {
    background-color: __BTN_BG__;
    color: __TEXT__;
    border: 1px solid __BORDER__;
    border-radius: 9px;
    padding: 6px 12px;
    font-weight: 600;
}
QLabel#modeBadge[state="ready"] {
    background-color: __SUCCESS_BG__;
    color: __SUCCESS__;
    border: 1px solid __SUCCESS_BORDER__;
}
QLabel#modeBadge[state="warn"] {
    background-color: __WARNING_BG__;
    color: __WARNING__;
    border: 1px solid __WARNING_BORDER__;
}
QLabel#modeBadge[state="online"] {
    background-color: __DANGER_BG__;
    color: __DANGER__;
    border: 1px solid __DANGER_BORDER__;
}

/* --- Drop-Zone Empty State --- */
QFrame#dropZoneCard {
    background-color: __SURFACE_SUBTLE__;
    border: 2px dashed __BORDER__;
    border-radius: 11px;
}
QFrame#dropZoneCard[dragActive="true"] {
    background-color: __ACCENT_SOFT__;
    border: 2px solid __ACCENT__;
}
QLabel#dropZoneTitle {
    font-size: 11pt;
    font-weight: 700;
    color: __TEXT__;
}

/* --- Callout & KPI Cards --- */
QFrame#warningCard {
    background-color: __WARNING_BG__;
    border: 1px solid __WARNING_BORDER__;
    border-radius: 10px;
}
QFrame#infoCard {
    background-color: __CARD_BG__;
    border: 1px solid __BORDER__;
    border-radius: 10px;
}
QFrame#researchCard {
    background-color: __CARD_BG__;
    border: 1px solid __BORDER__;
    border-radius: 10px;
}
QFrame#metricCard {
    background-color: __CARD_BG__;
    border: 1px solid __BORDER__;
    border-radius: 10px;
}
QLabel#metricValue {
    font-size: 14pt;
    font-weight: 700;
    color: __ACCENT__;
}
QLabel#metricLabel {
    font-size: 8.8pt;
    color: __MUTED__;
    font-weight: 600;
}
QLabel#statusOk {
    color: __SUCCESS__;
    font-weight: 600;
}
QLabel#statusErr {
    color: __DANGER__;
    font-weight: 600;
}

/* --- Checkboxes & Radios --- */
QCheckBox { spacing: 8px; }
QCheckBox::indicator {
    width: 17px;
    height: 17px;
    border: 1.5px solid __BORDER__;
    border-radius: 5px;
    background-color: __FIELD__;
}
QCheckBox::indicator:hover { border-color: __ACCENT__; }
QCheckBox::indicator:checked {
    background-color: __ACCENT__;
    border: 2px solid __ACCENT_PRESSED__;
}
QRadioButton { spacing: 8px; }
QRadioButton::indicator {
    width: 16px;
    height: 16px;
    border: 2px solid __BORDER__;
    border-radius: 10px;
    background-color: __FIELD__;
}
QRadioButton::indicator:hover { border-color: __ACCENT__; }
QRadioButton::indicator:checked {
    width: 10px;
    height: 10px;
    background-color: #ffffff;
    border: 5px solid __ACCENT__;
    border-radius: 10px;
}

/* --- Buttons --- */
QPushButton {
    background-color: __BTN_BG__;
    color: __TEXT__;
    border: 1px solid __BORDER__;
    border-radius: 9px;
    padding: 6px 14px;
    font-weight: 600;
    min-height: 20px;
}
QPushButton:hover {
    background-color: __BTN_HOVER__;
    border-color: __ACCENT__;
}
QPushButton:pressed { background-color: __BTN_PRESSED__; }
QPushButton:disabled {
    background-color: __GROUP__;
    color: __DISABLED__;
    border-color: __BORDER__;
}
QPushButton#ghostButton {
    background-color: transparent;
    border: 1px solid transparent;
    border-radius: 8px;
    padding: 5px 10px;
    font-weight: 600;
    color: __TEXT__;
}
QPushButton#ghostButton:hover {
    background-color: __BTN_HOVER__;
    border-color: __BORDER__;
}
QPushButton#ghostButton:pressed {
    background-color: __BTN_PRESSED__;
}
QPushButton#primaryButton, QPushButton[primary="true"] {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 __ACCENT_HOVER__, stop:1 __ACCENT__);
    color: #ffffff;
    border: 1px solid __ACCENT_PRESSED__;
    border-radius: 10px;
    padding: 8px 20px;
    font-size: 10.5pt;
    font-weight: 700;
}
QPushButton#primaryButton:hover, QPushButton[primary="true"]:hover {
    background-color: __ACCENT_HOVER__;
    background: __ACCENT_HOVER__;
}
QPushButton#primaryButton:pressed, QPushButton[primary="true"]:pressed {
    background-color: __ACCENT_PRESSED__;
    background: __ACCENT_PRESSED__;
}
QPushButton#primaryButton:disabled, QPushButton[primary="true"]:disabled {
    background: __DISABLED__;
    color: #f5f0e8;
    border-color: __DISABLED__;
}
QPushButton#dangerButton {
    background-color: __DANGER_BG__;
    color: __DANGER__;
    border: 1px solid __DANGER_BORDER__;
    border-radius: 9px;
    padding: 7px 15px;
    font-weight: 600;
}
QPushButton#dangerButton:hover {
    background-color: __DANGER_HOVER__;
    border-color: __DANGER__;
}
QPushButton#dangerButton:disabled {
    background-color: __GROUP__;
    color: __DISABLED__;
    border-color: __BORDER__;
}

/* --- Inputs, Lists & Editors --- */
QLineEdit, QPlainTextEdit, QListWidget, QComboBox, QSpinBox, QDoubleSpinBox {
    background-color: __FIELD__;
    color: __TEXT__;
    border: 1px solid __BORDER__;
    border-radius: 8px;
    padding: 5px 9px;
}
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox {
    min-height: 22px;
}
QLineEdit:focus, QPlainTextEdit:focus, QListWidget:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus {
    border: 1.5px solid __ACCENT__;
}
QPlainTextEdit#previewText {
    font-family: "Georgia", "Bookerly", "Noto Serif", "DejaVu Serif", serif;
    font-size: 10.5pt;
    padding: 10px 14px;
}
QPlainTextEdit#logText {
    font-family: "Cascadia Mono", "Consolas", "DejaVu Sans Mono", monospace;
    font-size: 9pt;
    padding: 8px 10px;
}
QComboBox::drop-down {
    border: none;
    padding-right: 6px;
}
QComboBox QAbstractItemView {
    background-color: __FIELD__;
    color: __TEXT__;
    border: 1px solid __BORDER__;
    border-radius: 6px;
    selection-background-color: __ACCENT__;
    selection-color: #ffffff;
}
QListWidget::item {
    padding: 7px 10px;
    border-radius: 7px;
    margin: 2px 2px;
}
QListWidget::item:selected { background-color: __ACCENT__; color: #ffffff; }
QListWidget::item:hover:!selected { background-color: __BTN_HOVER__; }

/* --- Progress Bar --- */
QProgressBar {
    background-color: __FIELD__;
    border: 1px solid __BORDER__;
    border-radius: 10px;
    text-align: center;
    color: __TEXT__;
    font-weight: 700;
    min-height: 22px;
}
QProgressBar::chunk {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 __ACCENT__, stop:1 __ACCENT_HOVER__);
    border-radius: 9px;
}

/* --- Group Boxes & Tabs --- */
QGroupBox {
    background-color: __GROUP__;
    border: 1px solid __BORDER__;
    border-radius: 13px;
    margin-top: 4px;
    padding: 30px 14px 12px 14px;
    font-weight: 600;
}
QGroupBox::title {
    subcontrol-origin: padding;
    subcontrol-position: top left;
    left: 14px;
    top: 8px;
    background-color: transparent;
    color: __ACCENT__;
    border: none;
    padding: 0px 2px;
    font-size: 10.2pt;
    font-weight: 700;
}
QTabWidget::pane {
    background-color: __CARD_BG__;
    border: 1px solid __BORDER__;
    border-radius: 10px;
    padding: 6px;
    top: -1px;
}
QTabBar::tab {
    background-color: __BTN_BG__;
    color: __MUTED__;
    border: 1px solid __BORDER__;
    border-bottom: none;
    border-top-left-radius: 9px;
    border-top-right-radius: 9px;
    padding: 7px 15px;
    margin-right: 4px;
    font-weight: 600;
}
QTabBar::tab:selected {
    background-color: __ACCENT__;
    color: #ffffff;
    border-color: __ACCENT__;
}
QTabBar::tab:hover:!selected {
    background-color: __BTN_HOVER__;
    color: __TEXT__;
}

/* --- Scrollbars & Splitters --- */
QScrollBar:vertical {
    background: transparent;
    width: 10px;
    margin: 2px 1px 2px 1px;
}
QScrollBar::handle:vertical {
    background: __SCROLL_HANDLE__;
    min-height: 26px;
    border-radius: 4px;
}
QScrollBar::handle:vertical:hover { background: __SCROLL_HOVER__; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0px; }
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: transparent; }

QScrollBar:horizontal {
    background: transparent;
    height: 10px;
    margin: 1px 2px 1px 2px;
}
QScrollBar::handle:horizontal {
    background: __SCROLL_HANDLE__;
    min-width: 26px;
    border-radius: 4px;
}
QScrollBar::handle:horizontal:hover { background: __SCROLL_HOVER__; }
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width: 0px; }
QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal { background: transparent; }

QSplitter::handle {
    background-color: __BORDER__;
    border-radius: 2px;
    margin: 4px 2px;
}
QSplitter::handle:horizontal { width: 4px; }
QSplitter::handle:vertical { height: 4px; }

/* --- Tooltips, Menus & Dialog Buttons --- */
QToolTip {
    background-color: __FIELD__;
    color: __TEXT__;
    border: 1px solid __BORDER__;
    border-radius: 7px;
    padding: 6px 8px;
}
QDialogButtonBox QPushButton { min-width: 98px; }
QMenu { background-color: __FIELD__; color: __TEXT__; border: 1px solid __BORDER__; border-radius: 6px; }
QMenu::item:selected { background-color: __ACCENT__; color: #ffffff; }
"""


def asset_path(filename: str) -> Path:
    """Löst gebündelte GUI-Assets plattformübergreifend auf (Source-Tree & PyInstaller _MEIPASS)."""
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        candidate = Path(sys._MEIPASS) / "gideons_uebersetzer" / "assets" / filename
        if candidate.is_file():
            return candidate
    return Path(__file__).resolve().parent / "assets" / filename


def load_pixmap(filename: str, size: tuple[int, int] | None = None, rounded_radius: int = 0):
    """Lädt ein gebündeltes PNG-Asset als QPixmap (optional skaliert & abgerundet), oder None."""
    path = asset_path(filename)
    if not path.is_file():
        return None
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import QPainter, QPainterPath, QPixmap

    pm = QPixmap(str(path))
    if pm.isNull():
        return None
    if size is not None:
        w, h = size
        pm = pm.scaled(w, h, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
    if rounded_radius > 0:
        rounded = QPixmap(pm.size())
        rounded.fill(Qt.GlobalColor.transparent)
        painter = QPainter(rounded)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        clip = QPainterPath()
        clip.addRoundedRect(QRectF(0, 0, pm.width(), pm.height()), float(rounded_radius), float(rounded_radius))
        painter.setClipPath(clip)
        painter.drawPixmap(0, 0, pm)
        painter.end()
        return rounded
    return pm


def season_for_date(d: date) -> str:
    """Jahreszeit zu einem Datum: winter (Dez–Feb), spring (Mär–Mai), summer (Jun–Aug), autumn (Sep–Nov)."""
    m = d.month
    if m in (12, 1, 2):
        return "winter"
    if m in (3, 4, 5):
        return "spring"
    if m in (6, 7, 8):
        return "summer"
    return "autumn"


def palette_for(mode: str = "seasonal", today: date | None = None) -> dict:
    """Palette zum Modus; 'seasonal' loest sich ueber das Datum auf; Unbekanntes faellt auf 'seasonal' zurueck."""
    if mode not in PALETTES:
        mode = "seasonal"
    if mode == "seasonal":
        mode = season_for_date(today or date.today())
    return PALETTES[mode]


def season_label(mode: str = "seasonal", today: date | None = None) -> str:
    """z. B. '🍂 Herbst' im saisonalen Modus, sonst leer."""
    if mode != "seasonal":
        return ""
    season = season_for_date(today or date.today())
    return f"{SEASON_EMOJI[season]} {SEASON_NAME_DE[season]}"


def stylesheet_for(mode: str = "seasonal", today: date | None = None) -> str:
    """Qt-Stylesheet (QSS) zur Palette."""
    p = palette_for(mode, today)
    css = _QSS_TEMPLATE
    for key, value in p.items():
        css = css.replace(f"__{key.upper()}__", value)
    return css


def window_title(mode: str = "seasonal", today: date | None = None) -> str:
    """Fenstertitel; im saisonalen Modus mit Jahreszeiten-Emoji."""
    if mode == "seasonal":
        season = season_for_date(today or date.today())
        return f"{SEASON_EMOJI[season]} {APP_TITLE}"
    return APP_TITLE


def create_app_icon(mode: str = "seasonal", today: date | None = None):
    """Lädt das Nano-Banana-App-Emblem als Multi-Size-QIcon (mit QPainter-Fallback)."""
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import QColor, QIcon, QImage, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap

    icon = QIcon()
    master = asset_path("app_icon_256.png")
    small = asset_path("app_icon_64.png")
    if master.is_file():
        pm_large = QPixmap(str(master))
        if not pm_large.isNull():
            pm_small = QPixmap(str(small)) if small.is_file() else pm_large
            if pm_small.isNull():
                pm_small = pm_large
            for sz in (16, 32, 48, 64):
                icon.addPixmap(
                    pm_small.scaled(sz, sz, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
                )
            for sz in (128, 256):
                icon.addPixmap(
                    pm_large.scaled(sz, sz, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
                )
            return icon

    # Fallback: prozedurales Buch-Wappen in der aktuellen Design-Palette
    p = palette_for(mode, today)
    for size in (16, 32, 48, 64):
        img = QImage(size, size, QImage.Format.Format_ARGB32)
        img.fill(Qt.GlobalColor.transparent)
        painter = QPainter(img)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(0, 0, size, size)

        grad = QLinearGradient(rect.topLeft(), rect.bottomRight())
        grad.setColorAt(0.0, QColor(p["accent_hover"]))
        grad.setColorAt(0.6, QColor(p["accent"]))
        grad.setColorAt(1.0, QColor(p["accent_pressed"]))

        inset = size * 0.04
        radius = size * 0.22
        painter.setPen(QPen(QColor(p["bg_top"]), max(1.0, size * 0.04)))
        painter.setBrush(grad)
        painter.drawRoundedRect(rect.adjusted(inset, inset, -inset, -inset), radius, radius)

        cx = rect.center().x()
        cy = rect.center().y() + size * 0.03
        bw = size * 0.60
        bh = size * 0.44
        left_x, right_x = cx - bw / 2, cx + bw / 2
        top_y, bot_y = cy - bh / 2, cy + bh / 2
        arch = bh * 0.12

        path = QPainterPath()
        path.moveTo(cx, top_y + arch)
        path.quadTo(cx - bw * 0.25, top_y - arch * 0.4, left_x, top_y + arch * 0.4)
        path.lineTo(left_x, bot_y)
        path.quadTo(cx - bw * 0.25, bot_y - arch * 0.8, cx, bot_y + arch * 0.5)
        path.quadTo(cx + bw * 0.25, bot_y - arch * 0.8, right_x, bot_y)
        path.lineTo(right_x, top_y + arch * 0.4)
        path.quadTo(cx + bw * 0.25, top_y - arch * 0.4, cx, top_y + arch)

        painter.setPen(QPen(QColor(p["accent_pressed"]), max(1.0, size * 0.03)))
        painter.setBrush(QColor("#fffaf1"))
        painter.drawPath(path)

        painter.setPen(QPen(QColor(p["accent"]), max(1.0, size * 0.035)))
        painter.drawLine(QPointF(cx, top_y + arch), QPointF(cx, bot_y + arch * 0.4))
        painter.end()
        icon.addPixmap(QPixmap.fromImage(img))
    return icon


def apply_theme(qapp, mode: str = "seasonal", today: date | None = None) -> None:
    """Wendet das Stylesheet und das passende App-Icon auf die gesamte QApplication an."""
    qapp.setStyleSheet(stylesheet_for(mode, today))
    try:
        qapp.setWindowIcon(create_app_icon(mode, today))
    except Exception:
        pass
