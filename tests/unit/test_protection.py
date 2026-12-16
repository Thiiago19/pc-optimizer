from __future__ import annotations

import sys

import pytest

from pc_optimizer.core.protection import ProcessProtection, classify_process, is_within

OWN = 9999


@pytest.mark.parametrize(
    "name", ["csrss.exe", "LSASS.EXE", "winlogon.exe", "svchost.exe", "dwm.exe", "System"]
)
def test_critical_processes_blocked(name: str) -> None:
    result = classify_process(name, 1234, OWN)
    assert result is ProcessProtection.CRITICAL
    assert not result.can_terminate


@pytest.mark.parametrize("pid", [0, 4])
def test_kernel_pids_blocked(pid: int) -> None:
    assert classify_process("qualquer.exe", pid, OWN) is ProcessProtection.CRITICAL


def test_kernel_critical_flag_blocks_unknown_name() -> None:
    assert classify_process("x.exe", 10, OWN, is_kernel_critical=True) is ProcessProtection.CRITICAL


@pytest.mark.parametrize("name", ["MsMpEng.exe", "NisSrv.exe", "SecurityHealthService.exe"])
def test_security_processes_blocked(name: str) -> None:
    result = classify_process(name, 50, OWN)
    assert result is ProcessProtection.SECURITY
    assert not result.can_terminate


def test_self_is_blocked() -> None:
    assert classify_process("pc-optimizer.exe", OWN, OWN) is ProcessProtection.SELF


def test_explorer_warns_and_regular_apps_allowed() -> None:
    assert classify_process("explorer.exe", 50, OWN) is ProcessProtection.WARN
    assert classify_process("chrome.exe", 51, OWN) is ProcessProtection.NORMAL
    assert ProcessProtection.NORMAL.can_terminate


def test_is_within_basic(tmp_path) -> None:  # type: ignore[no-untyped-def]
    assert is_within(tmp_path / "a" / "b", tmp_path)
    assert is_within(tmp_path, tmp_path)
    assert not is_within(tmp_path / "ab", tmp_path / "a")


@pytest.mark.skipif(sys.platform != "win32", reason="unidades só existem no Windows")
def test_is_within_different_drives() -> None:
    assert not is_within("D:\\Temp\\x", "C:\\Temp")
