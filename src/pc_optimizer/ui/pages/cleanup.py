"""Página genérica de limpeza, usada por Limpeza e por Privacidade.

Fluxo: Analisar (só leitura) → revisar categorias e arquivos → confirmar →
o Guardião executa → relatório.
"""

from __future__ import annotations

import os
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from pc_optimizer.core.guardian import Outcome
from pc_optimizer.core.plan import Approval, DeleteMode
from pc_optimizer.core.privileges import is_admin
from pc_optimizer.modules.cleaner.categories import Category, CategoryKind
from pc_optimizer.modules.cleaner.engine import CleanupEngine, CleanupOutcome, ScanSession
from pc_optimizer.modules.cleaner.report import render_html, save_report
from pc_optimizer.ui.widgets import Card, named
from pc_optimizer.ui.worker import Task, start
from pc_optimizer.utils.formatting import format_bytes

MAX_FILE_ROWS = 5000


@dataclass
class CleanupDeps:
    engine: CleanupEngine
    reports_dir: Path


class FilesDialog(QDialog):
    """Lista os arquivos identificados em uma categoria, antes de qualquer remoção."""

    def __init__(self, title: str, paths: list[tuple[Path, int, int]], parent: QWidget) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"Arquivos identificados: {title}")
        self.resize(900, 560)
        layout = QVBoxLayout(self)
        rows = sorted(paths, key=lambda r: r[1], reverse=True)
        shown = rows[:MAX_FILE_ROWS]
        info = f"{len(rows)} arquivo(s), {format_bytes(sum(r[1] for r in rows))}."
        if len(rows) > len(shown):
            info += f" Mostrando os {len(shown)} maiores."
        layout.addWidget(named(QLabel(info), "Muted"))
        self.table = QTableWidget(len(shown), 3)
        self.table.setHorizontalHeaderLabels(["Arquivo", "Tamanho", "Modificado em"])
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.verticalHeader().setVisible(False)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for row, (path, size, mtime_ns) in enumerate(shown):
            self.table.setItem(row, 0, QTableWidgetItem(str(path)))
            size_item = QTableWidgetItem(format_bytes(size))
            size_item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self.table.setItem(row, 1, size_item)
            when = datetime.fromtimestamp(mtime_ns / 1e9).strftime("%d/%m/%Y %H:%M")
            self.table.setItem(row, 2, QTableWidgetItem(when))
        layout.addWidget(self.table)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        self.open_folder = buttons.addButton(
            "Abrir local do arquivo", QDialogButtonBox.ButtonRole.ActionRole
        )
        self.open_folder.clicked.connect(self._open_folder)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _open_folder(self) -> None:
        row = self.table.currentRow()
        if row < 0:
            return
        cell = self.table.item(row, 0)
        if cell is not None:
            folder = Path(cell.text()).parent
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))


