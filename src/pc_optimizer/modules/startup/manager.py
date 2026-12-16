"""Leitura e ativação/desativação de programas de inicialização.

Desativar usa o mesmo mecanismo do Gerenciador de Tarefas: um valor em
``Explorer\\StartupApproved``. A entrada original em ``Run`` ou na pasta Inicializar
não é apagada nem alterada, então reativar devolve o estado exato. Cada mudança é
precedida de backup do valor anterior e registrada na auditoria.
"""

from __future__ import annotations

import json
import ntpath
import os
import re
import struct
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path

from pc_optimizer.core.audit import AuditLog
from pc_optimizer.core.protection import SECURITY_PROCESS_NAMES
from pc_optimizer.winsys.file_info import FileDetails
from pc_optimizer.winsys.registry import Hive, RegistryOps, View
from pc_optimizer.winsys.scheduled_tasks import ScheduledTask

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUNONCE_KEY = r"Software\Microsoft\Windows\CurrentVersion\RunOnce"
APPROVED_BASE = r"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved"

PROTECTED_STARTUP_NAMES = frozenset({"securityhealth", "windows defender", "windowsdefender"})
EXECUTABLE_EXTENSIONS = (".exe", ".com", ".bat", ".cmd", ".lnk", ".scr", ".vbs", ".ps1", ".msc")


class Source(StrEnum):
    RUN_USER = "run_user"
    RUN_MACHINE = "run_machine"
    RUN_MACHINE_32 = "run_machine_32"
    FOLDER_USER = "folder_user"
    FOLDER_COMMON = "folder_common"
    RUNONCE_USER = "runonce_user"
    RUNONCE_MACHINE = "runonce_machine"
    TASK = "task"

    @property
    def label(self) -> str:
        return {
            Source.RUN_USER: "Registro do usuário (Run)",
            Source.RUN_MACHINE: "Registro do computador (Run)",
            Source.RUN_MACHINE_32: "Registro do computador, 32 bits (Run)",
            Source.FOLDER_USER: "Pasta Inicializar do usuário",
            Source.FOLDER_COMMON: "Pasta Inicializar de todos os usuários",
            Source.RUNONCE_USER: "Executar uma vez (usuário)",
            Source.RUNONCE_MACHINE: "Executar uma vez (computador)",
            Source.TASK: "Tarefa agendada",
        }[self]

    @property
    def needs_admin(self) -> bool:
        return self in (Source.RUN_MACHINE, Source.RUN_MACHINE_32, Source.FOLDER_COMMON)


# Origem → (colmeia, subchave em StartupApproved)
_APPROVED: dict[Source, tuple[Hive, str]] = {
    Source.RUN_USER: (Hive.HKCU, "Run"),
    Source.RUN_MACHINE: (Hive.HKLM, "Run"),
    Source.RUN_MACHINE_32: (Hive.HKLM, "Run32"),
    Source.FOLDER_USER: (Hive.HKCU, "StartupFolder"),
    Source.FOLDER_COMMON: (Hive.HKLM, "StartupFolder"),
}


@dataclass(frozen=True, slots=True)
class StartupFolders:
    user: Path
    common: Path

    @classmethod
    def detect(cls) -> StartupFolders:
        appdata = Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming")
        programdata = Path(os.environ.get("PROGRAMDATA") or "C:\\ProgramData")
        tail = ("Microsoft", "Windows", "Start Menu", "Programs", "Startup")
        return cls(appdata.joinpath(*tail), programdata.joinpath(*tail))


@dataclass(frozen=True, slots=True)
class StartupEntry:
    name: str
    command: str
    source: Source
    enabled: bool
    executable: str | None
    location: str
    details: FileDetails = field(default_factory=FileDetails)
    locked_reason: str | None = None

    @property
    def key(self) -> str:
        return f"{self.source.value}:{self.name.lower()}"

    @property
    def can_change(self) -> bool:
        return self.locked_reason is None

    @property
    def counts_as_startup(self) -> bool:
        """Mesma contagem do Gerenciador de Tarefas: Run e pastas, ativos."""
        return self.enabled and self.source in _APPROVED


