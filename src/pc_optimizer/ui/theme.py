"""Temas claro e escuro inspirados no Windows 11, sem bibliotecas de terceiros."""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFontDatabase, QPalette
from PySide6.QtWidgets import QApplication


@dataclass(frozen=True, slots=True)
class Palette:
    name: str
    window: str
    sidebar: str
    surface: str
    surface_alt: str
    border: str
    text: str
    text_muted: str
    accent: str
    accent_text: str
    ok: str
    recommendation: str
    attention: str
    critical: str
    chart_grid: str


LIGHT = Palette(
    name="light",
    window="#f3f3f3",
    sidebar="#ebebeb",
    surface="#ffffff",
    surface_alt="#f9f9f9",
    border="#e0e0e0",
    text="#1b1b1b",
    text_muted="#5f5f5f",
    accent="#005fb8",
    accent_text="#ffffff",
    ok="#0f7b0f",
    recommendation="#005fb8",
    attention="#9d5d00",
    critical="#c42b1c",
    chart_grid="#e5e5e5",
)

DARK = Palette(
    name="dark",
    window="#202020",
    sidebar="#1c1c1c",
    surface="#2b2b2b",
    surface_alt="#323232",
    border="#3a3a3a",
    text="#f3f3f3",
    text_muted="#a8a8a8",
    accent="#60cdff",
    accent_text="#000000",
    ok="#6ccb5f",
    recommendation="#60cdff",
    attention="#fce100",
    critical="#ff99a4",
    chart_grid="#3a3a3a",
)

# Fontes de ícones do próprio Windows: Segoe Fluent Icons (Windows 11) e
# Segoe MDL2 Assets (Windows 10). Sem a fonte, os ícones ficam ocultos.
ICON_FONTS = ("Segoe Fluent Icons", "Segoe MDL2 Assets")


def icon_font_family() -> str | None:
    families = set(QFontDatabase.families())
    return next((f for f in ICON_FONTS if f in families), None)


def resolve_mode(mode: str, app: QApplication) -> Palette:
    """``mode`` é 'light', 'dark' ou 'system'."""
    if mode == "light":
        return LIGHT
    if mode == "dark":
        return DARK
    scheme = app.styleHints().colorScheme()
    return DARK if scheme == Qt.ColorScheme.Dark else LIGHT


def stylesheet(p: Palette) -> str:
    return f"""
    QWidget {{ color: {p.text}; font-family: "Segoe UI Variable Text", "Segoe UI", sans-serif;
               font-size: 10pt; }}
    QMainWindow, #Content {{ background: {p.window}; }}
    #Sidebar {{ background: {p.sidebar}; border-right: 1px solid {p.border}; }}
    #AppTitle {{ font-size: 13pt; font-weight: 600; padding: 4px 8px 12px 8px; }}
    #NavButton {{ text-align: left; padding: 8px 12px; border: none; border-radius: 6px;
                  background: transparent; }}
    #NavButton:hover {{ background: {p.surface_alt}; }}
    #NavButton:checked {{ background: {p.surface}; font-weight: 600; }}
    #NavIndicator {{ background: transparent; border-radius: 2px; }}
    #NavIndicator[active="true"] {{ background: {p.accent}; }}
    #PageTitle {{ font-size: 20pt; font-weight: 600; }}
    #SectionTitle {{ font-size: 12pt; font-weight: 600; }}
    #Card {{ background: {p.surface}; border: 1px solid {p.border}; border-radius: 8px; }}
    #CardTitle {{ color: {p.text_muted}; }}
    #CardValue {{ font-size: 18pt; font-weight: 600; }}
    #Muted {{ color: {p.text_muted}; }}
    #Pending {{ color: {p.text_muted}; font-style: italic; }}
    QProgressBar {{ background: {p.surface_alt}; border: none; border-radius: 3px;
                    max-height: 6px; min-height: 6px; text-align: center; }}
    QProgressBar::chunk {{ background: {p.accent}; border-radius: 3px; }}
    QProgressBar[level="attention"]::chunk {{ background: {p.attention}; }}
    QProgressBar[level="critical"]::chunk {{ background: {p.critical}; }}
    QPushButton {{ background: {p.surface}; border: 1px solid {p.border}; border-radius: 6px;
                   padding: 6px 14px; }}
    QPushButton:hover {{ background: {p.surface_alt}; }}
    QPushButton#Primary {{ background: {p.accent}; color: {p.accent_text}; border: none; }}
    QPushButton:disabled, QPushButton#Primary:disabled {{ background: {p.surface_alt};
                   color: {p.text_muted}; border: 1px solid {p.border}; }}
    QComboBox {{ background: {p.surface}; border: 1px solid {p.border}; border-radius: 6px;
                 padding: 4px 8px; min-width: 160px; }}
    QScrollArea, QScrollArea > QWidget > QWidget {{ background: transparent; border: none; }}
    QTreeWidget, QTableView {{ background: {p.surface}; border: 1px solid {p.border};
                   border-radius: 8px; alternate-background-color: {p.surface_alt}; }}
    QTreeWidget::item, QTableView::item {{ padding: 6px 4px; }}
    QTreeWidget::item:selected, QTableView::item:selected {{ background: {p.border};
                   color: {p.text}; }}
    QHeaderView::section {{ background: {p.surface}; color: {p.text_muted}; border: none;
                   border-bottom: 1px solid {p.border}; padding: 6px 4px; }}
    QCheckBox::indicator {{ width: 16px; height: 16px; }}
    QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
    QScrollBar::handle:vertical {{ background: {p.border}; border-radius: 4px; min-height: 32px; }}
    QScrollBar::handle:vertical:hover {{ background: {p.text_muted}; }}
    QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{
        background: none; height: 0; }}
    QToolTip {{ background: {p.surface}; color: {p.text}; border: 1px solid {p.border}; }}
    """


def status_color(p: Palette, status_name: str) -> str:
    return {
        "OK": p.ok,
        "RECOMMENDATION": p.recommendation,
        "ATTENTION": p.attention,
        "CRITICAL": p.critical,
    }.get(status_name, p.text_muted)


def apply_theme(app: QApplication, mode: str) -> Palette:
    palette = resolve_mode(mode, app)
    app.setStyle("Fusion")
    qp = QPalette()
    qp.setColor(QPalette.ColorRole.Window, QColor(palette.window))
    qp.setColor(QPalette.ColorRole.Base, QColor(palette.surface))
    qp.setColor(QPalette.ColorRole.AlternateBase, QColor(palette.surface_alt))
    qp.setColor(QPalette.ColorRole.Text, QColor(palette.text))
    qp.setColor(QPalette.ColorRole.WindowText, QColor(palette.text))
    qp.setColor(QPalette.ColorRole.Button, QColor(palette.surface))
    qp.setColor(QPalette.ColorRole.ButtonText, QColor(palette.text))
    qp.setColor(QPalette.ColorRole.Highlight, QColor(palette.accent))
    qp.setColor(QPalette.ColorRole.HighlightedText, QColor(palette.accent_text))
    qp.setColor(QPalette.ColorRole.PlaceholderText, QColor(palette.text_muted))
    app.setPalette(qp)
    app.setStyleSheet(stylesheet(palette))
    return palette
