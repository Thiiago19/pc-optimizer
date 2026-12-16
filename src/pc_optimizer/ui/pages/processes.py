"""Página Processos: lista com ordenação e filtro, detalhes e encerramento protegido."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Any

from PySide6.QtCore import (
    QAbstractTableModel,
    QModelIndex,
    QPersistentModelIndex,
    QSortFilterProxyModel,
    Qt,
    QTimer,
)
from PySide6.QtGui import QFont, QHideEvent, QShowEvent
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from pc_optimizer.core.protection import ProcessProtection
from pc_optimizer.modules.processes.manager import (
    HIGH_CPU_PERCENT,
    HIGH_MEMORY_PERCENT,
    PROTECTION_REASONS,
    ProcessManager,
    ProcessRow,
    ProtectedProcessError,
    TerminateResult,
)
from pc_optimizer.ui.widgets import Card, named
from pc_optimizer.ui.worker import Task, start
from pc_optimizer.utils.formatting import format_bytes

REFRESH_MS = 3000
SORT_ROLE = Qt.ItemDataRole.UserRole + 1

_PROTECTION_LABEL = {
    ProcessProtection.CRITICAL: "Essencial do Windows",
    ProcessProtection.SECURITY: "Segurança",
    ProcessProtection.SELF: "PC Optimizer",
    ProcessProtection.WARN: "Cuidado",
    ProcessProtection.NORMAL: "",
}

_Index = QModelIndex | QPersistentModelIndex


def _notes(row: ProcessRow) -> str:
    notes = []
    if row.high_cpu:
        notes.append("CPU alta")
    if row.high_memory:
        notes.append("Memória alta")
    label = _PROTECTION_LABEL[row.protection]
    if label:
        notes.append(f"Protegido: {label}" if not row.can_terminate else label)
    return " · ".join(notes)


class ProcessTableModel(QAbstractTableModel):
    HEADERS = ("Nome", "PID", "CPU", "Memória", "Usuário", "Observações")
    COL_NAME, COL_PID, COL_CPU, COL_MEMORY, COL_USER, COL_NOTES = range(6)

    def __init__(self) -> None:
        super().__init__()
        self.rows: list[ProcessRow] = []
        self._bold = QFont()
        self._bold.setBold(True)

    def set_rows(self, rows: list[ProcessRow]) -> None:
        self.beginResetModel()
        self.rows = rows
        self.endResetModel()

    def rowCount(self, parent: _Index = QModelIndex()) -> int:  # noqa: B008
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent: _Index = QModelIndex()) -> int:  # noqa: B008
        return 0 if parent.isValid() else len(self.HEADERS)

    def headerData(
        self, section: int, orientation: Qt.Orientation, role: int = Qt.ItemDataRole.DisplayRole
    ) -> Any:
        if orientation == Qt.Orientation.Horizontal and role == Qt.ItemDataRole.DisplayRole:
            return self.HEADERS[section]
        return None

    def data(self, index: _Index, role: int = Qt.ItemDataRole.DisplayRole) -> Any:
        if not index.isValid():
            return None
        row = self.rows[index.row()]
        col = index.column()
        if role == Qt.ItemDataRole.DisplayRole:
            return (
                row.name,
                str(row.pid),
                f"{row.cpu_percent:.1f}%",
                format_bytes(row.memory_bytes),
                row.username or "—",
                _notes(row),
            )[col]
        if role == SORT_ROLE:
            return (
                row.name.lower(),
                row.pid,
                row.cpu_percent,
                row.memory_bytes,
                (row.username or "").lower(),
                _notes(row),
            )[col]
        if role == Qt.ItemDataRole.FontRole and (
            (col == self.COL_CPU and row.high_cpu) or (col == self.COL_MEMORY and row.high_memory)
        ):
            return self._bold
        if role == Qt.ItemDataRole.TextAlignmentRole and col in (
            self.COL_PID,
            self.COL_CPU,
            self.COL_MEMORY,
        ):
            return int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        if role == Qt.ItemDataRole.ToolTipRole and col == self.COL_NOTES:
            return PROTECTION_REASONS[row.protection] or None
        return None


class ProcessesPage(QWidget):
    def __init__(
        self,
        manager: ProcessManager,
        reveal: Callable[[Path], None] | None = None,
        auto_refresh: bool = True,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._manager = manager
        self._reveal = reveal
        self._task: Task | None = None
        self.confirm: Callable[[str], bool] = self._confirm_dialog
        self.notify: Callable[[str], None] = self._message_dialog

        layout = QVBoxLayout(self)
        layout.setContentsMargins(32, 28, 32, 28)
        layout.setSpacing(14)
        layout.addWidget(named(QLabel("Processos"), "PageTitle"))
        intro = named(
            QLabel(
                "Programas e serviços em execução, atualizados a cada 3 segundos. Em negrito, "
                f"consumo alto: CPU acima de {HIGH_CPU_PERCENT:.0f}% do processador inteiro "
                f"ou memória acima de {HIGH_MEMORY_PERCENT:.0f}% da RAM. Processos "
                "essenciais do Windows e de segurança não podem ser encerrados aqui."
            ),
            "Muted",
        )
        intro.setWordWrap(True)
        layout.addWidget(intro)

        top = QHBoxLayout()
        self.filter = QLineEdit()
        self.filter.setPlaceholderText("Filtrar por nome, PID ou usuário")
        self.filter.setClearButtonEnabled(True)
        self.status = named(QLabel(""), "Muted")
        top.addWidget(self.filter, 1)
        top.addWidget(self.status)
        layout.addLayout(top)

        self.model = ProcessTableModel()
        self.proxy = QSortFilterProxyModel(self)
        self.proxy.setSourceModel(self.model)
        self.proxy.setSortRole(SORT_ROLE)
        self.proxy.setFilterCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self.proxy.setFilterKeyColumn(-1)
        self.filter.textChanged.connect(self.proxy.setFilterFixedString)

        self.view = QTableView()
        self.view.setModel(self.proxy)
        self.view.setSortingEnabled(True)
        self.view.sortByColumn(ProcessTableModel.COL_CPU, Qt.SortOrder.DescendingOrder)
        self.view.verticalHeader().setVisible(False)
        self.view.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.view.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.view.setAlternatingRowColors(True)
        header = self.view.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(ProcessTableModel.COL_NOTES, QHeaderView.ResizeMode.Stretch)
        self.view.selectionModel().selectionChanged.connect(self._update_details)
        layout.addWidget(self.view, 1)

        self.details = Card()
        self.details_title = named(QLabel("Selecione um processo"), "CardTitle")
        self.details_text = QLabel("")
        self.details_text.setWordWrap(True)
        self.details_text.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.details.body.addWidget(self.details_title)
        self.details.body.addWidget(self.details_text)
        buttons = QHBoxLayout()
        self.end_btn = named(QPushButton("Encerrar processo"), "Primary")
        self.end_btn.clicked.connect(self.terminate_selected)
        self.reveal_btn = QPushButton("Abrir local do arquivo")
        self.reveal_btn.clicked.connect(self._reveal_selected)
        buttons.addWidget(self.end_btn)
        buttons.addWidget(self.reveal_btn)
        buttons.addStretch(1)
        self.details.body.addLayout(buttons)
        layout.addWidget(self.details)

        self.timer = QTimer(self)
        self.timer.setInterval(REFRESH_MS)
        self.timer.timeout.connect(self.refresh)
        self._auto = auto_refresh
        self._selected_pid: tuple[int, float] | None = None
        self._update_details()

    # --- Atualização -------------------------------------------------------------------

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        if self._auto:
            self.refresh()
            self.timer.start()

    def hideEvent(self, event: QHideEvent) -> None:
        super().hideEvent(event)
        self.timer.stop()  # sem consumo quando a página não está visível

    def refresh(self) -> None:
        if self._task is not None:
            return
        task = Task(lambda _p, _c: self._manager.snapshot())
        task.signals.finished.connect(self.set_rows)
        task.signals.failed.connect(self._on_failed)
        self._task = task
        start(task)

    def _on_failed(self, message: str) -> None:
        self._task = None
        self.status.setText(f"Erro ao ler os processos: {message}")

    def load_now(self) -> None:
        self.set_rows(self._manager.snapshot())

    def set_rows(self, rows: list[ProcessRow]) -> None:
        self._task = None
        keep = self._selected_pid
        self.model.set_rows(rows)
        self.status.setText(f"{len(rows)} processos")
        if keep is not None:
            self.select_pid(*keep)
        self._update_details()

    # --- Seleção -----------------------------------------------------------------------

    def select_pid(self, pid: int, create_time: float | None = None) -> bool:
        for source_row, row in enumerate(self.model.rows):
            if row.pid == pid and (create_time is None or row.create_time == create_time):
                index = self.proxy.mapFromSource(self.model.index(source_row, 0))
                if index.isValid():
                    self.view.selectRow(index.row())
                    return True
        return False

    def selected_row(self) -> ProcessRow | None:
        rows = self.view.selectionModel().selectedRows()
        if not rows:
            return None
        source = self.proxy.mapToSource(rows[0])
        return self.model.rows[source.row()] if source.isValid() else None

    def _update_details(self) -> None:
        row = self.selected_row()
        self._selected_pid = (row.pid, row.create_time) if row else None
        self.end_btn.setEnabled(row is not None and row.can_terminate)
        self.reveal_btn.setEnabled(row is not None and bool(row.exe) and self._reveal is not None)
        if row is None:
            self.details_title.setText("Selecione um processo")
            self.details_text.setText("")
            return
        started = (
            datetime.fromtimestamp(row.create_time).strftime("%d/%m/%Y %H:%M:%S")
            if row.create_time
            else "desconhecido"
        )
        lines = [
            f"PID {row.pid} · {row.threads} threads · iniciado em {started}",
            f"CPU {row.cpu_percent:.1f}% · memória {format_bytes(row.memory_bytes)} "
            f"({row.memory_percent:.1f}% da RAM)",
            f"Arquivo: {row.exe or 'sem acesso (processo do sistema ou de outro usuário)'}",
            f"Usuário: {row.username or 'sem acesso'}",
        ]
        reason = PROTECTION_REASONS[row.protection]
        if reason:
            lines.append(("Não pode ser encerrado: " if not row.can_terminate else "") + reason)
        self.details_title.setText(row.name)
        self.details_text.setText("\n".join(lines))

    # --- Ações -------------------------------------------------------------------------

    def terminate_selected(self) -> None:
        row = self.selected_row()
        if row is None or not row.can_terminate:
            return
        text = (
            f"Encerrar “{row.name}” (PID {row.pid})?\n\n"
            "O programa será fechado como se você o fechasse normalmente. Trabalho não "
            "salvo nele pode ser perdido."
        )
        if row.protection is ProcessProtection.WARN:
            text += "\n\n" + PROTECTION_REASONS[row.protection]
        if not self.confirm(text):
            return
        try:
            result = self._manager.terminate(row)
        except (ProtectedProcessError, PermissionError) as exc:
            self.notify(f"{exc}\n\nNada foi alterado.")
            return
        except OSError as exc:
            self.notify(f"Não foi possível encerrar: {exc}")
            return
        messages = {
            TerminateResult.TERMINATED: f"“{row.name}” foi encerrado.",
            TerminateResult.STILL_RUNNING: f"“{row.name}” recebeu o pedido mas ainda não "
            "fechou. Ele pode estar salvando dados; aguarde ou feche pela janela dele.",
            TerminateResult.ALREADY_GONE: f"“{row.name}” já tinha sido fechado. Nada foi alterado.",
        }
        self.status.setText(messages[result])
        if self._auto:
            self.refresh()

    def _reveal_selected(self) -> None:
        row = self.selected_row()
        if row is None or not row.exe or self._reveal is None:
            return
        try:
            self._reveal(Path(row.exe))
        except OSError:
            self.notify("O arquivo não foi encontrado no local indicado.")

    def _confirm_dialog(self, text: str) -> bool:
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Warning)
        box.setWindowTitle("Confirmar encerramento")
        box.setText(text)
        yes = box.addButton("Encerrar", QMessageBox.ButtonRole.AcceptRole)
        box.addButton("Cancelar", QMessageBox.ButtonRole.RejectRole)
        box.exec()
        return box.clickedButton() is yes

    def _message_dialog(self, text: str) -> None:
        QMessageBox.information(self, "Processos", text)
