"""Página Configurações: tema, intervalo de atualização e pasta de dados."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QComboBox,
    QFormLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from pc_optimizer import __version__
from pc_optimizer.core.privileges import is_admin
from pc_optimizer.core.settings import Settings
from pc_optimizer.ui.widgets import Card, named

THEMES = (("system", "Usar o tema do Windows"), ("light", "Claro"), ("dark", "Escuro"))
INTERVALS = ((500, "0,5 segundo"), (1000, "1 segundo"), (2000, "2 segundos"), (5000, "5 segundos"))


class SettingsPage(QWidget):
    theme_changed = Signal(str)
    interval_changed = Signal(int)

    def __init__(
        self, settings: Settings, settings_path: Path, data_dir: Path, parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self._settings = settings
        self._path = settings_path
        self._data_dir = data_dir
        layout = QVBoxLayout(self)
        layout.setContentsMargins(32, 28, 32, 28)
        layout.setSpacing(16)
        layout.addWidget(named(QLabel("Configurações"), "PageTitle"))

        appearance = Card()
        appearance.body.addWidget(named(QLabel("Aparência e atualização"), "SectionTitle"))
        form = QFormLayout()
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.FieldsStayAtSizeHint)
        form.setHorizontalSpacing(24)
        self.theme = QComboBox()
        for key, label in THEMES:
            self.theme.addItem(label, key)
        self.theme.setCurrentIndex(max(0, self.theme.findData(settings.theme)))
        self.theme.currentIndexChanged.connect(self._on_theme)
        self.interval = QComboBox()
        for ms, label in INTERVALS:
            self.interval.addItem(label, ms)
        idx = self.interval.findData(settings.monitor_interval_ms)
        self.interval.setCurrentIndex(idx if idx >= 0 else 1)
        self.interval.currentIndexChanged.connect(self._on_interval)
        form.addRow("Tema", self.theme)
        form.addRow("Atualizar métricas a cada", self.interval)
        appearance.body.addLayout(form)
        layout.addWidget(appearance)

        data = Card()
        data.body.addWidget(named(QLabel("Dados do aplicativo"), "SectionTitle"))
        info = named(
            QLabel(f"Configurações, registro de operações e logs ficam em:<br/><b>{data_dir}</b>"),
            "Muted",
        )
        info.setWordWrap(True)
        data.body.addWidget(info)
        open_btn = QPushButton("Abrir pasta de dados")
        open_btn.clicked.connect(self._open_data_dir)
        data.body.addWidget(open_btn, 0, Qt.AlignmentFlag.AlignLeft)
        layout.addWidget(data)

        about = Card()
        about.body.addWidget(named(QLabel("Sobre"), "SectionTitle"))
        admin = "sim" if is_admin() else "não (funções que exigem administrador avisarão)"
        about.body.addWidget(
            named(
                QLabel(f"PC Optimizer {__version__}<br/>Executando como administrador: {admin}"),
                "Muted",
            )
        )
        layout.addWidget(about)
        layout.addStretch(1)

    def _save(self) -> None:
        self._settings.save(self._path)

    def _on_theme(self) -> None:
        self._settings.theme = str(self.theme.currentData())
        self._save()
        self.theme_changed.emit(self._settings.theme)

    def _on_interval(self) -> None:
        self._settings.monitor_interval_ms = int(self.interval.currentData())
        self._save()
        self.interval_changed.emit(self._settings.monitor_interval_ms)

    def _open_data_dir(self) -> None:
        self._data_dir.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self._data_dir)))
