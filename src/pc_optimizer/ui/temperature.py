"""Leitura periódica e opcional da temperatura da placa de vídeo (NVIDIA)."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QObject, QTimer, Signal

from pc_optimizer.modules.tools.gpu import GpuTemperature, read_gpu_temperatures
from pc_optimizer.ui.worker import Task, start

REFRESH_MS = 10_000


class GpuTemperatureFeed(QObject):
    """Emite ``reading(leituras | None, erro)``. Parada quando desligada."""

    reading = Signal(object, str)

    def __init__(
        self,
        read: Callable[[], list[GpuTemperature] | None] = read_gpu_temperatures,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._read = read
        self._task: Task | None = None
        self.timer = QTimer(self)
        self.timer.setInterval(REFRESH_MS)
        self.timer.timeout.connect(self.poll)

    @property
    def active(self) -> bool:
        return self.timer.isActive()

    def set_enabled(self, enabled: bool) -> None:
        if enabled:
            self.poll()
            self.timer.start()
        else:
            self.timer.stop()

    def poll(self) -> None:
        if self._task is not None:
            return
        task = Task(lambda _p, _c: self._read())
        task.signals.finished.connect(self._on_done)
        task.signals.failed.connect(self._on_failed)
        self._task = task
        start(task)

    def _on_done(self, readings: list[GpuTemperature] | None) -> None:
        self._task = None
        self.reading.emit(readings, "")

    def _on_failed(self, message: str) -> None:
        self._task = None
        self.reading.emit(None, message)
