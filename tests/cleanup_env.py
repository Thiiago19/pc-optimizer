"""Ambiente falso com perfis de navegador para testes de Limpeza e Privacidade."""

from __future__ import annotations

import os
import time
from dataclasses import dataclass, field
from pathlib import Path

from pc_optimizer.core.audit import AuditLog
from pc_optimizer.core.protection import ProtectionPolicy
from pc_optimizer.modules.cleaner.categories import (
    Category,
    cleaner_categories,
    privacy_categories,
    safe,
)
from pc_optimizer.modules.cleaner.engine import CleanupEngine
from pc_optimizer.modules.privacy.browsers import detect_profiles
from pc_optimizer.winsys.known_folders import KnownFolders
from tests.conftest import FakeFileOps, build_folders

SENSITIVE_BROWSER_FILES = (
    "Cookies",
    "Login Data",
    "Web Data",
    "Bookmarks",
    "Preferences",
    "Secure Preferences",
    "Current Session",
)


def touch(path: Path, size: int = 100, age_hours: float = 48) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"x" * size)
    stamp = time.time() - age_hours * 3600
    os.utime(path, (stamp, stamp))
    return path


@dataclass
class FakeRecycleBin:
    size: int = 5000
    count: int = 3
    emptied: int = 0

    def query(self) -> tuple[int, int]:
        return (self.size, self.count)

    def empty(self) -> None:
        self.emptied += 1
        self.size = self.count = 0


@dataclass
class CleanupEnv:
    root: Path
    folders: KnownFolders
    policy: ProtectionPolicy
    engine: CleanupEngine
    fileops: FakeFileOps
    recycle_bin: FakeRecycleBin
    audit: AuditLog
    running: set[str] = field(default_factory=set)
    chrome: Path = Path()
    firefox: Path = Path()

    def cleaner(self) -> list[Category]:
        return safe(self.policy, cleaner_categories(self.folders, self.profiles()))

    def privacy(self) -> list[Category]:
        return safe(self.policy, privacy_categories(self.folders, self.profiles()))

    def profiles(self):  # type: ignore[no-untyped-def]
        return detect_profiles(self.folders.local_appdata)

    def personal_files(self) -> list[Path]:
        return [
            p
            for folder in self.folders.personal_folders()
            for p in folder.rglob("*")
            if p.is_file()
        ]


def make_cleanup_env(tmp_path: Path) -> CleanupEnv:
    root = tmp_path / "C"
    folders = build_folders(root)
    policy = ProtectionPolicy.from_known_folders(folders)
    fileops = FakeFileOps()
    recycle_bin = FakeRecycleBin()
    audit = AuditLog(tmp_path / "audit")
    env = CleanupEnv(root, folders, policy, None, fileops, recycle_bin, audit)  # type: ignore[arg-type]
    env.engine = CleanupEngine(policy, fileops, recycle_bin, audit, lambda: frozenset(env.running))
    la = folders.local_appdata

    # Perfil do Chrome com arquivos de cache, histórico e dados sensíveis.
    chrome = la / "Google" / "Chrome" / "User Data" / "Default"
    touch(chrome / "Preferences")
    for name in ("Cache/Cache_Data/f_000001", "Code Cache/js/abc", "GPUCache/data_0"):
        touch(chrome / name, size=1000, age_hours=0)
    for name in ("History", "History-journal", "Visited Links", "Top Sites"):
        touch(chrome / name, size=500, age_hours=0)
    for name in SENSITIVE_BROWSER_FILES:
        touch(chrome / name, size=700, age_hours=100)
    touch(chrome / "Extensions" / "History", size=10)  # mesmo nome, em subpasta
    env.chrome = chrome

    firefox = la / "Mozilla" / "Firefox" / "Profiles" / "abc.default"
    touch(firefox / "cache2" / "entries" / "XYZ", size=2000, age_hours=0)
    env.firefox = firefox

    # Temporários e outros alvos.
    touch(folders.temp / "old.tmp", size=300)
    touch(folders.temp / "sub" / "old2.tmp", size=300)
    touch(folders.temp / "recent.tmp", size=300, age_hours=1)
    touch(folders.temp / "relatorio.docx", size=300)
    touch(folders.windows / "Temp" / "w.tmp", size=200)
    touch(folders.windows / "Logs" / "CBS" / "old.log", size=400, age_hours=24 * 40)
    touch(folders.windows / "Logs" / "CBS" / "new.log", size=400, age_hours=24)
    touch(folders.windows / "Logs" / "CBS" / "notes.txt", size=400, age_hours=24 * 40)
    touch(la / "Microsoft" / "Windows" / "Explorer" / "thumbcache_256.db", size=800)
    touch(la / "Microsoft" / "Windows" / "Explorer" / "outro.db", size=800)
    touch(la / "CrashDumps" / "app.exe.123.dmp", size=900)
    touch(la / "CrashDumps" / "leia.txt", size=900)
    touch(la / "D3DSCache" / "x" / "y.bin", size=600)
    touch(
        folders.windows / "SoftwareDistribution" / "Download" / "abc" / "u.cab",
        size=5000,
        age_hours=24 * 20,
    )

    # Arquivos pessoais que nunca podem ser tocados.
    for folder in folders.personal_folders():
        touch(folder / "pessoal.tmp", size=111)
        touch(folder / "foto.jpg", size=111)
    return env
