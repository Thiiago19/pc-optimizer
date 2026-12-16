"""Regras de proteção: caminhos e processos que o app nunca pode tocar.

Estas regras são checadas pelo Guardião imediatamente antes de cada operação,
independentemente do que o módulo que montou o Plano tenha decidido.
"""

from __future__ import annotations

import os
from collections.abc import Iterable
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from pc_optimizer.winsys.known_folders import KnownFolders

# Extensões tratadas como conteúdo pessoal: recusadas mesmo dentro de pastas temporárias,
# a menos que uma regra de limpeza as permita explicitamente.
PERSONAL_EXTENSIONS: frozenset[str] = frozenset(
    {
        # documentos
        ".doc", ".docx", ".docm", ".odt", ".rtf", ".txt", ".md", ".pdf", ".xls", ".xlsx",
        ".xlsm", ".ods", ".csv", ".ppt", ".pptx", ".odp", ".pub", ".one", ".epub",
        # imagens
        ".jpg", ".jpeg", ".png", ".gif", ".bmp", ".tif", ".tiff", ".heic", ".heif", ".webp",
        ".raw", ".cr2", ".cr3", ".nef", ".arw", ".dng", ".psd", ".svg",
        # vídeo e áudio
        ".mp4", ".mov", ".avi", ".mkv", ".wmv", ".m4v", ".webm", ".mp3", ".wav", ".flac",
        ".aac", ".m4a", ".ogg", ".wma",
        # arquivos compactados, chaves, bancos e projetos
        ".zip", ".rar", ".7z", ".tar", ".gz", ".iso", ".pst", ".ost", ".kdbx", ".pfx",
        ".p12", ".pem", ".key", ".sqlite", ".db", ".accdb", ".mdb", ".sln", ".py", ".blend",
    }
)  # fmt: skip


class ProtectionError(ValueError):
    """Uma regra de limpeza aponta para um local protegido."""


def normalize(path: Path | str) -> str:
    """Caminho real (links, junções e nomes curtos 8.3 resolvidos) em caixa normalizada.

    Comparar caminhos reais impede que um link ou um nome curto como ``THIAGO~1``
    disfarce um local protegido.
    """
    return os.path.normcase(os.path.realpath(os.fspath(path)))


def is_within(path: Path | str, root: Path | str) -> bool:
    """True se ``path`` é ``root`` ou está dentro dele."""
    p, r = normalize(path), normalize(root)
    try:
        return os.path.commonpath([p, r]) == r
    except ValueError:  # unidades diferentes no Windows
        return False


@dataclass(frozen=True, slots=True)
class ProtectionPolicy:
    """Locais protegidos derivados das pastas conhecidas do usuário."""

    protected_trees: tuple[Path, ...]
    protected_exact: tuple[Path, ...]
    personal_extensions: frozenset[str] = PERSONAL_EXTENSIONS

    @classmethod
    def from_known_folders(cls, folders: KnownFolders) -> ProtectionPolicy:
        win = folders.windows
        trees = (
            *folders.personal_folders(),
            win / "System32",
            win / "SysWOW64",
            win / "WinSxS",
            win / "servicing",
            win / "Boot",
            win / "Fonts",
            *folders.program_files,
        )
        exact = (
            folders.system_drive,
            folders.profile,
            folders.windows,
            folders.local_appdata,
        )
        return cls(protected_trees=_dedupe(trees), protected_exact=_dedupe(exact))

    def path_violation(self, path: Path) -> str | None:
        """Motivo pelo qual ``path`` não pode ser removido, ou None se não for protegido."""
        for root in self.protected_trees:
            if is_within(path, root):
                return f"local protegido: {root}"
        norm = normalize(path)
        for exact in self.protected_exact:
            if norm == normalize(exact):
                return f"pasta essencial: {exact}"
        for suffix in {Path(path).suffix.lower(), Path(norm).suffix.lower()}:
            if suffix in self.personal_extensions:
                return f"tipo de arquivo pessoal ({suffix})"
        return None

    def validate_rule_root(self, root: Path) -> None:
        """Garante que a raiz de uma regra de limpeza não abrange nada protegido."""
        for tree in self.protected_trees:
            if is_within(root, tree):
                raise ProtectionError(f"{root} fica dentro de local protegido {tree}")
            if is_within(tree, root):
                raise ProtectionError(f"{root} contém local protegido {tree}")
        for exact in self.protected_exact:
            if normalize(root) == normalize(exact):
                raise ProtectionError(f"{root} é uma pasta essencial")


def _dedupe(paths: Iterable[Path]) -> tuple[Path, ...]:
    seen: dict[str, Path] = {}
    for p in paths:
        seen.setdefault(normalize(p), p)
    return tuple(seen.values())


# --- Processos -------------------------------------------------------------------------


class ProcessProtection(StrEnum):
    """Classificação de um processo para o gerenciador de processos."""

    CRITICAL = "critical"  # encerrar derruba ou desestabiliza o Windows: bloqueado
    SECURITY = "security"  # antivírus e segurança: bloqueado
    SELF = "self"  # o próprio PC Optimizer: bloqueado
    WARN = "warn"  # pode encerrar, com aviso forte (ex.: explorer)
    NORMAL = "normal"  # pode encerrar após confirmação

    @property
    def can_terminate(self) -> bool:
        return self in (ProcessProtection.WARN, ProcessProtection.NORMAL)


CRITICAL_PROCESS_NAMES: frozenset[str] = frozenset(
    {
        "system", "system idle process", "registry", "memory compression", "secure system",
        "smss.exe", "csrss.exe", "wininit.exe", "winlogon.exe", "services.exe", "lsass.exe",
        "lsaiso.exe", "svchost.exe", "dwm.exe", "fontdrvhost.exe", "sihost.exe",
        "logonui.exe", "spoolsv.exe", "audiodg.exe", "conhost.exe", "ctfmon.exe",
        "runtimebroker.exe", "taskhostw.exe", "wudfhost.exe", "dllhost.exe", "userinit.exe",
    }
)  # fmt: skip

SECURITY_PROCESS_NAMES: frozenset[str] = frozenset(
    {
        "msmpeng.exe", "nissrv.exe", "mssense.exe", "securityhealthservice.exe",
        "securityhealthsystray.exe", "smartscreen.exe", "mpdefendercoreservice.exe",
        "sgrmbroker.exe", "wscsvc.exe",
    }
)  # fmt: skip

WARN_PROCESS_NAMES: frozenset[str] = frozenset({"explorer.exe"})


def classify_process(
    name: str,
    pid: int,
    own_pid: int,
    is_kernel_critical: bool = False,
) -> ProcessProtection:
    """Classifica um processo. Na dúvida entre categorias, escolhe a mais restritiva."""
    lowered = name.strip().lower()
    if pid == own_pid:
        return ProcessProtection.SELF
    if pid in (0, 4) or is_kernel_critical or lowered in CRITICAL_PROCESS_NAMES:
        return ProcessProtection.CRITICAL
    if lowered in SECURITY_PROCESS_NAMES:
        return ProcessProtection.SECURITY
    if lowered in WARN_PROCESS_NAMES:
        return ProcessProtection.WARN
    return ProcessProtection.NORMAL