def expand_env(text: str, env: Mapping[str, str]) -> str:
    lowered = {k.upper(): v for k, v in env.items()}
    return re.sub(r"%([^%]+)%", lambda m: lowered.get(m.group(1).upper(), m.group(0)), text)


def executable_from_command(command: str, env: Mapping[str, str] | None = None) -> str | None:
    """Extrai o executável de uma linha de comando do Windows."""
    cmd = expand_env(command.strip(), env if env is not None else os.environ)
    if not cmd:
        return None
    if cmd.startswith('"'):
        end = cmd.find('"', 1)
        return cmd[1:end] if end > 1 else None
    lower = cmd.lower()
    best: int | None = None
    for ext in EXECUTABLE_EXTENSIONS:
        i = lower.find(ext)
        while i != -1:
            after = i + len(ext)
            if after == len(cmd) or cmd[after] in ' ,"':
                best = after if best is None else min(best, after)
                break
            i = lower.find(ext, i + 1)
    if best is not None:
        return cmd[:best]
    return cmd.split()[0]


def is_enabled(approved: object) -> bool:
    """Valor de StartupApproved: ausente = ativo; primeiro byte par = ativo."""
    if not isinstance(approved, bytes | bytearray) or not approved:
        return True
    return approved[0] & 0x1 == 0


def _filetime_now() -> bytes:
    filetime = int((time.time() + 11644473600) * 10_000_000)
    return struct.pack("<Q", filetime)


DISABLED_VALUE_PREFIX = bytes([0x03, 0x00, 0x00, 0x00])
ENABLED_VALUE = bytes([0x02] + [0x00] * 11)