class CleanupPage(QWidget):
    COL_NAME, COL_COUNT, COL_SIZE, COL_NOTES = range(4)

    def __init__(
        self,
        title: str,
        intro: str,
        deps: CleanupDeps,
        categories: Callable[[], list[Category]],
        report_prefix: str,
        notes: tuple[str, ...] = (),
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._title = title
        self._deps = deps
        self._build_categories = categories
        self._report_prefix = report_prefix
        self.session: ScanSession | None = None
        self.last_outcome: CleanupOutcome | None = None
        self.last_report: Path | None = None
        self._task: Task | None = None
        # Substituível em testes; na interface abre um diálogo de confirmação.
        self.confirm: Callable[[str], bool] = self._confirm_dialog

        layout = QVBoxLayout(self)
        layout.setContentsMargins(32, 28, 32, 28)
        layout.setSpacing(14)
        layout.addWidget(named(QLabel(title), "PageTitle"))
        intro_label = named(QLabel(intro), "Muted")
        intro_label.setWordWrap(True)
        layout.addWidget(intro_label)
        for note in notes:
            card = Card()
            label = QLabel(note)
            label.setWordWrap(True)
            card.body.addWidget(label)
            layout.addWidget(card)

        actions = QHBoxLayout()
        self.analyze_btn = named(QPushButton("Analisar"), "Primary")
        self.analyze_btn.clicked.connect(self.analyze)
        self.cancel_btn = QPushButton("Cancelar")
        self.cancel_btn.clicked.connect(self._cancel)
        self.cancel_btn.setVisible(False)
        self.progress = QProgressBar()
        self.progress.setTextVisible(False)
        self.progress.setVisible(False)
        self.status = named(QLabel("Nada é removido durante a análise."), "Muted")
        actions.addWidget(self.analyze_btn)
        actions.addWidget(self.cancel_btn)
        actions.addWidget(self.status, 1)
        layout.addLayout(actions)
        layout.addWidget(self.progress)

        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["Categoria", "Itens", "Tamanho", "Observações"])
        self.tree.setRootIsDecorated(False)
        self.tree.setAlternatingRowColors(True)
        header = self.tree.header()
        header.setSectionResizeMode(self.COL_NAME, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(self.COL_NOTES, QHeaderView.ResizeMode.Stretch)
        self.tree.itemChanged.connect(self._update_totals)
        self.tree.currentItemChanged.connect(self._update_buttons)
        layout.addWidget(self.tree, 1)

        self.total = named(QLabel(""), "SectionTitle")
        layout.addWidget(self.total)

        bottom = QHBoxLayout()
        self.view_btn = QPushButton("Ver arquivos da categoria")
        self.view_btn.clicked.connect(self.show_files)
        self.recycle = QCheckBox("Enviar arquivos para a Lixeira (recomendado, permite restaurar)")
        self.recycle.setChecked(True)
        self.clean_btn = named(QPushButton("Limpar selecionados"), "Primary")
        self.clean_btn.clicked.connect(self.clean)
        bottom.addWidget(self.view_btn)
        bottom.addWidget(self.recycle, 1)
        bottom.addWidget(self.clean_btn)
        layout.addLayout(bottom)

        self.result = Card()
        self.result_label = QLabel("")
        self.result_label.setWordWrap(True)
        self.report_btn = QPushButton("Abrir relatório")
        self.report_btn.clicked.connect(self._open_report)
        self.result.body.addWidget(self.result_label)
        self.result.body.addWidget(self.report_btn, 0, Qt.AlignmentFlag.AlignLeft)
        self.result.setVisible(False)
        layout.addWidget(self.result)

        self._populate(self._build_categories(), None)

    # --- Análise ---------------------------------------------------------------------

    def analyze(self) -> None:
        categories = self._build_categories()
        engine = self._deps.engine
        self._set_busy(True, "Analisando… nada está sendo removido.")
        self.result.setVisible(False)
        task = Task(lambda progress, cancel: engine.analyze(categories, cancel, progress))
        task.signals.progress.connect(self._on_progress)
        task.signals.finished.connect(self._on_analyzed)
        task.signals.failed.connect(self._on_failed)
        self._task = task
        start(task)

    def _on_analyzed(self, session: ScanSession) -> None:
        self.session = session
        self._set_busy(False, "Análise cancelada." if session.cancelled else "Análise concluída.")
        self._populate([r.category for r in session.results.values()], session)

    def _populate(self, categories: list[Category], session: ScanSession | None) -> None:
        self.tree.blockSignals(True)
        self.tree.clear()
        admin = is_admin()
        for cat in categories:
            item = QTreeWidgetItem()
            name = cat.title
            if cat.requires_admin and not admin:
                name += " (requer administrador)"
            item.setText(self.COL_NAME, name)
            item.setToolTip(self.COL_NAME, cat.description)
            item.setData(self.COL_NAME, Qt.ItemDataRole.UserRole, cat.key)
            result = session.results.get(cat.key) if session else None
            if result is None:
                item.setText(self.COL_COUNT, "—")
                item.setText(self.COL_SIZE, "—")
                item.setText(self.COL_NOTES, cat.description)
                item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsUserCheckable)
            else:
                item.setText(self.COL_COUNT, str(result.count))
                item.setText(self.COL_SIZE, format_bytes(result.bytes))
                notes = result.status_text() or cat.description
                item.setText(self.COL_NOTES, notes)
                item.setToolTip(self.COL_NOTES, f"{cat.description}\n\n{notes}")
                if result.available:
                    item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                    state = (
                        Qt.CheckState.Checked if cat.default_selected else Qt.CheckState.Unchecked
                    )
                    item.setCheckState(self.COL_NAME, state)
                else:
                    item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsUserCheckable)
            for col in (self.COL_COUNT, self.COL_SIZE):
                item.setTextAlignment(
                    col, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
                )
            self.tree.addTopLevelItem(item)
        self.tree.blockSignals(False)
        self._update_totals()
        self._update_buttons()

    # --- Seleção ---------------------------------------------------------------------

    def selected_keys(self) -> list[str]:
        keys = []
        for i in range(self.tree.topLevelItemCount()):
            item = self.tree.topLevelItem(i)
            if item is not None and item.checkState(self.COL_NAME) == Qt.CheckState.Checked:
                keys.append(str(item.data(self.COL_NAME, Qt.ItemDataRole.UserRole)))
        return keys

    def set_selected(self, keys: set[str]) -> None:
        for i in range(self.tree.topLevelItemCount()):
            item = self.tree.topLevelItem(i)
            if item is None or not item.flags() & Qt.ItemFlag.ItemIsUserCheckable:
                continue
            key = str(item.data(self.COL_NAME, Qt.ItemDataRole.UserRole))
            item.setCheckState(
                self.COL_NAME, Qt.CheckState.Checked if key in keys else Qt.CheckState.Unchecked
            )

    def _update_totals(self) -> None:
        if self.session is None:
            self.total.setText("Clique em Analisar para estimar o espaço recuperável.")
            return
        selected = sum(
            self.session.results[k].bytes for k in self.selected_keys() if k in self.session.results
        )
        self.total.setText(
            f"Espaço recuperável estimado: {format_bytes(self.session.total_bytes)} · "
            f"selecionado: {format_bytes(selected)}"
        )
        self._update_buttons()

    def _update_buttons(self) -> None:
        busy = self._task is not None
        self.clean_btn.setEnabled(not busy and bool(self.session) and bool(self.selected_keys()))
        current = self.tree.currentItem()
        has_files = False
        if current is not None and self.session is not None:
            key = str(current.data(self.COL_NAME, Qt.ItemDataRole.UserRole))
            result = self.session.results.get(key)
            has_files = bool(result and result.category.kind is CategoryKind.FILES and result.items)
        self.view_btn.setEnabled(not busy and has_files)

    def show_files(self) -> None:
        current = self.tree.currentItem()
        if current is None or self.session is None:
            return
        key = str(current.data(self.COL_NAME, Qt.ItemDataRole.UserRole))
        result = self.session.results.get(key)
        if result is None:
            return
        rows = [(i.path, i.size, i.mtime_ns) for i in result.items]
        FilesDialog(result.category.title, rows, self).exec()

    # --- Execução --------------------------------------------------------------------

    def confirmation_text(self, keys: list[str], mode: DeleteMode) -> str:
        assert self.session is not None  # noqa: S101
        lines = []
        irreversible = []
        for key in keys:
            r = self.session.results[key]
            lines.append(f"• {r.category.title}: {r.count} item(ns), {format_bytes(r.bytes)}")
            if r.category.kind is CategoryKind.RECYCLE_BIN:
                irreversible.append("esvaziar a Lixeira")
            if r.category.key == "browser_history":
                irreversible.append("o histórico de navegação removido não volta pelo navegador")
        if mode is DeleteMode.RECYCLE:
            dest = "Os arquivos vão para a Lixeira e podem ser restaurados por lá."
        else:
            dest = "Os arquivos serão excluídos definitivamente."
            irreversible.append("exclusão definitiva dos arquivos")
        text = "Será removido:\n" + "\n".join(lines) + f"\n\n{dest}"
        if irreversible:
            text += "\n\nNão pode ser desfeito: " + "; ".join(irreversible) + "."
        text += (
            "\n\nDocumentos, fotos, vídeos, downloads e arquivos desconhecidos nunca são tocados."
        )
        return text

    def clean(self) -> None:
        if self.session is None:
            return
        keys = self.selected_keys()
        if not keys:
            return
        mode = DeleteMode.RECYCLE if self.recycle.isChecked() else DeleteMode.PERMANENT
        if not self.confirm(self.confirmation_text(keys, mode)):
            self.status.setText("Limpeza cancelada. Nada foi removido.")
            return
        files_plan, bin_plan = CleanupEngine.build_plans(self.session, keys, mode)
        files = (files_plan, Approval.for_plan(files_plan)) if files_plan else None
        recycle = (bin_plan, Approval.for_plan(bin_plan)) if bin_plan else None
        session = self.session
        engine = self._deps.engine
        self._set_busy(True, "Limpando…")
        task = Task(
            lambda progress, cancel: engine.execute(session, files, recycle, progress, cancel)
        )
        task.signals.progress.connect(self._on_progress)
        task.signals.finished.connect(self._on_cleaned)
        task.signals.failed.connect(self._on_failed)
        self._task = task
        start(task)

    def _on_cleaned(self, outcome: CleanupOutcome) -> None:
        assert self.session is not None  # noqa: S101
        self.last_outcome = outcome
        now = datetime.now()
        html = render_html(f"{self._title}: relatório", self.session, outcome, now)
        try:
            self.last_report = save_report(self._deps.reports_dir, self._report_prefix, html, now)
        except OSError:
            self.last_report = None
        self._set_busy(False, "Limpeza concluída.")
        parts = [f"Espaço liberado: {format_bytes(outcome.bytes_freed)}."]
        if outcome.files is not None:
            f = outcome.files
            parts.append(
                f"{f.count(Outcome.REMOVED)} arquivo(s) removido(s), "
                f"{f.count(Outcome.SKIPPED) + f.count(Outcome.FAILED)} mantido(s) por estarem "
                "em uso, alterados ou sem permissão."
            )
            if f.mode is DeleteMode.RECYCLE and f.count(Outcome.REMOVED):
                parts.append("Os arquivos enviados à Lixeira ocupam espaço até ela ser esvaziada.")
        if outcome.recycle_bin_emptied is False:
            parts.append("A Lixeira não pôde ser esvaziada.")
        self.result_label.setText(" ".join(parts))
        self.report_btn.setVisible(self.last_report is not None)
        self.result.setVisible(True)
        self.session = None
        self._populate(self._build_categories(), None)
        self.status.setText("Limpeza concluída. Analise novamente para ver o estado atual.")

    # --- Utilidades ------------------------------------------------------------------

    def _on_progress(self, done: int, total: int) -> None:
        self.progress.setRange(0, max(total, 1))
        self.progress.setValue(done)

    def _on_failed(self, message: str) -> None:
        self._set_busy(False, f"Erro: {message}. Nada além do registrado foi alterado.")

    def _cancel(self) -> None:
        if self._task is not None:
            self._task.cancel()
            self.status.setText("Cancelando…")

    def _set_busy(self, busy: bool, message: str) -> None:
        if not busy:
            self._task = None
        self.analyze_btn.setEnabled(not busy)
        self.cancel_btn.setVisible(busy)
        self.progress.setVisible(busy)
        self.progress.setRange(0, 0)
        self.recycle.setEnabled(not busy)
        self.tree.setEnabled(not busy)
        self.status.setText(message)
        self._update_buttons()

    def _open_report(self) -> None:
        if self.last_report is not None:
            QDesktopServices.openUrl(QUrl.fromLocalFile(os.fspath(self.last_report)))

    def _confirm_dialog(self, text: str) -> bool:
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Warning)
        box.setWindowTitle("Confirmar limpeza")
        box.setText(text)
        yes = box.addButton("Limpar", QMessageBox.ButtonRole.AcceptRole)
        box.addButton("Cancelar", QMessageBox.ButtonRole.RejectRole)
        box.exec()
        return box.clickedButton() is yes
