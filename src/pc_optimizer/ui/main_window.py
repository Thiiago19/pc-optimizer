"""Janela principal: menu lateral + área de páginas."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QEasingCurve, QPropertyAnimation, Qt
from PySide6.QtWidgets import (
    QButtonGroup,
    QFrame,
    QGraphicsOpacityEffect,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from pc_optimizer import APP_NAME
from pc_optimizer.core.settings import Settings
from pc_optimizer.services.monitor import SystemSnapshot
from pc_optimizer.ui.navigation import NAV_ENTRIES, NavEntry
from pc_optimizer.ui.pages.dashboard import DashboardPage
from pc_optimizer.ui.pages.placeholder import PlaceholderPage
from pc_optimizer.ui.pages.settings import SettingsPage
from pc_optimizer.ui.theme import Palette, icon_font_family
from pc_optimizer.ui.widgets import named, repolish


class NavButton(QWidget):
    """Botão do menu com indicador de seleção à esquerda, como no Windows 11."""

    def __init__(self, entry: NavEntry, icon_family: str | None) -> None:
        super().__init__()
        self.entry = entry
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(4)
        self.indicator = named(QFrame(), "NavIndicator")
        self.indicator.setFixedSize(3, 16)
        self.button = named(QPushButton(entry.label), "NavButton")
        self.button.setCheckable(True)
        self.button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.button.setAccessibleName(entry.label)
        self.icon: QLabel | None = None
        if icon_family:
            icon = named(QLabel(entry.glyph), "NavIcon")
            # A fonte vai na folha de estilo do próprio rótulo: a regra geral do tema
            # (QWidget { font-family: Segoe UI }) passaria por cima de setFont() e o
            # ícone apareceria como um quadrado.
            icon.setStyleSheet(f'font-family: "{icon_family}"; font-size: 12pt;')
            icon.setFixedWidth(22)
            icon.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            row.addWidget(self.indicator)
            row.addWidget(icon)
            self.icon = icon
        else:
            row.addWidget(self.indicator)
        row.addWidget(self.button, 1)
        self.button.toggled.connect(self._on_toggled)

    def _on_toggled(self, checked: bool) -> None:
        self.indicator.setProperty("active", "true" if checked else "false")
        repolish(self.indicator)


class MainWindow(QMainWindow):
    def __init__(
        self,
        settings: Settings,
        settings_path: Path,
        data_dir: Path,
        extra_pages: dict[str, QWidget] | None = None,
    ) -> None:
        super().__init__()
        self.setWindowTitle(APP_NAME)
        self.setMinimumSize(960, 640)
        self.resize(1200, 780)

        root = QWidget()
        layout = QHBoxLayout(root)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self.setCentralWidget(root)

        sidebar = named(QFrame(), "Sidebar")
        sidebar.setFixedWidth(232)
        side = QVBoxLayout(sidebar)
        side.setContentsMargins(8, 16, 8, 16)
        side.setSpacing(2)
        side.addWidget(named(QLabel(APP_NAME), "AppTitle"))

        self.stack = named(QStackedWidget(), "Content")
        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        self.nav: dict[str, NavButton] = {}
        self.pages: dict[str, QWidget] = {}

        self.dashboard = DashboardPage()
        self.settings_page = SettingsPage(settings, settings_path, data_dir)
        icon_family = icon_font_family()
        for index, entry in enumerate(NAV_ENTRIES):
            page: QWidget
            if entry.key == "home":
                page = self.dashboard
            elif entry.key == "settings":
                page = self.settings_page
            elif extra_pages and entry.key in extra_pages:
                page = extra_pages[entry.key]
            else:
                page = PlaceholderPage(entry.label, entry.delivery or 0)
            self.stack.addWidget(page)
            self.pages[entry.key] = page
            button = NavButton(entry, icon_family)
            self.group.addButton(button.button, index)
            self.nav[entry.key] = button
            if entry.key == "settings":
                side.addStretch(1)
            side.addWidget(button)

        self.group.idToggled.connect(self._on_nav)
        layout.addWidget(sidebar)
        layout.addWidget(self.stack, 1)
        self._fade: QPropertyAnimation | None = None
        self.nav["home"].button.setChecked(True)

    def navigate(self, key: str) -> None:
        self.nav[key].button.setChecked(True)

    @property
    def current_key(self) -> str:
        return NAV_ENTRIES[self.stack.currentIndex()].key

    def _on_nav(self, index: int, checked: bool) -> None:
        if not checked:
            return
        self.stack.setCurrentIndex(index)
        current = self.stack.currentWidget()
        if current is not None:
            self._animate(current)

    def _animate(self, widget: QWidget) -> None:
        """Transição discreta de 150 ms ao trocar de página."""
        effect = QGraphicsOpacityEffect(widget)
        widget.setGraphicsEffect(effect)
        anim = QPropertyAnimation(effect, b"opacity", self)
        anim.setDuration(150)
        anim.setStartValue(0.0)
        anim.setEndValue(1.0)
        anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        anim.finished.connect(lambda: widget.setGraphicsEffect(None))  # type: ignore[arg-type]
        anim.start()
        self._fade = anim

    def apply_palette(self, palette: Palette) -> None:
        self.dashboard.set_palette(palette)

    def on_snapshot(self, snap: SystemSnapshot) -> None:
        self.dashboard.update_snapshot(snap)
