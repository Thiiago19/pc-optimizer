"""Monta as dependências do app e abre a janela principal."""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QWidget

from pc_optimizer import APP_NAME, __version__
from pc_optimizer.core.audit import AuditLog
from pc_optimizer.core.elevation import ElevatedRunner
from pc_optimizer.core.protection import ProtectionPolicy
from pc_optimizer.core.settings import Settings, app_data_dir
from pc_optimizer.modules.cleaner.categories import (
    Category,
    cleaner_categories,
    privacy_categories,
    safe,
)
from pc_optimizer.modules.cleaner.engine import CleanupEngine
from pc_optimizer.modules.diagnostics.checks import DiagnosticsService, DiagnosticsSources
from pc_optimizer.modules.disks.info import StorageReader
from pc_optimizer.modules.history.service import HistoryService
from pc_optimizer.modules.privacy.browsers import detect_profiles, running_process_names
from pc_optimizer.modules.processes.manager import ProcessManager
from pc_optimizer.modules.startup.manager import StartupFolders, StartupManager
from pc_optimizer.modules.tools.gpu import GpuTemperature
from pc_optimizer.modules.tools.power import PowerPlans
from pc_optimizer.modules.tools.shortcuts import open_tool
from pc_optimizer.modules.tools.system import flush_dns, powercfg
from pc_optimizer.services.monitor import MonitorService, SystemSnapshot
from pc_optimizer.ui.app_icon import app_icon
from pc_optimizer.ui.main_window import MainWindow
from pc_optimizer.ui.pages.cleanup import CleanupDeps, CleanupPage
from pc_optimizer.ui.pages.diagnostics import DiagnosticsPage
from pc_optimizer.ui.pages.disks import DisksPage
from pc_optimizer.ui.pages.history import HistoryCard
from pc_optimizer.ui.pages.processes import ProcessesPage
from pc_optimizer.ui.pages.startup import StartupPage
from pc_optimizer.ui.pages.tools import ToolsPage
from pc_optimizer.ui.temperature import GpuTemperatureFeed
from pc_optimizer.ui.theme import apply_theme
from pc_optimizer.winsys import known_folders, wmi
from pc_optimizer.winsys.event_log import count_events
from pc_optimizer.winsys.file_info import file_details, resolve_shortcut
from pc_optimizer.winsys.fileops import WindowsFileOps
from pc_optimizer.winsys.process_info import is_process_critical, reveal_in_explorer
from pc_optimizer.winsys.recycle_bin import WindowsRecycleBin
from pc_optimizer.winsys.registry import WindowsRegistry
from pc_optimizer.winsys.scheduled_tasks import startup_tasks
from pc_optimizer.winsys.services import service_state
from pc_optimizer.winsys.windows_update import last_successful_install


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


