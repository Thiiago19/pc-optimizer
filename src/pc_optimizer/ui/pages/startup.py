"""Página Inicialização: lista, detalhes, desativar e reativar com segurança."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from pc_optimizer.modules.startup.manager import StartupEntry, StartupManager
from pc_optimizer.ui.widgets import Card, named
from pc_optimizer.ui.worker import Task, start


def enabled_count(entries: list[StartupEntry]) -> int:
    return sum(1 for e in entries if e.counts_as_startup)


class StartupPage(QWidget):
    COL_NAME, COL_STATUS, COL_COMPANY, COL_SOURCE, COL_COMMAND = range(5)
    count_changed = Signal(object)  # int | None

    def __init__(
        self,
        manager: StartupManager,
        reveal: Callable[[Path], None] | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._manager = manager
        self._reveal = reveal
        self.entries: list[StartupEntry] = []
        self._task: Task | None = None
        self._loaded = False
        self._sorted_once = False
        # Substituíveis em testes.
        self.confirm: Callable[[str], bool] = self._confirm_dialog
        self.notify: Callable[[str], None] = self._message_dialog

        layout = QVBoxLayout(self)
        layout.setContentsMargins(32, 28, 32, 28)
        layout.setSpacing(14)
        layout.addWidget(named(QLabel("Inicialização"), "PageTitle"))
        intro = named(
            QLabel(
                "Programas que abrem sozinhos ao entrar no Windows. Desativar não apaga "
                "nada: usa o mesmo mecanismo do Gerenciador de Tarefas e pode ser revertido "
                "a qualquer momento. Antes de cada mudança o valor anterior é salvo."
            ),
            "Muted",
        )
        intro.setWordWrap(True)
        layout.addWidget(intro)

        actions = QHBoxLayout()
        self.refresh_btn = QPushButton("Atualizar lista")
        self.refresh_btn.clicked.connect(self.refresh)
        self.status = named(QLabel(""), "Muted")
        actions.addWidget(self.refresh_btn)
        actions.addWidget(self.status, 1)
        layout.addLayout(actions)

        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["Nome", "Status", "Fabricante", "Origem", "Comando"])
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        self.table.setSortingEnabled(True)
        header = self.table.horizontalHeader()
        for col in (self.COL_NAME, self.COL_STATUS, self.COL_COMPANY, self.COL_SOURCE):
            header.setSectionResizeMode(col, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(self.COL_COMMAND, QHeaderView.ResizeMode.Stretch)
        self.table.itemSelectionChanged.connect(self._on_selection)
        layout.addWidget(self.table, 1)

        self.details = Card()
        self.details_title = named(QLabel("Selecione um item para ver os detalhes"), "CardTitle")
        self.details_text = QLabel("")
        self.details_text.setWordWrap(True)
        self.details_text.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.details.body.addWidget(self.details_title)
        self.details.body.addWidget(self.details_text)
        buttons = QHBoxLayout()
        self.toggle_btn = named(QPushButton("Desativar"), "Primary")
        self.toggle_btn.clicked.connect(self.toggle_selected)
        self.reveal_btn = QPushButton("Abrir local do arquivo")
        self.reveal_btn.clicked.connect(self._reveal_selected)
        buttons.addWidget(self.toggle_btn)
        buttons.addWidget(self.reveal_btn)
        buttons.addStretch(1)
        self.details.body.addLayout(buttons)
        layout.addWidget(self.details)
        self._update_details()

    # --- Carregamento ------------------------------------------------------------------

    def showEvent(self, event: object) -> None:
        super().showEvent(event)  # type: ignore[arg-type]
        if not self._loaded and self._task is None:
            self.refresh()

    def refresh(self) -> None:
        if self._task is not None:
            return
        self.refresh_btn.setEnabled(False)
        self.status.setText("Lendo Registro, pastas Inicializar e tarefas agendadas…")
        task = Task(lambda _progress, _cancel: self._manager.scan())
        task.signals.finished.connect(self._on_loaded)
        task.signals.failed.connect(self._on_failed)
        self._task = task
        start(task)

    def load_now(self) -> None:
        """Versão síncrona (testes e primeira contagem)."""
        self._on_loaded(self._manager.scan())

    def _on_loaded(self, entries: list[StartupEntry]) -> None:
        self._task = None
        self._loaded = True
        self.refresh_btn.setEnabled(True)
        selected = self.selected_entry()
        self.entries = entries
        self._populate(selected.key if selected else None)
        count = enabled_count(entries)
        self.status.setText(f"{len(entries)} itens encontrados · {count} ativos na inicialização")
        self.count_changed.emit(count)

    def _on_failed(self, message: str) -> None:
        self._task = None
        self.refresh_btn.setEnabled(True)
        self.status.setText(f"Erro ao ler a inicialização: {message}")
        self.count_changed.emit(None)

    def _populate(self, keep_key: str | None) -> None:
        self.table.setSortingEnabled(False)
        self.table.setRowCount(len(self.entries))
        for row, entry in enumerate(self.entries):
            status = "Ativo" if entry.enabled else "Desativado"
            if entry.locked_reason:
                status += " (somente leitura)"
            cells = (
                entry.name,
                status,
                entry.details.company or "Desconhecido",
                entry.source.label,
                entry.command,
            )
            for col, text in enumerate(cells):
                item = QTableWidgetItem(text)
                item.setData(Qt.ItemDataRole.UserRole, entry.key)
                item.setToolTip(text)
                self.table.setItem(row, col, item)
        self.table.setSortingEnabled(True)
        if not self._sorted_once:
            self.table.sortByColumn(self.COL_NAME, Qt.SortOrder.AscendingOrder)
            self._sorted_once = True
        if keep_key is not None:
            self.select_key(keep_key)
        self._update_details()

    # --- Seleção e detalhes ------------------------------------------------------------

    def select_key(self, key: str) -> None:
        for row in range(self.table.rowCount()):
            item = self.table.item(row, 0)
            if item is not None and item.data(Qt.ItemDataRole.UserRole) == key:
                self.table.selectRow(row)
                return

    def selected_entry(self) -> StartupEntry | None:
        rows = self.table.selectionModel().selectedRows() if self.table.selectionModel() else []
        if not rows:
            return None
        item = self.table.item(rows[0].row(), 0)
        key = item.data(Qt.ItemDataRole.UserRole) if item else None
        return next((e for e in self.entries if e.key == key), None)

    def _on_selection(self) -> None:
        self._update_details()

    def _update_details(self) -> None:
        entry = self.selected_entry()
        self.toggle_btn.setEnabled(entry is not None and entry.can_change)
        self.reveal_btn.setEnabled(
            entry is not None and entry.executable is not None and self._reveal is not None
        )
        if entry is None:
            self.details_title.setText("Selecione um item para ver os detalhes")
            self.details_text.setText("")
            self.toggle_btn.setText("Desativar")
            return
        self.toggle_btn.setText("Desativar" if entry.enabled else "Reativar")
        lines = [
            f"Status: {'ativo' if entry.enabled else 'desativado'}",
            f"Descrição: {entry.details.description or 'não informada pelo arquivo'}",
            f"Fabricante: {entry.details.company or 'não informado pelo arquivo'}",
            f"Versão: {entry.details.version or 'não informada'}",
            f"Executável: {entry.executable or 'não identificado'}",
            f"Comando completo: {entry.command}",
            f"Onde está configurado: {entry.location}",
        ]
        if entry.source.needs_admin:
            lines.append("Alterar esta entrada exige abrir o app como administrador.")
        if entry.locked_reason:
            lines.append(f"Somente leitura: {entry.locked_reason}.")
        self.details_title.setText(entry.name)
        self.details_text.setText("\n".join(lines))

    # --- Ações -------------------------------------------------------------------------

    def toggle_selected(self) -> None:
        entry = self.selected_entry()
        if entry is None or not entry.can_change:
            return
        enable = not entry.enabled
        if not enable:
            text = (
                f"Desativar “{entry.name}” na inicialização?\n\n"
                "O programa continua instalado e pode ser aberto normalmente. Ele só "
                "deixa de abrir sozinho ao entrar no Windows. Você pode reativar aqui "
                "a qualquer momento."
            )
            if not self.confirm(text):
                return
        try:
            self._manager.set_enabled(entry, enable)
        except PermissionError:
            self.notify(
                "O Windows negou a alteração. Esta entrada vale para todos os usuários e "
                "só pode ser alterada com o PC Optimizer aberto como administrador. "
                "Nada foi modificado."
            )
            return
        except (OSError, ValueError) as exc:
            self.notify(f"Não foi possível alterar: {exc}. Nada foi modificado.")
            return
        self.load_now()
        self.select_key(entry.key)

    def _reveal_selected(self) -> None:
        entry = self.selected_entry()
        if entry is None or entry.executable is None or self._reveal is None:
            return
        try:
            self._reveal(Path(entry.executable))
        except OSError:
            self.notify("O arquivo não foi encontrado no local indicado.")

    def _confirm_dialog(self, text: str) -> bool:
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Question)
        box.setWindowTitle("Confirmar")
        box.setText(text)
        yes = box.addButton("Desativar", QMessageBox.ButtonRole.AcceptRole)
        box.addButton("Cancelar", QMessageBox.ButtonRole.RejectRole)
        box.exec()
        return box.clickedButton() is yes

    def _message_dialog(self, text: str) -> None:
        QMessageBox.information(self, "Inicialização", text)
