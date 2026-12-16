"""Modo portátil e autoteste do executável (Entrega 6)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from pc_optimizer import __version__, main
from pc_optimizer.core import settings
from pc_optimizer.core.elevation import Operation, helper_launch_command
from pc_optimizer.core.settings import APP_DIR_NAME, PORTABLE_FLAG, portable_data_dir


def test_portable_dir_is_next_to_the_executable_when_flag_exists(tmp_path: Path) -> None:
    exe = tmp_path / "PCOptimizer.exe"
    exe.write_bytes(b"")
    (tmp_path / PORTABLE_FLAG).write_text("")
    assert portable_data_dir(exe) == tmp_path.resolve() / APP_DIR_NAME


def test_without_flag_it_is_not_portable(tmp_path: Path) -> None:
    exe = tmp_path / "PCOptimizer.exe"
    exe.write_bytes(b"")
    assert portable_data_dir(exe) is None


def test_flag_must_be_a_file(tmp_path: Path) -> None:
    exe = tmp_path / "PCOptimizer.exe"
    exe.write_bytes(b"")
    (tmp_path / PORTABLE_FLAG).mkdir()
    assert portable_data_dir(exe) is None


def test_running_as_script_ignores_flag_next_to_python(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Um portable.flag ao lado do python.exe não muda nada quando não é o executável.
    monkeypatch.setattr(sys, "executable", str(tmp_path / "python.exe"))
    (tmp_path / PORTABLE_FLAG).write_text("")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "local"))
    assert not settings.is_frozen()  # o launcher marca; nesta sessão não há marca
    assert settings.app_data_dir() == tmp_path / "local" / APP_DIR_NAME


def test_frozen_executable_with_flag_uses_portable_dir(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    exe = tmp_path / "PCOptimizer.exe"
    exe.write_bytes(b"")
    (tmp_path / PORTABLE_FLAG).write_text("")
    monkeypatch.setattr(settings, "current_executable", lambda: str(exe))
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    data = settings.app_data_dir()
    assert data == tmp_path.resolve() / APP_DIR_NAME
    # O auxiliar elevado confere que a pasta de resultados fica em PCOptimizer\\helper.
    assert data.name == APP_DIR_NAME


def test_frozen_helper_runs_the_executable_itself(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "current_executable", lambda: r"C:\App\PCOptimizer.exe")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    exe, params = helper_launch_command(Operation.SFC_VERIFY, None, Path("/x/r.json"))
    assert exe == r"C:\App\PCOptimizer.exe"
    assert params.startswith("--helper sfc_verify")
    assert "-m" not in params.split()


def test_self_test_argument_count() -> None:
    assert main.main(["--self-test"]) == 2
    assert main.main(["--self-test", "a", "b"]) == 2


def test_self_test_reports_failure_outside_windows(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(main, "check_environment", lambda: "Windows apenas")
    out = tmp_path / "self-test.json"
    assert main.main(["--self-test", str(out)]) == 1
    report = json.loads(out.read_text(encoding="utf-8"))
    assert report["ok"] is False
    assert "Windows apenas" in report["error"]
    assert report["version"] == __version__


def test_mark_frozen_is_seen_by_every_module(monkeypatch: pytest.MonkeyPatch) -> None:
    # O Nuitka só define __compiled__ no módulo principal: o launcher precisa avisar.
    monkeypatch.setattr(settings, "_FROZEN_BY_LAUNCHER", False)
    monkeypatch.setattr(sys, "frozen", False, raising=False)
    assert not settings.is_frozen()  # o launcher marca; nesta sessão não há marca
    settings.mark_frozen()
    assert settings.is_frozen()


def test_frozen_helper_uses_the_real_executable_not_sys_executable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Com o Nuitka, sys.executable aponta para python.exe, que não existe no programa.
    monkeypatch.setattr(settings, "_FROZEN_BY_LAUNCHER", True)
    monkeypatch.setattr(sys, "executable", r"C:\App\python.exe")
    monkeypatch.setattr(settings, "current_executable", lambda: r"C:\App\PCOptimizer.exe")
    exe, _params = helper_launch_command(Operation.SFC_VERIFY, None, Path("/x/r.json"))
    assert exe == r"C:\App\PCOptimizer.exe"


def test_current_executable_falls_back_to_sys_executable_off_windows(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(sys, "platform", "linux")
    assert settings.current_executable() == sys.executable
