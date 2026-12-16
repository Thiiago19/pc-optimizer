"""Página Ferramentas: ponto de restauração, energia, DNS e atalhos do Windows."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import Qt
from PySide6.QtGui import QShowEvent
from PySide6.QtWidgets import (
    QComboBox,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from pc_optimizer.core.audit import AuditLog
from pc_optimizer.core.elevation import Operation
from pc_optimizer.modules.tools.power import PowerPlan, PowerPlans
from pc_optimizer.modules.tools.shortcuts import WINDOWS_TOOLS
from pc_optimizer.ui.elevated import ElevatedController, Runner
from pc_optimizer.ui.widgets import Card, named


def _muted(text: str) -> QLabel:
    label = named(QLabel(text), "Muted")
    label.setWordWrap(True)
    return label


class ToolsPage(QWidget):
    def __init__(
        self,
        runner: Runner,
        power: PowerPlans,
        flush_dns: Callable[[], tuple[int, str]],
        open_tool: Callable[[str], None],
        audit: AuditLog | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._power = power
        self._flush_dns = flush_dns
        self._open_tool = open_tool
        self._audit = audit
        self._loaded = False
        self.plans: list[PowerPlan] = []
        self.elevated = ElevatedController(runner, self)
        self.elevated.busy_changed.connect(self._on_busy)
        self.confirm: Callable[[str], bool] = self._confirm_dialog
        self.notify: Callable[[str], None] = self._message

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        outer.addWidget(scroll)
        content = QWidget()
        scroll.setWidget(content)
        layout = QVBoxLayout(content)
        layout.setContentsMargins(32, 28, 32, 28)
        layout.setSpacing(14)
        layout.addWidget(named(QLabel("Ferramentas"), "PageTitle"))
        intro = "Ações pontuais e atalhos para as ferramentas do próprio Windows."
        layout.addWidget(_muted(intro + " Cada ação explica o que faz antes de executar."))

        restore = Card()
        restore.body.addWidget(named(QLabel("Ponto de restauração"), "SectionTitle"))
        restore.body.addWidget(_muted(
            "Recomendado antes de mudanças grandes no sistema. Permite voltar o Windows a "
            "este momento pela Restauração do Sistema. Pede confirmação de administrador."
        ))  # fmt: skip
        self.restore_btn = named(QPushButton("Criar ponto de restauração"), "Primary")
        self.restore_btn.clicked.connect(lambda: self.elevated.request(Operation.RESTORE_POINT))
        self.restore_status = _muted("")
        restore.body.addWidget(self.restore_btn, 0, Qt.AlignmentFlag.AlignLeft)
        restore.body.addWidget(self.restore_status)
        layout.addWidget(restore)

        power_card = Card()
        power_card.body.addWidget(named(QLabel("Plano de energia"), "SectionTitle"))
        power_card.body.addWidget(_muted(
            "Troca entre os planos que já existem no Windows. 'Alto desempenho' mantém o "
            "processador em frequências mais altas e gasta mais energia; o ganho depende do "
            "uso e não é garantido. A troca pode ser desfeita aqui ou no Histórico."
        ))  # fmt: skip
        row = QHBoxLayout()
        self.plan_combo = QComboBox()
        self.plan_combo.setMinimumWidth(280)
        self.apply_plan_btn = QPushButton("Ativar plano")
        self.apply_plan_btn.clicked.connect(self.apply_plan)
        self.undo_plan_btn = QPushButton("Voltar ao anterior")
        self.undo_plan_btn.clicked.connect(self.undo_plan)
        row.addWidget(self.plan_combo)
        row.addWidget(self.apply_plan_btn)
        row.addWidget(self.undo_plan_btn)
        row.addStretch(1)
        power_card.body.addLayout(row)
        self.power_status = _muted("")
        power_card.body.addWidget(self.power_status)
        layout.addWidget(power_card)

        dns = Card()
        dns.body.addWidget(named(QLabel("Cache de DNS"), "SectionTitle"))
        dns.body.addWidget(_muted(
            "Limpa a lista de endereços de sites guardada pelo Windows. Útil quando um site "
            "mudou de endereço e não abre. Não acelera a internet; o Windows recria o cache."
        ))  # fmt: skip
        self.dns_btn = QPushButton("Limpar cache de DNS")
        self.dns_btn.clicked.connect(self.clear_dns)
        self.dns_status = _muted("")
        dns.body.addWidget(self.dns_btn, 0, Qt.AlignmentFlag.AlignLeft)
        dns.body.addWidget(self.dns_status)
        layout.addWidget(dns)

        shortcuts = Card()
        shortcuts.body.addWidget(named(QLabel("Ferramentas do Windows"), "SectionTitle"))
        grid = QGridLayout()
        self.tool_buttons: dict[str, QPushButton] = {}
        for i, tool in enumerate(WINDOWS_TOOLS):
            button = QPushButton(tool.label)
            button.setToolTip(tool.description)
            button.clicked.connect(lambda _c=False, k=tool.key: self._open(k))
            grid.addWidget(button, i // 3, i % 3)
            self.tool_buttons[tool.key] = button
        shortcuts.body.addLayout(grid)
        layout.addWidget(shortcuts)
        layout.addStretch(1)
        self._update_power_buttons()

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        if not self._loaded:
            self.load_plans()

    # --- Energia -----------------------------------------------------------------------

    def load_plans(self) -> None:
        self._loaded = True
        try:
            self.plans = self._power.list()
        except OSError as exc:
            self.power_status.setText(f"Não foi possível ler os planos: {exc}")
            self.plans = []
        self.plan_combo.clear()
        for plan in self.plans:
            label = plan.name + (" (ativo)" if plan.active else "")
            self.plan_combo.addItem(label, plan.guid)
            if plan.active:
                self.plan_combo.setCurrentIndex(self.plan_combo.count() - 1)
        self._update_power_buttons()

    def _update_power_buttons(self) -> None:
        self.apply_plan_btn.setEnabled(bool(self.plans))
        self.undo_plan_btn.setEnabled(self._power.previous is not None)

    def apply_plan(self) -> None:
        guid = self.plan_combo.currentData()
        plan = next((p for p in self.plans if p.guid == guid), None)
        if plan is None or plan.active:
            return
        try:
            self._power.activate(plan.guid)
        except (OSError, ValueError) as exc:
            self.notify(f"Não foi possível trocar o plano: {exc}")
            return
        self.power_status.setText(f"Plano “{plan.name}” ativado.")
        self.load_plans()

    def undo_plan(self) -> None:
        try:
            restored = self._power.restore_previous()
        except (OSError, ValueError) as exc:
            self.notify(f"Não foi possível voltar: {exc}")
            return
        if restored:
            self.power_status.setText("Plano anterior restaurado.")
        self.load_plans()

    # --- DNS e atalhos -----------------------------------------------------------------

    def clear_dns(self) -> None:
        if not self.confirm("Limpar o cache de DNS do Windows?"):
            return
        try:
            code, _out = self._flush_dns()
        except OSError as exc:
            self.dns_status.setText(f"Falhou: {exc}")
            return
        ok = code == 0
        self.dns_status.setText("Cache de DNS limpo." if ok else f"Falhou (código {code}).")
        if self._audit is not None:
            self._audit.record("dns_flushed", returncode=code)

    def _open(self, key: str) -> None:
        try:
            self._open_tool(key)
        except OSError as exc:
            self.notify(f"Não foi possível abrir: {exc}")

    # --- Comum -------------------------------------------------------------------------

    def _on_busy(self, busy: bool, text: str) -> None:
        self.restore_btn.setEnabled(not busy)
        self.restore_status.setText(f"Em andamento: {text}…" if busy else text)

    def _confirm_dialog(self, text: str) -> bool:
        answer = QMessageBox.question(self, "Confirmar", text)
        return answer == QMessageBox.StandardButton.Yes

    def _message(self, text: str) -> None:
        QMessageBox.information(self, "Ferramentas", text)
