"""Página de módulo ainda não implementado. Não exibe botões fictícios."""

from __future__ import annotations

from PySide6.QtWidgets import QLabel, QVBoxLayout, QWidget

from pc_optimizer.ui.widgets import named


class PlaceholderPage(QWidget):
    def __init__(self, title: str, delivery: int, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(32, 28, 32, 28)
        layout.addWidget(named(QLabel(title), "PageTitle"))
        self.message = named(
            QLabel(f"Em desenvolvimento. Este módulo chega na Entrega {delivery} do roadmap."),
            "Pending",
        )
        self.message.setWordWrap(True)
        layout.addWidget(self.message)
        layout.addStretch(1)
