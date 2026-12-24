"""深色主題（Fusion 樣式 + 調色盤 + 少量樣式表）。"""

from __future__ import annotations

import sys

from PySide6.QtGui import QColor, QFont, QPalette
from PySide6.QtWidgets import QApplication

from yt_media_tool.utils import paths

ACCENT = "#3d8bfd"  # 外框、勾選等
ACCENT_FILL = "#2a6fdb"  # 上面有白字的底色（按鈕、進度條）：比 ACCENT 深，文字對比才足夠（WCAG AA 4.5:1）
STATUS_COLORS = {
    "waiting": "#b0b6c0",
    "downloading": "#5aa9ff",
    "processing": "#f0b85a",
    "completed": "#5fd38d",
    "failed": "#ff6b6b",
    "cancelled": "#8a8f98",
}

STYLESHEET = f"""
QWidget {{ font-size: 10pt; }}
QGroupBox {{ border: 1px solid #3a3f47; border-radius: 6px; margin-top: 10px; padding-top: 6px; }}
QGroupBox::title {{ subcontrol-origin: margin; left: 10px; padding: 0 4px; color: #cfd6e0; }}
QPlainTextEdit, QLineEdit, QComboBox, QTextEdit {{
    background: #1e2127; border: 1px solid #3a3f47; border-radius: 4px; padding: 3px; }}
QPlainTextEdit:focus, QLineEdit:focus, QComboBox:focus {{ border-color: {ACCENT}; }}
QListWidget {{ background: #1e2127; border: 1px solid #3a3f47; border-radius: 4px; }}
QTabWidget::pane {{ border: 1px solid #3a3f47; border-radius: 6px; top: -1px; }}
QTabBar::tab {{ background: transparent; color: #b0b6c0; padding: 7px 16px; border: none;
    border-bottom: 2px solid transparent; }}
QTabBar::tab:hover {{ color: #e6e9ee; }}
QTabBar::tab:selected {{ color: white; border-bottom-color: {ACCENT}; }}
QTabBar::tab:focus {{ color: #9cc7ff; }}
QPushButton {{ background: #2f343c; border: 1px solid #454b55; border-radius: 4px; padding: 5px 12px; }}
QPushButton:hover {{ background: #3a404a; }}
QPushButton:pressed {{ background: #262a30; }}
QPushButton:focus {{ border-color: {ACCENT}; }}
QPushButton:disabled {{ color: #6b717b; background: #262a30; }}
QPushButton#primaryButton {{ background: {ACCENT_FILL}; border-color: {ACCENT_FILL}; color: white; font-weight: bold; }}
QPushButton#primaryButton:hover {{ background: #3379e6; }}
QPushButton#primaryButton:disabled {{ background: #262a30; border-color: #454b55; color: #6b717b; }}
QPushButton#primaryButton:focus {{ border-color: white; }}
QPushButton#dangerButton:hover {{ background: #6b2b2b; }}
QTableView {{ background: #1b1d22; alternate-background-color: #20232a; gridline-color: #2c3038;
    border: 1px solid #3a3f47; selection-background-color: #2d4a73; }}
QHeaderView::section {{ background: #272b32; color: #d5dbe3; border: none; border-right: 1px solid #353a42;
    padding: 4px; }}
QProgressBar {{ border: 1px solid #3a3f47; border-radius: 4px; background: #1e2127; text-align: center; color: white; }}
QProgressBar::chunk {{ background: {ACCENT_FILL}; border-radius: 3px; }}
QStatusBar {{ background: #1b1d22; }}
QLabel#hintLabel {{ color: #9aa3ae; }}
QLabel#warningLabel {{ color: #f0b85a; }}
QLabel#infoLabel {{ color: #cfe3ff; background: #1f3350; border: 1px solid #2d4a73; border-radius: 4px;
    padding: 4px 8px; }}
QTreeView {{ background: #1b1d22; border: 1px solid #3a3f47; }}
QTreeView::item {{ padding: 2px 0; }}
QCheckBox::indicator, QTreeView::indicator, QTableView::indicator {{ width: 14px; height: 14px;
    border: 1px solid #8a919c; border-radius: 3px; background: #2a2e35; }}
QCheckBox::indicator:hover, QTreeView::indicator:hover, QTableView::indicator:hover {{ border-color: {ACCENT}; }}
QCheckBox::indicator:checked, QTreeView::indicator:checked, QTableView::indicator:checked {{
    background: {ACCENT}; border-color: {ACCENT}; }}
QCheckBox:focus, QRadioButton:focus {{ color: #9cc7ff; }}
QRadioButton::indicator {{ width: 12px; height: 12px; border: 1px solid #8a919c; border-radius: 7px;
    background: #2a2e35; }}
QRadioButton::indicator:hover {{ border-color: {ACCENT}; }}
QRadioButton::indicator:checked {{ border-color: {ACCENT};
    background: qradialgradient(cx:0.5, cy:0.5, radius:0.5, fx:0.5, fy:0.5, stop:0 white, stop:0.42 white,
        stop:0.5 {ACCENT}, stop:1 {ACCENT}); }}
QTreeView::indicator:indeterminate {{ background: #2d4a73; border-color: {ACCENT}; }}
"""


