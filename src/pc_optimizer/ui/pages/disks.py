"""Página Discos: discos físicos, unidades, saúde, TRIM e otimização segura."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import Qt
from PySide6.QtGui import QShowEvent
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from pc_optimizer.core.elevation import SPECS, Operation, OperationResult
from pc_optimizer.modules.disks.info import (
    MediaType,
    StorageSnapshot,
    Volume,
    optimization_for,
)
from pc_optimizer.modules.disks.reliability import DiskReliability, from_json
from pc_optimizer.ui.elevated import ElevatedController, Runner
from pc_optimizer.ui.widgets import Card, named
from pc_optimizer.ui.worker import Task, start
from pc_optimizer.utils.formatting import format_bytes


def _table(headers: list[str]) -> QTableWidget:
    table = QTableWidget(0, len(headers))
    table.setHorizontalHeaderLabels(headers)
    table.verticalHeader().setVisible(False)
    table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
    table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    table.setAlternatingRowColors(True)
    header = table.horizontalHeader()
    header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
    header.setStretchLastSection(True)
    return table


class DisksPage(QWidget):
    def __init__(
        self,
        read: Callable[[], StorageSnapshot],
        runner: Runner,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._read = read
        self._task: Task | None = None
        self._loaded = False
        self.snapshot: StorageSnapshot | None = None
        self.elevated = ElevatedController(runner, self)
        self.elevated.busy_changed.connect(self._on_elevated_busy)
        self._show_dialog = self.elevated.show_result
        self.elevated.show_result = self._on_result
        self.reliability: dict[int, DiskReliability] = {}
        self._smart_read = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(32, 28, 32, 28)
        layout.setSpacing(12)
        layout.addWidget(named(QLabel("Discos"), "PageTitle"))
        intro = named(
            QLabel(
                "Saúde e tipo de cada disco, segundo o Windows. SSD nunca é desfragmentado: "
                "para SSD a otimização é o TRIM. O Windows já otimiza as unidades "
                "automaticamente toda semana; use os botões abaixo só se quiser rodar agora."
            ),
            "Muted",
        )
        intro.setWordWrap(True)
        layout.addWidget(intro)

        top = QHBoxLayout()
        self.refresh_btn = QPushButton("Atualizar")
        self.refresh_btn.clicked.connect(self.refresh)
        self.smart_btn = QPushButton("Ler dados SMART (temperatura e desgaste)")
        self.smart_btn.setToolTip(SPECS[Operation.DISK_RELIABILITY].description)
        self.smart_btn.clicked.connect(lambda: self.elevated.request(Operation.DISK_RELIABILITY))
        self.status = named(QLabel(""), "Muted")
        top.addWidget(self.refresh_btn)
        top.addWidget(self.smart_btn)
        top.addWidget(self.status, 1)
        layout.addLayout(top)

        layout.addWidget(named(QLabel("Discos físicos"), "SectionTitle"))
        self.disks = _table(
            ["Disco", "Tipo", "Conexão", "Tamanho", "Saúde", "Temperatura", "Desgaste",
             "Horas ligado", "SMART"]
        )  # fmt: skip
        self.disks.setMaximumHeight(170)
        layout.addWidget(self.disks)

        layout.addWidget(named(QLabel("Unidades"), "SectionTitle"))
        self.volumes = _table(["Unidade", "Nome", "Sistema", "Tamanho", "Livre", "Tipo", "Saúde"])
        self.volumes.itemSelectionChanged.connect(self._update_actions)
        layout.addWidget(self.volumes, 1)

        actions = Card()
        self.selection_label = named(QLabel("Selecione uma unidade"), "CardTitle")
        self.action_hint = QLabel("")
        self.action_hint.setWordWrap(True)
        actions.body.addWidget(self.selection_label)
        actions.body.addWidget(self.action_hint)
        row = QHBoxLayout()
        self.analyze_btn = QPushButton("Analisar fragmentação")
        self.analyze_btn.clicked.connect(lambda: self._request(Operation.DISK_ANALYZE))
        self.optimize_btn = named(QPushButton("Otimizar"), "Primary")
        self.optimize_btn.clicked.connect(self.optimize_selected)
        self.check_btn = QPushButton("Verificar erros (só leitura)")
        self.check_btn.clicked.connect(lambda: self._request(Operation.CHKDSK_READONLY))
        for button in (self.analyze_btn, self.optimize_btn, self.check_btn):
            row.addWidget(button)
        row.addStretch(1)
        actions.body.addLayout(row)
        self.elevated_status = named(QLabel(""), "Muted")
        actions.body.addWidget(self.elevated_status)
        layout.addWidget(actions)
        self._update_actions()

    # --- Leitura -----------------------------------------------------------------------

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        if not self._loaded and self._task is None:
            self.refresh()

    def refresh(self) -> None:
        if self._task is not None:
            return
        self.refresh_btn.setEnabled(False)
        self.status.setText("Lendo discos…")
        task = Task(lambda _p, _c: self._read())
        task.signals.finished.connect(self.show_snapshot)
        task.signals.failed.connect(self._on_failed)
        self._task = task
        start(task)

    def load_now(self) -> None:
        self.show_snapshot(self._read())

    def _on_failed(self, message: str) -> None:
        self._task = None
        self.refresh_btn.setEnabled(True)
        self.status.setText(f"Não foi possível ler os discos: {message}")

    def show_snapshot(self, snap: StorageSnapshot) -> None:
        self._task = None
        self._loaded = True
        self.refresh_btn.setEnabled(True)
        self.snapshot = snap
        self.disks.setRowCount(len(snap.disks))
        self._fill_disks()
        self.volumes.setRowCount(len(snap.volumes))
        for r, vol in enumerate(snap.volumes):
            cells = (
                vol.letter,
                vol.label or "—",
                vol.filesystem or "—",
                format_bytes(vol.size),
                f"{format_bytes(vol.free)} ({100 - vol.used_percent:.0f}%)",
                snap.media_of(vol).label,
                vol.health.label,
            )
            for c, text in enumerate(cells):
                item = QTableWidgetItem(text)
                item.setData(Qt.ItemDataRole.UserRole, vol.letter)
                self.volumes.setItem(r, c, item)
        trim = {True: "ativado", False: "desativado", None: "não foi possível ler"}[snap.trim]
        self.status.setText(f"{len(snap.disks)} disco(s), {len(snap.volumes)} unidade(s) · "
                            f"TRIM: {trim}")  # fmt: skip
        if snap.volumes and not self.volumes.selectionModel().hasSelection():
            self.volumes.selectRow(0)
        self._update_actions()

    def _fill_disks(self) -> None:
        if self.snapshot is None:
            return
        self.disks.setRowCount(len(self.snapshot.disks))
        for r, disk in enumerate(self.snapshot.disks):
            rel = self.reliability.get(disk.number)
            smart = "Não informado pelo disco" if self._smart_read else "Ler com o botão acima"
            temp = wear = hours = "—"
            if rel is not None:
                _status, reasons = rel.evaluate()
                smart = "; ".join(reasons) if reasons else "Sem alertas"
                temp = f"{rel.temperature} °C" if rel.temperature is not None else "não informa"
                wear = f"{rel.wear}%" if rel.wear is not None else "não informa"
                hours = (f"{rel.power_on_hours:,}".replace(",", ".")
                         if rel.power_on_hours is not None else "não informa")  # fmt: skip
            cells = (disk.name, disk.media.label, disk.bus, format_bytes(disk.size),
                     disk.health.label, temp, wear, hours, smart)  # fmt: skip
            for c, text in enumerate(cells):
                item = QTableWidgetItem(text)
                item.setToolTip(text)
                self.disks.setItem(r, c, item)

    def _on_result(self, result: OperationResult) -> None:
        if result.operation != Operation.DISK_RELIABILITY:
            self._show_dialog(result)
            return
        if not result.ok:
            self.elevated.notify(result.summary())
            return
        try:
            self.reliability = {r.device_id: r for r in from_json(result.output)}
            self._smart_read = True
        except (ValueError, TypeError) as exc:
            self.elevated.notify(f"Resposta inesperada do Windows: {exc}")
            return
        if not self.reliability:
            self.elevated.notify("Os discos não informaram contadores SMART ao Windows.")
        self._fill_disks()

    # --- Seleção e ações ---------------------------------------------------------------

    def select_letter(self, letter: str) -> None:
        for row in range(self.volumes.rowCount()):
            item = self.volumes.item(row, 0)
            if item is not None and item.data(Qt.ItemDataRole.UserRole) == letter:
                self.volumes.selectRow(row)
                return

    def selected_volume(self) -> Volume | None:
        if self.snapshot is None:
            return None
        rows = self.volumes.selectionModel().selectedRows()
        if not rows:
            return None
        item = self.volumes.item(rows[0].row(), 0)
        letter = item.data(Qt.ItemDataRole.UserRole) if item else None
        return next((v for v in self.snapshot.volumes if v.letter == letter), None)

    def selected_media(self) -> MediaType:
        vol = self.selected_volume()
        if vol is None or self.snapshot is None:
            return MediaType.UNKNOWN
        return self.snapshot.media_of(vol)

    def _update_actions(self) -> None:
        vol = self.selected_volume()
        busy = self.elevated.busy
        has = vol is not None and not busy
        self.analyze_btn.setEnabled(has)
        self.check_btn.setEnabled(has)
        media = self.selected_media()
        op = optimization_for(media)
        self.optimize_btn.setEnabled(has and op is not None)
        if vol is None:
            self.selection_label.setText("Selecione uma unidade")
            self.action_hint.setText("")
            self.optimize_btn.setText("Otimizar")
            return
        self.selection_label.setText(f"Unidade {vol.letter} ({media.label})")
        if op is Operation.DISK_RETRIM:
            self.optimize_btn.setText("Otimizar SSD (TRIM)")
            hint = "SSD: a otimização é o TRIM. Desfragmentação não é oferecida para SSD."
        elif op is Operation.DISK_DEFRAG_HDD:
            self.optimize_btn.setText("Desfragmentar HD")
            hint = "HD: a desfragmentação reorganiza os arquivos e pode levar horas."
        else:
            self.optimize_btn.setText("Otimizar")
            hint = (
                "O tipo desta unidade não foi identificado com segurança, então nenhuma "
                "otimização é oferecida."
            )
        self.action_hint.setText(hint + " Todas as ações pedem confirmação de administrador.")

    def optimize_selected(self) -> None:
        op = optimization_for(self.selected_media())
        if op is not None:
            self._request(op)

    def _request(self, op: Operation) -> None:
        vol = self.selected_volume()
        if vol is not None:
            self.elevated.request(op, vol.letter)

    def _on_elevated_busy(self, busy: bool, text: str) -> None:
        self.elevated_status.setText(f"Em andamento: {text}…" if busy else text)
        self.refresh_btn.setEnabled(not busy)
        self.smart_btn.setEnabled(not busy)
        self._update_actions()
