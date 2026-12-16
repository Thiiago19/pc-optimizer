"""Indicador de saúde baseado em critérios técnicos verificáveis.

Não existe nota inventada: o estado geral é o pior estado entre verificações
objetivas, e cada verificação mostra o valor medido e o limite usado.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from enum import IntEnum

from pc_optimizer.services.monitor import SystemSnapshot
from pc_optimizer.utils.formatting import format_bytes, format_uptime

# Limites documentados (também exibidos ao usuário).
DISK_FREE_ATTENTION = 10.0  # % livre na unidade do sistema
DISK_FREE_CRITICAL = 5.0
DISK_FREE_ATTENTION_ABS = 15 * 1024**3  # 15 GB: abaixo disso o Windows Update pode falhar
MEMORY_HIGH_PERCENT = 90.0
MEMORY_HIGH_SECONDS = 300  # 5 minutos seguidos
OTHER_DISK_ATTENTION = 5.0  # % livre em outras unidades
UPTIME_RECOMMENDATION_DAYS = 14
# Cada programa na inicialização disputa CPU e disco logo após o logon. Acima deste
# número a revisão costuma valer a pena; é só recomendação, nada é desativado sozinho.
STARTUP_RECOMMENDATION_COUNT = 15


class Status(IntEnum):
    """Ordenado do melhor para o pior."""

    OK = 0
    RECOMMENDATION = 1
    ATTENTION = 2
    CRITICAL = 3

    @property
    def label(self) -> str:
        return {
            Status.OK: "Tudo certo",
            Status.RECOMMENDATION: "Recomendação",
            Status.ATTENTION: "Atenção",
            Status.CRITICAL: "Crítico",
        }[self]


@dataclass(frozen=True, slots=True)
class Check:
    key: str
    title: str
    status: Status
    value: str
    criterion: str


@dataclass(frozen=True, slots=True)
class HealthReport:
    checks: tuple[Check, ...]

    @property
    def overall(self) -> Status:
        return max((c.status for c in self.checks), default=Status.OK)

    def worst(self) -> tuple[Check, ...]:
        top = self.overall
        return tuple(c for c in self.checks if c.status == top and top != Status.OK)


class HealthEvaluator:
    """Avalia snapshots. Guarda histórico curto para critérios que dependem do tempo."""

    def __init__(self) -> None:
        self._memory: deque[tuple[float, float]] = deque()
        self.startup_count: int | None = None  # preenchido pelo módulo Inicialização

    def evaluate(self, snap: SystemSnapshot) -> HealthReport:
        self._memory.append((snap.timestamp, snap.memory_percent))
        while self._memory and snap.timestamp - self._memory[0][0] > MEMORY_HIGH_SECONDS + 5:
            self._memory.popleft()
        checks = [self._system_disk(snap), self._memory_check(snap), self._uptime(snap)]
        if self.startup_count is not None:
            checks.append(self._startup(self.startup_count))
        checks.extend(self._other_disks(snap))
        return HealthReport(tuple(checks))

    @staticmethod
    def _startup(count: int) -> Check:
        criterion = (
            f"Recomendação de revisar acima de {STARTUP_RECOMMENDATION_COUNT} programas "
            "ativos (mesma contagem do Gerenciador de Tarefas)"
        )
        status = Status.RECOMMENDATION if count > STARTUP_RECOMMENDATION_COUNT else Status.OK
        return Check("startup", "Programas na inicialização", status,
                     f"{count} ativos", criterion)  # fmt: skip

    @staticmethod
    def _system_disk(snap: SystemSnapshot) -> Check:
        disk = snap.system_disk()
        criterion = (
            f"Crítico abaixo de {DISK_FREE_CRITICAL:.0f}% livre; atenção abaixo de "
            f"{DISK_FREE_ATTENTION:.0f}% ou de {format_bytes(DISK_FREE_ATTENTION_ABS)}"
        )
        if disk is None:
            return Check("system_disk", "Espaço na unidade do sistema", Status.OK,
                         "não disponível", criterion)  # fmt: skip
        free_pct = 100.0 - disk.percent
        if free_pct < DISK_FREE_CRITICAL:
            status = Status.CRITICAL
        elif free_pct < DISK_FREE_ATTENTION or disk.free < DISK_FREE_ATTENTION_ABS:
            status = Status.ATTENTION
        else:
            status = Status.OK
        value = f"{format_bytes(disk.free)} livres ({free_pct:.0f}%) em {disk.mountpoint}"
        return Check("system_disk", "Espaço na unidade do sistema", status, value, criterion)

    def _memory_check(self, snap: SystemSnapshot) -> Check:
        criterion = (
            f"Atenção se o uso ficar acima de {MEMORY_HIGH_PERCENT:.0f}% por "
            f"{MEMORY_HIGH_SECONDS // 60} minutos seguidos"
        )
        window = [p for t, p in self._memory if snap.timestamp - t <= MEMORY_HIGH_SECONDS]
        covered = bool(self._memory) and (
            snap.timestamp - self._memory[0][0] >= MEMORY_HIGH_SECONDS
        )
        sustained = covered and all(p > MEMORY_HIGH_PERCENT for p in window)
        status = Status.ATTENTION if sustained else Status.OK
        value = f"{snap.memory_percent:.0f}% em uso"
        return Check("memory", "Uso de memória", status, value, criterion)

    @staticmethod
    def _uptime(snap: SystemSnapshot) -> Check:
        days = snap.uptime_seconds / 86400
        criterion = (
            f"Recomendação de reiniciar após {UPTIME_RECOMMENDATION_DAYS} dias ligado "
            "(atualizações do Windows só concluem após reiniciar)"
        )
        status = Status.RECOMMENDATION if days >= UPTIME_RECOMMENDATION_DAYS else Status.OK
        return Check("uptime", "Tempo ligado", status, format_uptime(snap.uptime_seconds),
                     criterion)  # fmt: skip

    @staticmethod
    def _other_disks(snap: SystemSnapshot) -> list[Check]:
        system = snap.system_disk()
        checks = []
        for disk in snap.disks:
            if disk is system:
                continue
            free_pct = 100.0 - disk.percent
            status = Status.ATTENTION if free_pct < OTHER_DISK_ATTENTION else Status.OK
            checks.append(
                Check(
                    f"disk:{disk.mountpoint}",
                    f"Espaço em {disk.mountpoint}",
                    status,
                    f"{format_bytes(disk.free)} livres ({free_pct:.0f}%)",
                    f"Atenção abaixo de {OTHER_DISK_ATTENTION:.0f}% livre",
                )
            )
        return checks
