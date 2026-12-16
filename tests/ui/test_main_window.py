"""Testes da interface com pytest-qt (sem abrir janela visível)."""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path

import pytest
from PySide6.QtWidgets import QAbstractButton, QPushButton
from pytestqt.qtbot import QtBot

from pc_optimizer.app import Application, build
from pc_optimizer.services.monitor import Sampler
from pc_optimizer.ui.navigation import NAV_ENTRIES
from pc_optimizer.ui.pages.placeholder import PlaceholderPage


@pytest.fixture
def app(qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Application]:
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    application = build([], start_monitor=False)
    qtbot.addWidget(application.window)
    yield application
    application.shutdown()


def test_sidebar_has_the_nine_sections_in_order(app: Application) -> None:
    labels = [app.window.nav[e.key].button.text() for e in NAV_ENTRIES]
    assert labels == [
        "Início",
        "Limpeza",
        "Inicialização",
        "Processos",
        "Diagnóstico",
        "Discos",
        "Privacidade",
        "Ferramentas",
        "Configurações",
    ]


def test_navigation_switches_pages(app: Application) -> None:
    for entry in NAV_ENTRIES:
        app.window.navigate(entry.key)
        assert app.window.current_key == entry.key
        assert app.window.stack.currentWidget() is app.window.pages[entry.key]


def test_unfinished_modules_are_labelled_and_have_no_buttons(app: Application) -> None:
    for entry in NAV_ENTRIES:
        page = app.window.pages[entry.key]
        if entry.delivery is None:
            assert not isinstance(page, PlaceholderPage)
            continue
        assert isinstance(page, PlaceholderPage)
        assert f"Entrega {entry.delivery}" in page.message.text()
        assert page.findChildren(QAbstractButton) == []


def test_dashboard_shows_real_snapshot(app: Application) -> None:
    sampler = Sampler()
    sampler.sample()
    snap = sampler.sample()
    app.window.on_snapshot(snap)
    dash = app.window.dashboard
    assert dash.processes.value.text() == str(snap.process_count)
    assert dash.memory.value.text().endswith("%")
    assert dash.overall_status is not None
    assert "Saúde do computador" in dash.health.headline.text()


def test_health_criteria_toggle(app: Application, qtbot: QtBot) -> None:
    banner = app.window.dashboard.health
    app.window.show()
    assert not banner.details.isVisible()
    banner.toggle.click()
    assert banner.details.isVisible()


def test_theme_setting_is_saved_and_applied(app: Application, tmp_path: Path) -> None:
    page = app.window.settings_page
    page.theme.setCurrentIndex(page.theme.findData("dark"))
    saved = json.loads((tmp_path / "PCOptimizer" / "settings.json").read_text(encoding="utf-8"))
    assert saved["theme"] == "dark"
    assert "#202020" in app.qt.styleSheet()
    page.theme.setCurrentIndex(page.theme.findData("light"))
    assert "#f3f3f3" in app.qt.styleSheet()


def test_monitor_service_emits(app: Application, qtbot: QtBot) -> None:
    with qtbot.waitSignal(app.monitor.snapshot, timeout=5000):
        app.monitor.start()
    assert app.monitor.latest is not None


def test_every_button_does_something(app: Application) -> None:
    """Nenhum botão fictício: todo botão visível está ligado a uma ação."""
    for button in app.window.findChildren(QPushButton):
        connected = button.receivers("2clicked(bool)") + button.receivers("2toggled(bool)")
        assert connected > 0 or button.isCheckable(), button.text()
