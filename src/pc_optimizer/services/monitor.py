"""Coleta periódica de métricas do sistema.

Um único serviço amostra o sistema (1 s por padrão) e publica um ``SystemSnapshot``
para todas as telas, evitando consultas duplicadas. A coleta roda em uma thread
própria para a interface nunca travar, por exemplo se uma unidade de rede demorar.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field

import psutil
from PySide6.QtCore import QObject, QThread, QTimer, Signal, Slot

log = logging.getLogger(__name__)

# Tipos de sistema de arquivos e opções que não representam discos locais.
_SKIP_OPTS = ("cdrom", "remote")
_SKIP_FSTYPES = ("", "squashfs", "tmpfs", "devtmpfs", "overlay", "proc", "sysfs")


@dataclass(frozen=True, slots=True)
class DiskUsage:
    mountpoint: str
    device: str
    fstype: str
    total: int
    used: int
    free: int

    @property
    def percent(self) -> float:
        return 100.0 * self.used / self.total if self.total else 0.0


@dataclass(frozen=True, slots=True)
class SystemSnapshot:
    """Estado do sistema em um instante."""

    timestamp: float
    cpu_percent: float
    cpu_count: int
    memory_total: int
    memory_used: int
    memory_percent: float
    disk_read_bps: float | None  # bytes/s desde a amostra anterior
    disk_write_bps: float | None
    disk_busy_percent: float | None  # tempo ocupado (Windows), None quando indisponível
    disks: tuple[DiskUsage, ...]
    boot_time: float
    process_count: int
    system_drive: str | None = None
    errors: tuple[str, ...] = field(default=())

    @property
    def uptime_seconds(self) -> float:
        return max(0.0, self.timestamp - self.boot_time)

    def system_disk(self) -> DiskUsage | None:
        if not self.disks:
            return None
        if self.system_drive:
            wanted = self.system_drive.rstrip("\\/").lower()
            for disk in self.disks:
                if disk.mountpoint.rstrip("\\/").lower() == wanted:
                    return disk
        return self.disks[0]


class Sampler:
    """Calcula um snapshot por chamada, usando a anterior para taxas de disco."""

    def __init__(self, system_drive: str | None = None) -> None:
        self._system_drive = system_drive
        self._last_io: tuple[float, int, int, int] | None = None
        # A primeira leitura de cpu_percent(None) sempre devolve 0; esta chamada a prepara.
        psutil.cpu_percent(interval=None)

    def sample(self) -> SystemSnapshot:
        now = time.time()
        errors: list[str] = []
        mem = psutil.virtual_memory()
        read_bps = write_bps = busy = None
        try:
            io = psutil.disk_io_counters()
        except (OSError, RuntimeError) as exc:  # contadores desativados no Windows
            io = None
            errors.append(f"contadores de disco indisponíveis: {exc}")
        if io is not None:
            busy_ms = int(getattr(io, "busy_time", 0) or 0)
            if self._last_io is not None:
                t0, r0, w0, b0 = self._last_io
                dt = now - t0
                if dt > 0:
                    read_bps = max(0.0, (io.read_bytes - r0) / dt)
                    write_bps = max(0.0, (io.write_bytes - w0) / dt)
                    if busy_ms:
                        busy = min(100.0, max(0.0, (busy_ms - b0) / (dt * 10)))
            self._last_io = (now, io.read_bytes, io.write_bytes, busy_ms)
        return SystemSnapshot(
            timestamp=now,
            cpu_percent=psutil.cpu_percent(interval=None),
            cpu_count=psutil.cpu_count(logical=True) or 1,
            memory_total=mem.total,
            memory_used=mem.total - mem.available,
            memory_percent=mem.percent,
            disk_read_bps=read_bps,
            disk_write_bps=write_bps,
            disk_busy_percent=busy,
            disks=self._disks(errors),
            boot_time=psutil.boot_time(),
            process_count=len(psutil.pids()),
            system_drive=self._system_drive,
            errors=tuple(errors),
        )

    @staticmethod
    def _disks(errors: list[str]) -> tuple[DiskUsage, ...]:
        result: list[DiskUsage] = []
        for part in psutil.disk_partitions(all=False):
            opts = part.opts.lower()
            if any(flag in opts for flag in _SKIP_OPTS) or part.fstype.lower() in _SKIP_FSTYPES:
                continue
            try:
                usage = psutil.disk_usage(part.mountpoint)
            except (OSError, PermissionError) as exc:  # unidade sem mídia, sem acesso
                errors.append(f"{part.mountpoint}: {exc}")
                continue
            result.append(
                DiskUsage(
                    mountpoint=part.mountpoint,
                    device=part.device,
                    fstype=part.fstype,
                    total=usage.total,
                    used=usage.used,
                    free=usage.free,
                )
            )
        return tuple(result)


class _Worker(QObject):
    sampled = Signal(object)

    def __init__(self, interval_ms: int, system_drive: str | None) -> None:
        super().__init__()
        self._interval_ms = interval_ms
        self._system_drive = system_drive
        self._sampler: Sampler | None = None
        self._timer: QTimer | None = None

    @Slot()
    def start(self) -> None:
        self._sampler = Sampler(self._system_drive)
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._timer.start(self._interval_ms)
        self._tick()

    @Slot(int)
    def set_interval(self, interval_ms: int) -> None:
        self._interval_ms = interval_ms
        if self._timer is not None:
            self._timer.setInterval(interval_ms)

    @Slot()
    def stop(self) -> None:
        if self._timer is not None:
            self._timer.stop()

    @Slot()
    def _tick(self) -> None:
        assert self._sampler is not None  # noqa: S101 - start() sempre roda antes
        try:
            snapshot = self._sampler.sample()
        except Exception:  # um erro de coleta não pode derrubar o app
            log.exception("falha ao coletar métricas")
            return
        self.sampled.emit(snapshot)


class MonitorService(QObject):
    """Publica ``snapshot`` periodicamente a partir de uma thread de coleta."""

    snapshot = Signal(object)  # SystemSnapshot
    _request_interval = Signal(int)
    _request_stop = Signal()

    def __init__(
        self,
        interval_ms: int = 1000,
        system_drive: str | None = None,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self.latest: SystemSnapshot | None = None
        self._thread = QThread()
        self._thread.setObjectName("monitor")
        self._worker = _Worker(interval_ms, system_drive)
        self._worker.moveToThread(self._thread)
        self._thread.started.connect(self._worker.start)
        self._worker.sampled.connect(self._on_sampled)
        self._request_interval.connect(self._worker.set_interval)
        self._request_stop.connect(self._worker.stop)

    def start(self) -> None:
        self._thread.start()

    def set_interval(self, interval_ms: int) -> None:
        self._request_interval.emit(interval_ms)

    def stop(self) -> None:
        if self._thread.isRunning():
            self._request_stop.emit()
            self._thread.quit()
            self._thread.wait(3000)

    @Slot(object)
    def _on_sampled(self, snapshot: SystemSnapshot) -> None:
        self.latest = snapshot
        self.snapshot.emit(snapshot)
