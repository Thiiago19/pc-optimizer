"""Coleta de processos e encerramento com proteção.

Regras de segurança:
- Processos críticos do Windows, de segurança e o próprio app nunca são encerrados
  (``classify_process`` decide, na dúvida pela categoria mais restritiva).
- Antes de encerrar, o processo é consultado de novo: se o PID foi reutilizado por outro
  programa (hora de criação diferente) ou se ele passou a ser crítico, nada é feito.
- Encerrar sempre exige confirmação na interface e fica registrado na auditoria.
"""

from __future__ import annotations

import os
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from enum import StrEnum
from typing import Any, Protocol

import psutil

from pc_optimizer.core.audit import AuditLog
from pc_optimizer.core.protection import ProcessProtection, classify_process

# Limites para destacar consumo alto. CPU em % do processador inteiro (todos os núcleos):
# 25% equivale a ocupar 1 núcleo inteiro de uma CPU de 4. Memória: 10% da RAM física.
HIGH_CPU_PERCENT = 25.0
HIGH_MEMORY_PERCENT = 10.0
TERMINATE_TIMEOUT_S = 5.0

_ATTRS = ["pid", "name", "exe", "username", "memory_info", "num_threads", "create_time", "status"]


class ProcessHandle(Protocol):
    """Parte do psutil.Process usada aqui (permite falsos nos testes)."""

    def name(self) -> str: ...
    def create_time(self) -> float: ...
    def terminate(self) -> None: ...
    def wait(self, timeout: float | None = None) -> Any: ...


@dataclass(frozen=True, slots=True)
class ProcessRow:
    pid: int
    name: str
    exe: str | None
    username: str | None
    cpu_percent: float
    memory_bytes: int
    memory_percent: float
    threads: int
    create_time: float
    status: str
    protection: ProcessProtection

    @property
    def high_cpu(self) -> bool:
        return self.cpu_percent >= HIGH_CPU_PERCENT

    @property
    def high_memory(self) -> bool:
        return self.memory_percent >= HIGH_MEMORY_PERCENT

    @property
    def can_terminate(self) -> bool:
        return self.protection.can_terminate


class TerminateResult(StrEnum):
    TERMINATED = "terminated"
    STILL_RUNNING = "still_running"  # não respondeu dentro do tempo
    ALREADY_GONE = "already_gone"


class ProtectedProcessError(Exception):
    """Tentativa de encerrar um processo protegido."""


PROTECTION_REASONS = {
    ProcessProtection.CRITICAL: "Processo essencial do Windows: encerrá-lo pode travar ou "
    "reiniciar o computador.",
    ProcessProtection.SECURITY: "Processo de segurança (antivírus/Windows Security): "
    "não pode ser encerrado por este programa.",
    ProcessProtection.SELF: "É o próprio PC Optimizer.",
    ProcessProtection.WARN: "Encerrar o Explorador fecha a barra de tarefas e as pastas "
    "abertas até ele ser reiniciado.",
    ProcessProtection.NORMAL: "",
}


class ProcessManager:
    def __init__(
        self,
        audit: AuditLog,
        own_pid: int | None = None,
        critical_check: Callable[[int], bool] = lambda _pid: False,
        process_iter: Callable[[list[str]], Iterable[Any]] | None = None,
        process_factory: Callable[[int], ProcessHandle] | None = None,
        total_memory: int | None = None,
        cpu_count: int | None = None,
    ) -> None:
        self._audit = audit
        self._own_pid = own_pid if own_pid is not None else os.getpid()
        self._critical_check = critical_check
        self._iter = process_iter or (lambda attrs: psutil.process_iter(attrs))
        self._factory: Callable[[int], ProcessHandle] = process_factory or psutil.Process
        self._total_memory = total_memory or psutil.virtual_memory().total
        self._cpus = cpu_count or psutil.cpu_count() or 1
        self._critical_cache: dict[tuple[int, float], bool] = {}

    def _is_critical(self, pid: int, created: float) -> bool:
        key = (pid, created)
        if key not in self._critical_cache:
            try:
                self._critical_cache[key] = bool(self._critical_check(pid))
            except OSError:
                self._critical_cache[key] = False
        return self._critical_cache[key]

    def snapshot(self) -> list[ProcessRow]:
        """Lista os processos. Campos sem permissão de leitura ficam vazios."""
        rows: list[ProcessRow] = []
        alive: set[tuple[int, float]] = set()
        for proc in self._iter(_ATTRS):
            info = getattr(proc, "info", {})
            pid = int(info.get("pid", getattr(proc, "pid", -1)))
            name = str(info.get("name") or f"PID {pid}")
            created = float(info.get("create_time") or 0.0)
            try:
                # psutil guarda a última leitura no objeto: a 1ª chamada devolve 0.
                cpu = float(proc.cpu_percent(None)) / self._cpus
            except (psutil.Error, OSError):
                cpu = 0.0
            mem_info = info.get("memory_info")
            memory = int(getattr(mem_info, "rss", 0) or 0)
            alive.add((pid, created))
            rows.append(
                ProcessRow(
                    pid=pid,
                    name=name,
                    exe=info.get("exe") or None,
                    username=info.get("username") or None,
                    cpu_percent=min(cpu, 100.0),
                    memory_bytes=memory,
                    memory_percent=memory * 100.0 / self._total_memory,
                    threads=int(info.get("num_threads") or 0),
                    create_time=created,
                    status=str(info.get("status") or ""),
                    protection=classify_process(
                        name, pid, self._own_pid, self._is_critical(pid, created)
                    ),
                )
            )
        self._critical_cache = {k: v for k, v in self._critical_cache.items() if k in alive}
        return rows

    def terminate(self, row: ProcessRow) -> TerminateResult:
        """Encerra o processo de forma normal (sem forçar).

        Levanta ProtectedProcessError se protegido e PermissionError sem permissão.
        """
        if not row.can_terminate:
            raise ProtectedProcessError(PROTECTION_REASONS[row.protection])
        try:
            proc = self._factory(row.pid)
            if abs(proc.create_time() - row.create_time) > 0.01:
                self._audit.record(
                    "process_terminate_skipped", pid=row.pid, name=row.name, reason="pid_reused"
                )
                return TerminateResult.ALREADY_GONE
            current = classify_process(
                proc.name(), row.pid, self._own_pid, bool(self._critical_check(row.pid))
            )
            if not current.can_terminate:
                raise ProtectedProcessError(PROTECTION_REASONS[current])
            proc.terminate()
        except psutil.NoSuchProcess:
            return TerminateResult.ALREADY_GONE
        except psutil.AccessDenied as exc:
            self._audit.record(
                "process_terminate_failed", pid=row.pid, name=row.name, error="access_denied"
            )
            raise PermissionError(
                "O Windows negou o acesso. Processos de outros usuários ou de serviços só "
                "podem ser encerrados com o app aberto como administrador."
            ) from exc
        try:
            proc.wait(TERMINATE_TIMEOUT_S)
            result = TerminateResult.TERMINATED
        except psutil.TimeoutExpired:
            result = TerminateResult.STILL_RUNNING
        except psutil.NoSuchProcess:
            result = TerminateResult.TERMINATED
        self._audit.record(
            "process_terminated",
            pid=row.pid,
            name=row.name,
            exe=row.exe,
            result=result.value,
        )
        return result
