"""Testes contra o Windows real. Rodam no runner Windows do CI, sem administrador."""

from __future__ import annotations

from pathlib import Path

import pytest

from pc_optimizer.core.protection import ProtectionPolicy
from pc_optimizer.winsys import known_folders
from pc_optimizer.winsys.fileops import WindowsFileOps

pytestmark = pytest.mark.windows


def test_known_folders_detected() -> None:
    folders = known_folders.detect()
    assert folders.profile.is_dir()
    assert folders.windows.is_dir()
    assert (folders.windows / "System32").is_dir()
    assert folders.temp.is_dir()
    assert folders.program_files


def test_real_policy_protects_real_system_files() -> None:
    folders = known_folders.detect()
    policy = ProtectionPolicy.from_known_folders(folders)
    assert policy.path_violation(folders.windows / "System32" / "kernel32.dll") is not None
    assert policy.path_violation(folders.documents / "x.tmp") is not None
    assert policy.path_violation(folders.temp / "x.tmp") is None


def test_recycle_moves_file_out(tmp_path: Path) -> None:
    target = tmp_path / "pc-optimizer-teste.tmp"
    target.write_text("teste", encoding="utf-8")
    WindowsFileOps().recycle(target)
    assert not target.exists()


# --- Entrega 3: Registro, inicialização e processos -----------------------------------


TEST_KEY = r"Software\PCOptimizerTests"


def test_registry_roundtrip_in_private_test_key() -> None:
    import winreg

    from pc_optimizer.winsys.registry import Hive, WindowsRegistry

    reg = WindowsRegistry()
    try:
        reg.set_binary(Hive.HKCU, TEST_KEY, "valor", b"\x03\x00\x00\x00")
        value = reg.get(Hive.HKCU, TEST_KEY, "valor")
        assert value is not None
        assert value.data == b"\x03\x00\x00\x00"
        assert [v.name for v in reg.values(Hive.HKCU, TEST_KEY)] == ["valor"]
        reg.delete_value(Hive.HKCU, TEST_KEY, "valor")
        assert reg.get(Hive.HKCU, TEST_KEY, "valor") is None
    finally:
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, TEST_KEY)


def test_real_startup_scan_is_read_only_and_does_not_fail(tmp_path: Path) -> None:
    from pc_optimizer.core.audit import AuditLog
    from pc_optimizer.modules.startup.manager import StartupFolders, StartupManager
    from pc_optimizer.winsys.file_info import file_details, resolve_shortcut
    from pc_optimizer.winsys.registry import WindowsRegistry
    from pc_optimizer.winsys.scheduled_tasks import startup_tasks

    audit = AuditLog(tmp_path / "audit")
    try:
        manager = StartupManager(
            WindowsRegistry(),
            StartupFolders.detect(),
            audit,
            tmp_path / "backup.json",
            tasks=startup_tasks,
            details=file_details,
            shortcut=resolve_shortcut,
        )
        entries = manager.scan()
        assert isinstance(entries, list)
        assert audit.events() == []
        assert not (tmp_path / "backup.json").exists()
    finally:
        audit.close()


def test_file_details_reads_version_resource() -> None:
    import os

    from pc_optimizer.winsys.file_info import file_details

    notepad = Path(os.environ["WINDIR"]) / "System32" / "notepad.exe"
    details = file_details(notepad)
    assert details.company is not None
    assert "Microsoft" in details.company


def test_real_process_snapshot_marks_self_and_system(tmp_path: Path) -> None:
    import os

    from pc_optimizer.core.audit import AuditLog
    from pc_optimizer.core.protection import ProcessProtection
    from pc_optimizer.modules.processes.manager import ProcessManager
    from pc_optimizer.winsys.process_info import is_process_critical

    audit = AuditLog(tmp_path / "audit")
    try:
        rows = ProcessManager(audit, critical_check=is_process_critical).snapshot()
        by_pid = {r.pid: r for r in rows}
        assert by_pid[os.getpid()].protection is ProcessProtection.SELF
        assert by_pid[4].protection is ProcessProtection.CRITICAL
        assert not is_process_critical(os.getpid())
    finally:
        audit.close()


# --- Entrega 4: Discos e Diagnóstico ----------------------------------------------------


def test_real_storage_read_finds_system_drive() -> None:
    import os

    from pc_optimizer.modules.disks.info import StorageReader
    from pc_optimizer.winsys import wmi
    from pc_optimizer.winsys.registry import WindowsRegistry

    snap = StorageReader(wmi.query, WindowsRegistry()).read()
    assert snap.disks
    letters = [v.letter for v in snap.volumes]
    assert os.environ["SYSTEMDRIVE"].upper() in letters


def test_real_diagnostics_run_without_errors() -> None:
    from pc_optimizer.modules.diagnostics.checks import DiagnosticsService, DiagnosticsSources
    from pc_optimizer.modules.disks.info import StorageReader
    from pc_optimizer.winsys import wmi
    from pc_optimizer.winsys.event_log import count_events
    from pc_optimizer.winsys.registry import WindowsRegistry
    from pc_optimizer.winsys.services import service_state
    from pc_optimizer.winsys.windows_update import last_successful_install

    registry = WindowsRegistry()
    service = DiagnosticsService(
        DiagnosticsSources(
            registry=registry,
            last_update=last_successful_install,
            service=service_state,
            antivirus=lambda: wmi.query(wmi.SECURITY_CENTER_NS,
                                        "SELECT displayName, productState FROM AntiVirusProduct"),
            events=count_events,
            storage=StorageReader(wmi.query, registry).read,
        )
    )  # fmt: skip
    findings = {f.key: f for f in service.run()}
    for key in ("reboot", "services", "bugcheck", "disk_errors"):
        assert findings[key].status is not None, findings[key]
    assert service_state("EventLog") is not None


# --- Entrega 5: Ferramentas -------------------------------------------------------------


def test_real_power_plans_listed() -> None:
    from pc_optimizer.modules.tools.power import PowerPlans
    from pc_optimizer.modules.tools.system import powercfg

    plans = PowerPlans(powercfg).list()
    assert plans
    assert sum(p.active for p in plans) == 1


def test_gpu_reading_does_not_fail_without_nvidia() -> None:
    from pc_optimizer.modules.tools.gpu import read_gpu_temperatures

    result = read_gpu_temperatures()
    assert result is None or isinstance(result, list)
