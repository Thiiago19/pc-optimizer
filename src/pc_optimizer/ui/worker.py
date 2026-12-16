"""Execução de tarefas longas fora da thread da interface."""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal

log = logging.getLogger(__name__)

TaskFn = Callable[[Callable[[int, int], None], Callable[[], bool]], Any]


class _Signals(QObject):
    finished = Signal(object)
    failed = Signal(str)
    progress = Signal(int, int)


class Task(QRunnable):
    """Roda ``fn(progress, should_cancel)`` no pool de threads do Qt."""

    def __init__(self, fn: TaskFn) -> None:
        super().__init__()
        self.setAutoDelete(False)
        self.signals = _Signals()
        self._fn = fn
        self._cancelled = False

    def cancel(self) -> None:
        self._cancelled = True

    @property
    def cancelled(self) -> bool:
        return self._cancelled

    def run(self) -> None:
        try:
            result = self._fn(self.signals.progress.emit, lambda: self._cancelled)
        except Exception as exc:  # o erro vai para a interface, não derruba o app
            log.exception("falha em tarefa de segundo plano")
            self.signals.failed.emit(str(exc) or exc.__class__.__name__)
            return
        self.signals.finished.emit(result)


def start(task: Task) -> None:
    QThreadPool.globalInstance().start(task)
