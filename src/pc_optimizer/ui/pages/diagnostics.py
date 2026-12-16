"""Página Diagnóstico: verificações somente leitura e verificações do Windows."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QProgressBar,
    QPushButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from pc_optimizer.core.elevation import SPECS, Operation
from pc_optimizer.modules.dashboard.health import Status
from pc_optimizer.modules.diagnostics.checks import DiagnosticsService, Finding
from pc_optimizer.ui.elevated import ElevatedController, Runner
from pc_optimizer.ui.widgets import Card, named
from pc_optimizer.ui.worker import Task, start

VERIFY_OPS = (Operation.DISM_CHECK, Operation.DISM_SCAN, Operation.SFC_VERIFY)
REPAIR_OPS = (Operation.SFC_REPAIR, Operation.DISM_REPAIR)


class DiagnosticsPage(QWidget):
    COL_TITLE, COL_STATUS, COL_VALUE = range(3)

    def __init__(
        self, service: DiagnosticsService, runner: Runner, parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self._service = service
        self._task: Task | None = None
        self.findings: list[Finding] = []
        self.elevated = ElevatedController(runner, self)
        self.elevated.busy_changed.connect(self._on_elevated_busy)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(32, 28, 32, 28)
        layout.setSpacing(14)
        layout.addWidget(named(QLabel("Diagnóstico"), "PageTitle"))
        intro = named(
            QLabel(
                "Verifica o estado do Windows com critérios objetivos. O diagnóstico só lê "
                "informações: nada é alterado e nenhum reparo é feito sem você pedir."
            ),
            "Muted",
        )
        intro.setWordWrap(True)
        layout.addWidget(intro)

        actions = QHBoxLayout()
        self.run_btn = named(QPushButton("Executar diagnóstico"), "Primary")
        self.run_btn.clicked.connect(self.run_checks)
        self.status = named(QLabel(""), "Muted")
        self.progress = QProgressBar()
        self.progress.setRange(0, 0)
        self.progress.setTextVisible(False)
        self.progress.setVisible(False)
        actions.addWidget(self.run_btn)
        actions.addWidget(self.status, 1)
        layout.addLayout(actions)
        layout.addWidget(self.progress)

        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["Verificação", "Situação", "Resultado"])
        self.tree.setRootIsDecorated(False)
        self.tree.setAlternatingRowColors(True)
        header = self.tree.header()
        header.setSectionResizeMode(self.COL_TITLE, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(self.COL_STATUS, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(self.COL_VALUE, QHeaderView.ResizeMode.Stretch)
        self.tree.currentItemChanged.connect(self._show_details)
        layout.addWidget(self.tree, 1)

        self.details = named(QLabel("Selecione uma verificação para ver critério e orientação."),
                             "Muted")  # fmt: skip
        self.details.setWordWrap(True)
        layout.addWidget(self.details)

        windows = Card()
        windows.body.addWidget(named(QLabel("Integridade do Windows"), "SectionTitle"))
        note = named(
            QLabel(
                "Usam as ferramentas do próprio Windows (SFC e DISM) e pedem confirmação de "
                "administrador. Verifique primeiro; repare só se a verificação apontar "
                "problema."
            ),
            "Muted",
        )
        note.setWordWrap(True)
        windows.body.addWidget(note)
        grid = QGridLayout()
        self.op_buttons: dict[Operation, QPushButton] = {}
        for col, op in enumerate(VERIFY_OPS):
            self._add_op_button(grid, 0, col, op)
        for col, op in enumerate(REPAIR_OPS):
            self._add_op_button(grid, 1, col, op)
        windows.body.addLayout(grid)
        self.elevated_status = named(QLabel(""), "Muted")
        windows.body.addWidget(self.elevated_status)
        layout.addWidget(windows)

    def _add_op_button(self, grid: QGridLayout, row: int, col: int, op: Operation) -> None:
        button = QPushButton(SPECS[op].label)
        button.setToolTip(SPECS[op].description)
        button.clicked.connect(lambda _checked=False, o=op: self.elevated.request(o))
        grid.addWidget(button, row, col)
        self.op_buttons[op] = button

    # --- Verificações somente leitura --------------------------------------------------

    def run_checks(self) -> None:
        if self._task is not None:
            return
        self.run_btn.setEnabled(False)
        self.progress.setVisible(True)
        self.status.setText("Verificando… nada está sendo alterado.")
        task = Task(lambda _p, _c: self._service.run())
        task.signals.finished.connect(self.show_findings)
        task.signals.failed.connect(self._on_failed)
        self._task = task
        start(task)

    def run_now(self) -> None:
        self.show_findings(self._service.run())

    def show_findings(self, findings: list[Finding]) -> None:
        self._task = None
        self.run_btn.setEnabled(True)
        self.progress.setVisible(False)
        self.findings = findings
        self.tree.clear()
        # Piores primeiro; "não verificado" por último.
        ranked = sorted(findings, key=lambda f: -1 if f.status is None else int(f.status),
                        reverse=True)  # fmt: skip
        for finding in ranked:
            item = QTreeWidgetItem([finding.title, finding.status_label, finding.value])
            item.setData(0, Qt.ItemDataRole.UserRole, finding.key)
            item.setToolTip(self.COL_VALUE, finding.value)
            self.tree.addTopLevelItem(item)
        problems = [f for f in findings if f.status not in (Status.OK, None)]
        unknown = [f for f in findings if f.status is None]
        text = (
            f"{len(problems)} ponto(s) para revisar"
            if problems
            else "Nenhum problema encontrado nas verificações feitas"
        )
        if unknown:
            text += f" · {len(unknown)} não verificado(s)"
        self.status.setText(text)

    def _on_failed(self, message: str) -> None:
        self._task = None
        self.run_btn.setEnabled(True)
        self.progress.setVisible(False)
        self.status.setText(f"Erro no diagnóstico: {message}")

    def _show_details(self, item: QTreeWidgetItem | None, _prev: object = None) -> None:
        if item is None:
            return
        key = item.data(0, Qt.ItemDataRole.UserRole)
        finding = next((f for f in self.findings if f.key == key), None)
        if finding is None:
            return
        parts = []
        if finding.criterion:
            parts.append(f"Critério: {finding.criterion}.")
        if finding.advice:
            parts.append(f"O que fazer: {finding.advice}")
        self.details.setText(" ".join(parts) or finding.value)

    # --- Operações elevadas ------------------------------------------------------------

    def _on_elevated_busy(self, busy: bool, text: str) -> None:
        for button in self.op_buttons.values():
            button.setEnabled(not busy)
        self.elevated_status.setText(f"Em andamento: {text}…" if busy else text)
