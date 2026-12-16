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
