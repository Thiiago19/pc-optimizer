"""Seção de Histórico (em Configurações): operações feitas e desfazer."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import Qt
from PySide6.QtGui import QShowEvent
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
)

from pc_optimizer.modules.history.service import HistoryEntry, HistoryService
from pc_optimizer.ui.widgets import Card, named


class HistoryCard(Card):
    def __init__(self, service: HistoryService) -> None:
        super().__init__()
        self._service = service
        self.entries: list[HistoryEntry] = []
        self.confirm: Callable[[str], bool] = self._confirm_dialog
        self.notify: Callable[[str], None] = self._message

        self.body.addWidget(named(QLabel("Histórico de operações"), "SectionTitle"))
        note = named(
            QLabel(
                "Tudo o que o PC Optimizer alterou fica registrado aqui. Mudanças de "
                "inicialização e de plano de energia podem ser desfeitas; arquivos enviados "
                "à Lixeira são restaurados pela própria Lixeira."
            ),
            "Muted",
        )
        note.setWordWrap(True)
        self.body.addWidget(note)
        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["Quando", "Operação", "Detalhes"])
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setMinimumHeight(220)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        header.setStretchLastSection(True)
        self.table.itemSelectionChanged.connect(self._update_buttons)
        self.body.addWidget(self.table)
        row = QHBoxLayout()
        self.refresh_btn = QPushButton("Atualizar")
        self.refresh_btn.clicked.connect(self.refresh)
        self.undo_btn = QPushButton("Desfazer")
        self.undo_btn.clicked.connect(self.undo_selected)
        row.addWidget(self.refresh_btn)
        row.addWidget(self.undo_btn)
        row.addStretch(1)
        self.body.addLayout(row)
        self._update_buttons()

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        self.refresh()

    def refresh(self) -> None:
        self.entries = self._service.entries()
        self.table.setRowCount(len(self.entries))
        for r, entry in enumerate(self.entries):
            when = entry.at.strftime("%d/%m/%Y %H:%M") if entry.at else "—"
            for c, text in enumerate((when, entry.title, entry.detail)):
                item = QTableWidgetItem(text)
                item.setToolTip(text)
                item.setData(Qt.ItemDataRole.UserRole, r)
                self.table.setItem(r, c, item)
        self._update_buttons()

    def selected(self) -> HistoryEntry | None:
        rows = self.table.selectionModel().selectedRows()
        return self.entries[rows[0].row()] if rows else None

    def _update_buttons(self) -> None:
        entry = self.selected()
        self.undo_btn.setEnabled(entry is not None and self._service.can_undo(entry))

    def undo_selected(self) -> None:
        entry = self.selected()
        if entry is None or not self._service.can_undo(entry):
            return
        if not self.confirm(f"Desfazer “{entry.title}”?"):
            return
        try:
            what = self._service.undo(entry)
        except PermissionError:
            self.notify("O Windows negou a alteração; ela exige o app como administrador.")
            return
        except (OSError, LookupError, ValueError) as exc:
            self.notify(f"Não foi possível desfazer: {exc}")
            return
        self.notify(f"Feito: {what}.")
        self.refresh()

    def _confirm_dialog(self, text: str) -> bool:
        answer = QMessageBox.question(self, "Confirmar", text)
        return answer == QMessageBox.StandardButton.Yes

    def _message(self, text: str) -> None:
        QMessageBox.information(self, "Histórico", text)
