"""Segurança da Entrega 5: listas fechadas, nada ligado sozinho, nada irreversível."""

from __future__ import annotations

from pathlib import Path

import pytest

from pc_optimizer.core.elevation import SPECS, Operation, build_command
from pc_optimizer.core.settings import Settings
from pc_optimizer.modules.tools.shortcuts import WINDOWS_TOOLS, open_tool

pytestmark = pytest.mark.safety


def test_temperature_is_off_by_default(tmp_path: Path) -> None:
    assert Settings().gpu_temperature is False
    assert Settings.load(tmp_path / "nao-existe.json").gpu_temperature is False


def test_shortcuts_only_open_known_windows_tools() -> None:
    for tool in WINDOWS_TOOLS:
        assert tool.target.endswith((".exe", ".msc", ":")) or tool.target.startswith("ms-settings:")
    for forbidden in ("cmd", "powershell", "regedit", "../x", ""):
        with pytest.raises(KeyError):
            open_tool(forbidden)


def test_shortcuts_do_not_include_registry_or_service_editors() -> None:
    targets = {t.target.lower() for t in WINDOWS_TOOLS}
    assert not targets & {"regedit.exe", "services.msc", "gpedit.msc", "cmd.exe"}


def test_restore_point_does_not_accept_input() -> None:
    assert not SPECS[Operation.RESTORE_POINT].needs_volume
    command = build_command(Operation.RESTORE_POINT, None, Path("C:/Windows/System32"))
    assert "Restore-Computer" not in " ".join(command)
    assert "Disable-ComputerRestore" not in " ".join(command)


def test_smart_reading_is_read_only() -> None:
    assert not SPECS[Operation.DISK_RELIABILITY].changes_system