class StartupManager:
    def __init__(
        self,
        registry: RegistryOps,
        folders: StartupFolders,
        audit: AuditLog,
        backup_file: Path,
        tasks: Callable[[], list[ScheduledTask]] = list,
        details: Callable[[Path], FileDetails] = lambda _p: FileDetails(),
        shortcut: Callable[[Path], tuple[Path | None, str]] = lambda _p: (None, ""),
    ) -> None:
        self._reg = registry
        self._folders = folders
        self._audit = audit
        self._backup_file = backup_file
        self._tasks = tasks
        self._details = details
        self._shortcut = shortcut

    # --- Leitura -----------------------------------------------------------------------

    def scan(self) -> list[StartupEntry]:
        entries: list[StartupEntry] = []
        run_sources = (
            (Source.RUN_USER, Hive.HKCU, View.NATIVE),
            (Source.RUN_MACHINE, Hive.HKLM, View.NATIVE),
            (Source.RUN_MACHINE_32, Hive.HKLM, View.WOW64),
        )
        for source, hive, view in run_sources:
            for value in self._reg.values(hive, RUN_KEY, view):
                if not isinstance(value.data, str) or not value.name:
                    continue
                entries.append(
                    self._entry(value.name, value.data, source, f"{hive.value}\\{RUN_KEY}")
                )
        for source, hive in ((Source.RUNONCE_USER, Hive.HKCU), (Source.RUNONCE_MACHINE, Hive.HKLM)):
            for value in self._reg.values(hive, RUNONCE_KEY):
                if isinstance(value.data, str) and value.name:
                    entries.append(
                        self._entry(
                            value.name,
                            value.data,
                            source,
                            f"{hive.value}\\{RUNONCE_KEY}",
                            locked="Executa uma única vez e se remove sozinho",
                        )
                    )
        for source, folder in (
            (Source.FOLDER_USER, self._folders.user),
            (Source.FOLDER_COMMON, self._folders.common),
        ):
            entries.extend(self._folder_entries(source, folder))
        for task in self._tasks():
            entries.append(
                StartupEntry(
                    name=task.name,
                    command=task.command,
                    source=Source.TASK,
                    enabled=task.enabled,
                    executable=executable_from_command(task.command),
                    location=f"Agendador de Tarefas: {task.path}",
                    details=self._file_details(executable_from_command(task.command)),
                    locked_reason="Tarefas agendadas são só consultadas nesta versão",
                )
            )
        return sorted(entries, key=lambda e: (not e.enabled, e.name.lower()))

    def _folder_entries(self, source: Source, folder: Path) -> list[StartupEntry]:
        if not folder.is_dir():
            return []
        result = []
        for item in sorted(folder.iterdir()):
            if not item.is_file() or item.name.lower() == "desktop.ini":
                continue
            target, args = self._shortcut(item)
            command = f'"{target}" {args}'.strip() if target else str(item)
            result.append(self._entry(item.name, command, source, str(folder), file_name=item.name))
        return result

    def _entry(
        self,
        name: str,
        command: str,
        source: Source,
        location: str,
        locked: str | None = None,
        file_name: str | None = None,
    ) -> StartupEntry:
        exe = executable_from_command(command)
        enabled = True
        if source in _APPROVED:
            hive, sub = _APPROVED[source]
            value = self._reg.get(hive, f"{APPROVED_BASE}\\{sub}", file_name or name)
            enabled = is_enabled(value.data if value else None)
        base = ntpath.basename(exe).lower() if exe else ""
        if name.lower() in PROTECTED_STARTUP_NAMES or base in SECURITY_PROCESS_NAMES:
            locked = "Componente de segurança do Windows: não pode ser desativado aqui"
        return StartupEntry(
            name=name,
            command=command,
            source=source,
            enabled=enabled,
            executable=exe,
            location=location,
            details=self._file_details(exe),
            locked_reason=locked,
        )

    def _file_details(self, exe: str | None) -> FileDetails:
        if not exe:
            return FileDetails()
        try:
            return self._details(Path(exe))
        except OSError:
            return FileDetails()

    # --- Alteração ---------------------------------------------------------------------

    def set_enabled(self, entry: StartupEntry, enabled: bool) -> None:
        """Ativa ou desativa. PermissionError quando exige administrador."""
        if not entry.can_change or entry.source not in _APPROVED:
            raise ValueError(entry.locked_reason or "Esta entrada não pode ser alterada")
        hive, sub = _APPROVED[entry.source]
        key = f"{APPROVED_BASE}\\{sub}"
        value_name = entry.name
        before = self._reg.get(hive, key, value_name)
        before_hex = (
            before.data.hex() if before and isinstance(before.data, bytes | bytearray) else None
        )
        new = ENABLED_VALUE if enabled else DISABLED_VALUE_PREFIX + _filetime_now()
        self._backup(entry, hive, key, value_name, before_hex)
        try:
            self._reg.set_binary(hive, key, value_name, new)
        except OSError as exc:
            self._audit.record(
                "startup_change_failed",
                entry=entry.name,
                source=entry.source.value,
                enabled=enabled,
                error=str(exc),
            )
            raise
        self._audit.record(
            "startup_changed",
            entry=entry.name,
            source=entry.source.value,
            command=entry.command,
            enabled=enabled,
            before=before_hex,
            after=new.hex(),
            reversible=True,
        )

    def _backup(
        self, entry: StartupEntry, hive: Hive, key: str, name: str, before_hex: str | None
    ) -> None:
        self._backup_file.parent.mkdir(parents=True, exist_ok=True)
        try:
            data = json.loads(self._backup_file.read_text(encoding="utf-8"))
            if not isinstance(data, list):
                data = []
        except (OSError, ValueError):
            data = []
        data.append(
            {
                "at": datetime.now(UTC).isoformat(),
                "entry": entry.name,
                "source": entry.source.value,
                "hive": hive.value,
                "key": key,
                "value": name,
                "before": before_hex,
            }
        )
        tmp = self._backup_file.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        tmp.replace(self._backup_file)
