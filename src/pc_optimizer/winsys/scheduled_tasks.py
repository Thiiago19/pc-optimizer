"""Leitura de tarefas agendadas que rodam no logon ou na inicialização (somente leitura)."""

from __future__ import annotations

import logging
import sys
from dataclasses import dataclass

log = logging.getLogger(__name__)

_TASK_TRIGGER_BOOT = 8
_TASK_TRIGGER_LOGON = 9
_TASK_ACTION_EXEC = 0


@dataclass(frozen=True, slots=True)
class ScheduledTask:
    name: str
    path: str
    enabled: bool
    command: str
    trigger: str  # "logon" ou "boot"
    author: str | None


def startup_tasks() -> list[ScheduledTask]:
    if sys.platform != "win32":
        return []
    try:
        import pythoncom
        import win32com.client

        pythoncom.CoInitialize()
        service = win32com.client.Dispatch("Schedule.Service")
        service.Connect()
        result: list[ScheduledTask] = []
        _walk(service.GetFolder("\\"), result)
        return result
    except Exception:  # serviço indisponível: lista vazia, sem derrubar a tela
        log.exception("falha ao ler o Agendador de Tarefas")
        return []


def _walk(folder, result: list[ScheduledTask]) -> None:  # type: ignore[no-untyped-def]
    try:
        tasks = folder.GetTasks(1)  # 1 = incluir ocultas
    except Exception:  # pasta sem permissão de leitura
        tasks = []
    for task in tasks:
        try:
            definition = task.Definition
            kinds = {t.Type for t in definition.Triggers}
            if not kinds & {_TASK_TRIGGER_BOOT, _TASK_TRIGGER_LOGON}:
                continue
            commands = [
                f"{a.Path} {a.Arguments or ''}".strip()
                for a in definition.Actions
                if a.Type == _TASK_ACTION_EXEC
            ]
            if not commands:
                continue
            result.append(
                ScheduledTask(
                    name=str(task.Name),
                    path=str(task.Path),
                    enabled=bool(task.Enabled),
                    command=commands[0],
                    trigger="logon" if _TASK_TRIGGER_LOGON in kinds else "boot",
                    author=str(definition.RegistrationInfo.Author or "") or None,
                )
            )
        except Exception:  # tarefa ilegível: registra e segue
            log.debug("Tarefa agendada ilegível ignorada", exc_info=True)
    try:
        subfolders = folder.GetFolders(0)
    except Exception:
        return
    for sub in subfolders:
        _walk(sub, result)
