"""Monta as dependências do app e abre a janela principal."""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from pc_optimizer import APP_NAME, __version__
from pc_optimizer.core.settings import Settings, app_data_dir
from pc_optimizer.services.monitor import MonitorService, SystemSnapshot
from pc_optimizer.ui.main_window import MainWindow
from pc_optimizer.ui.theme import apply_theme


@dataclass
class Application:
    qt: QApplication
    window: MainWindow
    monitor: MonitorService
    settings: Settings

    def set_theme(self, mode: str) -> None:
        palette = apply_theme(self.qt, mode)
        self.window.apply_palette(palette)

    def shutdown(self) -> None:
        self.monitor.stop()


def build(argv: list[str] | None = None, start_monitor: bool = True) -> Application:
    qt = QApplication.instance()
    if not isinstance(qt, QApplication):
        QApplication.setHighDpiScaleFactorRoundingPolicy(
            Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
        )
        qt = QApplication(argv if argv is not None else sys.argv)
    qt.setApplicationName(APP_NAME)
    qt.setApplicationVersion(__version__)

    data_dir = app_data_dir()
    settings_path = data_dir / "settings.json"
    settings = Settings.load(settings_path)

    window = MainWindow(settings, settings_path, data_dir)
    system_drive = (
        (os.environ.get("SYSTEMDRIVE") or "C:") + "\\" if sys.platform == "win32" else "/"
    )
    monitor = MonitorService(settings.monitor_interval_ms, system_drive)
    app = Application(qt, window, monitor, settings)

    def on_snapshot(snap: SystemSnapshot) -> None:
        window.on_snapshot(snap)

    monitor.snapshot.connect(on_snapshot)
    window.settings_page.theme_changed.connect(app.set_theme)
    window.settings_page.interval_changed.connect(monitor.set_interval)
    qt.styleHints().colorSchemeChanged.connect(
        lambda _scheme: app.set_theme(settings.theme) if settings.theme == "system" else None
    )
    qt.aboutToQuit.connect(app.shutdown)
    app.set_theme(settings.theme)
    if start_monitor:
        monitor.start()
    return app


def run() -> int:
    app = build()
    app.window.show()
    return app.qt.exec()
