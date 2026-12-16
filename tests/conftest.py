"""Fixtures: uma árvore de pastas que imita um perfil do Windows dentro de tmp_path."""

from __future__ import annotations

import os
import sys
import time
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path

import pytest

from pc_optimizer.core.audit import AuditLog
from pc_optimizer.core.guardian import CleanupRule, Guardian
from pc_optimizer.core.plan import PlanItem
from pc_optimizer.core.protection import ProtectionPolicy
from pc_optimizer.winsys.known_folders import KnownFolders

HOUR_NS = 3600 * 1_000_000_000


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    if sys.platform == "win32":
        return
    skip = pytest.mark.skip(reason="teste exclusivo do Windows")
    for item in items:
        if "windows" in item.keywords:
            item.add_marker(skip)


class FakeFileOps:
    """Remove de verdade (dentro de tmp_path) e registra o que foi pedido."""

    def __init__(self) -> None:
        self.recycled: list[Path] = []
        self.deleted: list[Path] = []
        self.fail_with: OSError | None = None

    def recycle(self, path: Path) -> None:
        if self.fail_with:
            raise self.fail_with
        self.recycled.append(path)
        path.unlink()

    def delete(self, path: Path) -> None:
        if self.fail_with:
            raise self.fail_with
        self.deleted.append(path)
        path.unlink()


@dataclass
class Env:
    root: Path
    folders: KnownFolders
    policy: ProtectionPolicy
    fileops: FakeFileOps
    audit: AuditLog
    guardian: Guardian
    explorer_cache: Path
    windows_temp: Path

    def make_file(self, path: Path, content: bytes = b"x" * 10, age_hours: float = 48) -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        stamp = time.time() - age_hours * 3600
        os.utime(path, (stamp, stamp))
        return path

    def item(self, path: Path, rule_id: str = "user_temp") -> PlanItem:
        st = os.lstat(path)
        return PlanItem(path=path, rule_id=rule_id, size=st.st_size, mtime_ns=st.st_mtime_ns)

    def item_unchecked(self, path: Path, rule_id: str = "user_temp") -> PlanItem:
        """Item para um caminho que pode não existir (testes de recusa)."""
        return PlanItem(path=path, rule_id=rule_id, size=0, mtime_ns=0)


def build_folders(root: Path) -> KnownFolders:
    profile = root / "Users" / "thiago"
    windows = root / "Windows"
    folders = KnownFolders(
        profile=profile,
        documents=profile / "Documents",
        pictures=profile / "Pictures",
        videos=profile / "Videos",
        music=profile / "Music",
        downloads=profile / "Downloads",
        desktop=profile / "Desktop",
        local_appdata=profile / "AppData" / "Local",
        temp=profile / "AppData" / "Local" / "Temp",
        windows=windows,
        system_drive=root,
        program_files=(root / "Program Files", root / "Program Files (x86)"),
        onedrive=(profile / "OneDrive",),
    )
    for p in (
        *folders.personal_folders(),
        folders.temp,
        windows / "System32",
        windows / "WinSxS",
        windows / "Temp",
        *folders.program_files,
    ):
        p.mkdir(parents=True, exist_ok=True)
    return folders


@pytest.fixture
def env(tmp_path: Path) -> Iterator[Env]:
    root = tmp_path / "C"
    folders = build_folders(root)
    explorer_cache = folders.local_appdata / "Microsoft" / "Windows" / "Explorer"
    explorer_cache.mkdir(parents=True)
    windows_temp = folders.windows / "Temp"
    policy = ProtectionPolicy.from_known_folders(folders)
    rules = [
        CleanupRule("user_temp", "Temporários do usuário", (folders.temp,)),
        CleanupRule("windows_temp", "Temporários do Windows", (windows_temp,)),
        CleanupRule(
            "thumbnails",
            "Miniaturas",
            (explorer_cache,),
            min_age=timedelta(0),
            allowed_extensions=frozenset({".db"}),
            file_prefixes=("thumbcache_", "iconcache_"),
        ),
    ]
    fileops = FakeFileOps()
    audit = AuditLog(tmp_path / "audit")
    guardian = Guardian(policy, rules, fileops, audit)
    yield Env(root, folders, policy, fileops, audit, guardian, explorer_cache, windows_temp)
    audit.close()
