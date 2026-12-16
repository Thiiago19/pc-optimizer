"""Ícones do menu: a fonte de ícones não pode ser trocada pela fonte geral do tema."""

from __future__ import annotations

from pathlib import Path

import pytest
from PySide6.QtGui import QFontDatabase
from PySide6.QtWidgets import QApplication
from pytestqt.qtbot import QtBot

from pc_optimizer.core.settings import Settings
from pc_optimizer.ui import main_window
from pc_optimizer.ui.theme import DARK, stylesheet


def test_nav_icons_keep_icon_font_under_app_stylesheet(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    families = QFontDatabase.families()
    if not families:
        pytest.skip("nenhuma fonte instalada")
    # Qualquer fonte diferente da do tema faz o papel da Segoe Fluent Icons.
    icon_family = next(f for f in families if "Segoe UI" not in f)
    monkeypatch.setattr(main_window, "icon_font_family", lambda: icon_family)
    app = QApplication.instance()
    assert isinstance(app, QApplication)
    previous = app.styleSheet()
    app.setStyleSheet(stylesheet(DARK))
    try:
        window = main_window.MainWindow(Settings(), tmp_path / "s.json", tmp_path, {})
        qtbot.addWidget(window)
        for nav in window.nav.values():
            assert nav.icon is not None
            nav.icon.ensurePolished()
            assert nav.icon.font().family() == icon_family
    finally:
        app.setStyleSheet(previous)
