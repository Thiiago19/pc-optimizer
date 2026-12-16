"""Componentes visuais reutilizáveis."""

from __future__ import annotations

from PySide6.QtWidgets import (
    QFrame,
    QLabel,
    QProgressBar,
    QVBoxLayout,
    QWidget,
)


def named[W: QWidget](widget: W, name: str) -> W:
    """Define o objectName (usado pelo QSS) e devolve o próprio widget."""
    widget.setObjectName(name)
    return widget


def repolish(widget: QWidget) -> None:
    """Reaplica o estilo depois de mudar uma propriedade usada no QSS."""
    style = widget.style()
    style.unpolish(widget)
    style.polish(widget)


class Card(QFrame):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("Card")
        self.body = QVBoxLayout(self)
        self.body.setContentsMargins(16, 14, 16, 14)
        self.body.setSpacing(6)


class MetricCard(Card):
    """Card com título, valor principal, detalhe e barra opcional."""

    def __init__(self, title: str, with_bar: bool = False, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.title = named(QLabel(title), "CardTitle")
        self.value = named(QLabel("—"), "CardValue")
        self.detail = named(QLabel(""), "Muted")
        self.detail.setWordWrap(True)
        self.body.addWidget(self.title)
        self.body.addWidget(self.value)
        self.bar: QProgressBar | None = None
        if with_bar:
            self.bar = QProgressBar()
            self.bar.setRange(0, 100)
            self.bar.setTextVisible(False)
            self.body.addWidget(self.bar)
        self.body.addWidget(self.detail)
        self.body.addStretch(1)

    def set(self, value: str, detail: str = "", percent: float | None = None) -> None:
        self.value.setText(value)
        self.detail.setText(detail)
        if self.bar is not None and percent is not None:
            self.bar.setValue(round(percent))
            level = "critical" if percent >= 95 else "attention" if percent >= 85 else ""
            if self.bar.property("level") != level:
                self.bar.setProperty("level", level)
                repolish(self.bar)


class PendingCard(Card):
    """Card de recurso que ainda não existe, claramente identificado como tal."""

    def __init__(self, title: str, message: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.body.addWidget(named(QLabel(title), "CardTitle"))
        label = named(QLabel(message), "Pending")
        label.setWordWrap(True)
        self.body.addWidget(label)
        self.body.addStretch(1)
