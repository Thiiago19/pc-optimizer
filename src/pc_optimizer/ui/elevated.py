"""Execução de operações elevadas a partir das telas, com confirmação e resultado."""

from __future__ import annotations

from collections.abc import Callable
from typing import Protocol

from PySide6.QtCore import QObject, Signal
from PySide6.QtGui import QFontDatabase
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QVBoxLayout,
    QWidget,
)

from pc_optimizer.core.elevation import (
    SPECS,
    Operation,
    OperationResult,
)
from pc_optimizer.ui.worker import Task, start


class Runner(Protocol):
    def run(self, op: Operation, volume: str | None = None) -> OperationResult: ...


class ResultDialog(QDialog):
    def __init__(self, result: OperationResult, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        spec = SPECS[Operation(result.operation)]
        title = spec.label + (f" ({result.volume})" if result.volume else "")
        self.setWindowTitle(title)
        self.resize(720, 480)
        layout = QVBoxLayout(self)
        summary = QLabel(result.summary())
        summary.setWordWrap(True)
        layout.addWidget(summary)
        self.output = QPlainTextEdit(result.output or "(sem saída)")
        self.output.setReadOnly(True)
        # Fonte monoespaçada pela folha de estilo: a regra geral do tema venceria setFont().
        mono = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont).family()
        self.output.setStyleSheet(f'font-family: "{mono}", "Consolas", monospace;')
        layout.addWidget(self.output, 1)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)


def confirmation_text(op: Operation, volume: str | None) -> str:
    spec = SPECS[op]
    target = f" na unidade {volume}" if volume else ""
    lines = [f"{spec.label}{target}?", "", spec.description, ""]
    if spec.changes_system:
        lines.append("Esta operação altera o sistema e não pode ser desfeita pelo app.")
    else:
        lines.append("Esta operação só verifica; nada é alterado.")
    lines.append("O Windows vai pedir confirmação de administrador. Pode levar vários minutos.")
    return "\n".join(lines)


class ElevatedController(QObject):
    """Garante uma operação por vez, confirmação antes e resultado depois."""

    busy_changed = Signal(bool, str)
    finished = Signal(object)  # OperationResult

    def __init__(self, runner: Runner, parent: QWidget) -> None:
        super().__init__(parent)
        self._runner = runner
        self._parent = parent
        self._task: Task | None = None
        self.confirm: Callable[[str, bool], bool] = self._confirm_dialog
        self.notify: Callable[[str], None] = self._message
        self.show_result: Callable[[OperationResult], None] = self._show_result
        self.synchronous = False  # testes: executa na mesma thread

    @property
    def busy(self) -> bool:
        return self._task is not None

    def request(self, op: Operation, volume: str | None = None) -> bool:
        if self.busy:
            self.notify("Já existe uma operação em andamento. Aguarde terminar.")
            return False
        spec = SPECS[op]
        if not self.confirm(confirmation_text(op, volume), spec.changes_system):
            return False
        label = spec.label + (f" ({volume})" if volume else "")
        if self.synchronous:
            self.busy_changed.emit(True, label)
            try:
                result = self._runner.run(op, volume)
            except Exception as exc:  # mesma mensagem do modo assíncrono
                self._on_failed(str(exc))
                return True
            self._on_done(result)
            return True
        task = Task(lambda _p, _c: self._runner.run(op, volume))
        task.signals.finished.connect(self._on_done)
        task.signals.failed.connect(self._on_failed)
        self._task = task
        self.busy_changed.emit(True, label)
        start(task)
        return True

    def _on_done(self, result: OperationResult) -> None:
        self._task = None
        self.busy_changed.emit(False, result.summary())
        self.finished.emit(result)
        self.show_result(result)

    def _on_failed(self, message: str) -> None:
        self._task = None
        self.busy_changed.emit(False, message)
        self.notify(f"A operação não foi executada: {message}")

    def _confirm_dialog(self, text: str, changes: bool) -> bool:
        box = QMessageBox(self._parent)
        box.setIcon(QMessageBox.Icon.Warning if changes else QMessageBox.Icon.Question)
        box.setWindowTitle("Confirmar")
        box.setText(text)
        yes = box.addButton("Executar", QMessageBox.ButtonRole.AcceptRole)
        box.addButton("Cancelar", QMessageBox.ButtonRole.RejectRole)
        box.exec()
        return box.clickedButton() is yes

    def _message(self, text: str) -> None:
        QMessageBox.information(self._parent, "PC Optimizer", text)

    def _show_result(self, result: OperationResult) -> None:
        ResultDialog(result, self._parent).exec()
