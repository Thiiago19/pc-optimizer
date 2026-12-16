"""Ambiente falso para os testes de Inicialização e Processos."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path, PureWindowsPath
from types import SimpleNamespace
from typing import Any

import psutil

from pc_optimizer.core.audit import AuditLog
from pc_optimizer.modules.processes.manager import ProcessManager
from pc_optimizer.modules.startup.manager import (
    APPROVED_BASE,
    DISABLED_VALUE_PREFIX,
    RUN_KEY,
    RUNONCE_KEY,
    StartupFolders,
    StartupManager,
)
from pc_optimizer.winsys.file_info import FileDetails
from pc_optimizer.winsys.registry import Hive, MemoryRegistry, View
from pc_optimizer.winsys.scheduled_tasks import ScheduledTask


class SpyRegistry(MemoryRegistry):
    """Registra cada escrita para provar o que foi (e o que não foi) alterado."""

    def __init__(self) -> None:
        super().__init__()
        self.writes: list[tuple[Hive, str, str]] = []
        self.deletes: list[tuple[Hive, str, str]] = []

    def set_binary(self, hive: Hive, key: str, name: str, data: bytes) -> None:
        self.writes.append((hive, key, name))
        super().set_binary(hive, key, name, data)

    def delete_value(self, hive: Hive, key: str, name: str) -> None:
        self.deletes.append((hive, key, name))
        super().delete_value(hive, key, name)


@dataclass
class StartupEnv:
    registry: SpyRegistry
    folders: StartupFolders
    audit: AuditLog
    backup: Path
    manager: StartupManager
    tasks: list[ScheduledTask] = field(default_factory=list)

    def snapshot(self) -> dict[Any, Any]:
        return {k: dict(v) for k, v in self.registry.data.items()}


def make_startup_env(tmp_path: Path) -> StartupEnv:
    reg = SpyRegistry()
    reg.put(Hive.HKCU, RUN_KEY, "OneDrive", '"C:\\Users\\t\\OneDrive.exe" /background')
    reg.put(Hive.HKCU, RUN_KEY, "Discord", "C:\\Users\\t\\Discord\\Update.exe --processStart")
    reg.put(Hive.HKLM, RUN_KEY, "SecurityHealth", "%windir%\\system32\\SecurityHealthSystray.exe")
    reg.put(Hive.HKLM, RUN_KEY, "RtkAudio", '"C:\\Program Files\\Realtek\\RtkAudUService64.exe"')
    reg.put(Hive.HKLM, RUN_KEY, "Steam32", "C:\\Program Files (x86)\\Steam\\steam.exe -silent",
            view=View.WOW64)  # fmt: skip
    reg.put(Hive.HKCU, RUNONCE_KEY, "Setup", "C:\\tmp\\setup.exe /finish")
    # Discord já desativado pelo Gerenciador de Tarefas.
    reg.put(Hive.HKCU, f"{APPROVED_BASE}\\Run", "Discord", DISABLED_VALUE_PREFIX + bytes(8), 3)

    folders = StartupFolders(tmp_path / "user_startup", tmp_path / "common_startup")
    folders.user.mkdir()
    folders.common.mkdir()
    (folders.user / "Spotify.lnk").write_bytes(b"lnk")
    (folders.user / "desktop.ini").write_text("x")
    (folders.common / "Backup.lnk").write_bytes(b"lnk")

    tasks = [
        ScheduledTask("Updater", "\\Vendor\\Updater", True, "C:\\v\\upd.exe /logon", "logon", None)
    ]
    audit = AuditLog(tmp_path / "audit")
    backup = tmp_path / "backups" / "startup.json"
    manager = StartupManager(
        reg,
        folders,
        audit,
        backup,
        tasks=lambda: list(tasks),
        details=lambda p: FileDetails(
            "Fabricante " + PureWindowsPath(str(p)).stem, "Descrição", "1.0"
        ),
        shortcut=lambda p: (Path(f"C:\\Apps\\{p.stem}.exe"), "--min"),
    )
    return StartupEnv(reg, folders, audit, backup, manager, tasks)


# --- Processos ---------------------------------------------------------------------------


class FakeProc:
    def __init__(self, pid: int, name: str, created: float = 100.0, cpu: float = 0.0,
                 rss: int = 1000, exe: str | None = None) -> None:  # fmt: skip
        self.pid = pid
        self._name = name
        self._created = created
        self._cpu = cpu
        self.terminated = 0
        self.wait_raises: BaseException | None = None
        self.terminate_raises: BaseException | None = None
        self.info = {
            "pid": pid,
            "name": name,
            "exe": exe,
            "username": "PC\\thiago",
            "memory_info": SimpleNamespace(rss=rss),
            "num_threads": 4,
            "create_time": created,
            "status": "running",
        }

    def cpu_percent(self, _interval: float | None = None) -> float:
        return self._cpu

    def name(self) -> str:
        return self._name

    def create_time(self) -> float:
        return self._created

    def terminate(self) -> None:
        if self.terminate_raises:
            raise self.terminate_raises
        self.terminated += 1

    def wait(self, timeout: float | None = None) -> int | None:
        if self.wait_raises:
            raise self.wait_raises
        return 0


@dataclass
class ProcEnv:
    procs: dict[int, FakeProc]
    critical_pids: set[int]
    audit: AuditLog
    manager: ProcessManager

    def factory(self, pid: int) -> FakeProc:
        if pid not in self.procs:
            raise psutil.NoSuchProcess(pid)
        return self.procs[pid]


OWN_PID = 9999


def make_proc_env(tmp_path: Path) -> ProcEnv:
    procs = {
        p.pid: p
        for p in (
            FakeProc(0, "System Idle Process"),
            FakeProc(4, "System"),
            FakeProc(600, "csrss.exe"),
            FakeProc(700, "lsass.exe"),
            FakeProc(800, "svchost.exe"),
            FakeProc(900, "MsMpEng.exe"),
            FakeProc(1000, "explorer.exe"),
            FakeProc(1100, "weird_critical.exe"),
            FakeProc(2000, "chrome.exe", cpu=320.0, rss=4 * 1024**3, exe="C:\\Chrome\\chrome.exe"),
            FakeProc(2100, "notepad.exe", exe="C:\\Windows\\notepad.exe"),
            FakeProc(OWN_PID, "python.exe"),
        )
    }
    critical = {1100}
    audit = AuditLog(tmp_path / "paudit")
    env = ProcEnv(procs, critical, audit, None)  # type: ignore[arg-type]
    env.manager = ProcessManager(
        audit,
        own_pid=OWN_PID,
        critical_check=lambda pid: pid in env.critical_pids,
        process_iter=lambda _attrs: list(env.procs.values()),
        process_factory=env.factory,
        total_memory=16 * 1024**3,
        cpu_count=8,
    )
    return env