def _image_rules() -> str:
    """需要圖檔的樣式；找不到圖檔時維持沒有圖示的樣式。

    - 勾選方塊加上打勾圖示（只靠顏色分辨不夠清楚）。
    - 下拉選單的箭頭：Fusion 樣式在深色主題下會在右側畫出黑色邊角，改用自己的箭頭。
    """
    rules = ""
    check = paths.bundle_dir() / "assets" / "check.png"
    if check.is_file():
        selectors = ", ".join(f"{view}::indicator:checked" for view in ("QCheckBox", "QTreeView", "QTableView"))
        rules += f'{selectors} {{ image: url("{check.as_posix()}"); }}\n'
    arrow = paths.bundle_dir() / "assets" / "arrow_down.png"
    if arrow.is_file():
        rules += ("QComboBox::drop-down { border: none; width: 22px; }\n"
                  f'QComboBox::down-arrow {{ image: url("{arrow.as_posix()}"); width: 10px; height: 10px; }}\n')
    return rules


def apply_dark_theme(app: QApplication) -> None:
    app.setStyle("Fusion")
    palette = QPalette()
    base, window, text = QColor("#1e2127"), QColor("#24272e"), QColor("#e6e9ee")
    palette.setColor(QPalette.ColorRole.Window, window)
    palette.setColor(QPalette.ColorRole.WindowText, text)
    palette.setColor(QPalette.ColorRole.Base, base)
    palette.setColor(QPalette.ColorRole.AlternateBase, QColor("#20232a"))
    palette.setColor(QPalette.ColorRole.ToolTipBase, QColor("#2f343c"))
    palette.setColor(QPalette.ColorRole.ToolTipText, text)
    palette.setColor(QPalette.ColorRole.Text, text)
    palette.setColor(QPalette.ColorRole.Button, QColor("#2f343c"))
    palette.setColor(QPalette.ColorRole.ButtonText, text)
    palette.setColor(QPalette.ColorRole.BrightText, QColor("#ff6b6b"))
    palette.setColor(QPalette.ColorRole.Highlight, QColor(ACCENT))
    palette.setColor(QPalette.ColorRole.HighlightedText, QColor("white"))
    palette.setColor(QPalette.ColorRole.Link, QColor("#7db4ff"))
    palette.setColor(QPalette.ColorRole.PlaceholderText, QColor("#8a919c"))
    for role in (QPalette.ColorRole.Text, QPalette.ColorRole.ButtonText, QPalette.ColorRole.WindowText):
        palette.setColor(QPalette.ColorGroup.Disabled, role, QColor("#6b717b"))
    app.setPalette(palette)
    if sys.platform.startswith("win"):
        app.setFont(QFont("Microsoft JhengHei UI", 10))
    app.setStyleSheet(STYLESHEET + _image_rules())