def build_module_pages(data_dir: Path) -> dict[str, QWidget]:
    """Páginas dos módulos funcionais, com as dependências reais do Windows."""
    folders = known_folders.detect()
    policy = ProtectionPolicy.from_known_folders(folders)
    audit = AuditLog(data_dir / "audit")
    engine = CleanupEngine(
        policy, WindowsFileOps(), WindowsRecycleBin(), audit, running_process_names
    )
    deps = CleanupDeps(engine, data_dir / "reports")
    registry = WindowsRegistry()
    storage = StorageReader(wmi.query, registry)
    runner = ElevatedRunner(data_dir / "helper", audit)
    startup = StartupManager(
        registry,
        StartupFolders.detect(),
        audit,
        data_dir / "backups" / "startup.json",
        tasks=startup_tasks,
        details=file_details,
        shortcut=resolve_shortcut,
    )
    power = PowerPlans(powercfg, audit)
    diagnostics = DiagnosticsService(
        DiagnosticsSources(
            registry=registry,
            last_update=last_successful_install,
            service=service_state,
            antivirus=lambda: wmi.query(
                wmi.SECURITY_CENTER_NS, "SELECT displayName, productState FROM AntiVirusProduct"
            ),
            events=count_events,
            storage=storage.read,
        )
    )

    def cleaner() -> list[Category]:
        return safe(policy, cleaner_categories(folders, detect_profiles(folders.local_appdata)))

    def privacy() -> list[Category]:
        return safe(policy, privacy_categories(folders, detect_profiles(folders.local_appdata)))

    return {
        "cleaner": CleanupPage(
            "Limpeza",
            "Encontra arquivos temporários e caches que o Windows e os programas recriam "
            "quando precisam. A análise só lê o disco; nada é removido sem sua confirmação.",
            deps,
            cleaner,
            "limpeza",
        ),
        "privacy": CleanupPage(
            "Privacidade",
            "Remove histórico e cache de navegadores e arquivos temporários. Feche os "
            "navegadores antes de analisar.",
            deps,
            privacy,
            "privacidade",
            notes=(
                "Cookies, senhas salvas e sessões abertas nunca são removidos por esta versão.",
                "Programas que abrem sozinhos ao entrar no Windows ficam no módulo Inicialização.",
            ),
        ),
        "startup": StartupPage(startup, reveal=reveal_in_explorer),
        "processes": ProcessesPage(
            ProcessManager(audit, critical_check=is_process_critical),
            reveal=reveal_in_explorer,
        ),
        "diagnostics": DiagnosticsPage(diagnostics, runner),
        "disk": DisksPage(storage.read, runner),
        "tools": ToolsPage(runner, power, flush_dns, open_tool, audit),
        "history": HistoryCard(HistoryService(audit, startup, power)),
    }


def build(
    argv: list[str] | None = None, start_monitor: bool = True, data_dir: Path | None = None
) -> Application:
    qt = QApplication.instance()
    if not isinstance(qt, QApplication):
        QApplication.setHighDpiScaleFactorRoundingPolicy(
            Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
        )
        qt = QApplication(argv if argv is not None else sys.argv)
    qt.setApplicationName(APP_NAME)
    qt.setApplicationVersion(__version__)
    qt.setWindowIcon(app_icon())

    if data_dir is None:
        data_dir = app_data_dir()
    settings_path = data_dir / "settings.json"
    settings = Settings.load(settings_path)

    pages = build_module_pages(data_dir)
    history = pages.pop("history")
    window = MainWindow(settings, settings_path, data_dir, pages)
    window.settings_page.add_section(history)
    system_drive = (
        (os.environ.get("SYSTEMDRIVE") or "C:") + "\\" if sys.platform == "win32" else "/"
    )
    monitor = MonitorService(settings.monitor_interval_ms, system_drive)
    app = Application(qt, window, monitor, settings)

    def on_snapshot(snap: SystemSnapshot) -> None:
        window.on_snapshot(snap)

    monitor.snapshot.connect(on_snapshot)
    startup_page = window.pages.get("startup")
    if isinstance(startup_page, StartupPage):
        # A contagem do Início vem do módulo Inicialização (leitura em segundo plano).
        startup_page.count_changed.connect(window.dashboard.set_startup_count)
        startup_page.refresh()
    window.settings_page.theme_changed.connect(app.set_theme)
    window.settings_page.interval_changed.connect(monitor.set_interval)
    qt.styleHints().colorSchemeChanged.connect(
        lambda _scheme: app.set_theme(settings.theme) if settings.theme == "system" else None
    )
    gpu = GpuTemperatureFeed(parent=window)

    def on_gpu(readings: list[GpuTemperature] | None, error: str) -> None:
        window.dashboard.set_gpu_temperature(readings, enabled=gpu.active, error=error)

    def set_gpu(enabled: bool) -> None:
        gpu.set_enabled(enabled)
        if not enabled:
            window.dashboard.set_gpu_temperature(None, enabled=False)

    gpu.reading.connect(on_gpu)
    window.settings_page.gpu_temperature_changed.connect(set_gpu)
    if settings.gpu_temperature and start_monitor:
        set_gpu(True)
    qt.aboutToQuit.connect(app.shutdown)
    app.set_theme(settings.theme)
    if start_monitor:
        monitor.start()
    return app


def run() -> int:
    app = build()
    app.window.show()
    return app.qt.exec()
