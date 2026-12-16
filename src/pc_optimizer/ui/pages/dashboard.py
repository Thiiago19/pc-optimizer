"""Página Início: visão geral do computador em tempo real."""

from __future__ import annotations

from collections import deque

from PySide6.QtCharts import QChart, QChartView, QLineSeries, QValueAxis
from PySide6.QtCore import QMargins, QPointF, Qt
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import (
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from pc_optimizer.modules.dashboard.health import HealthEvaluator, HealthReport, Status
from pc_optimizer.modules.tools.gpu import GpuTemperature
from pc_optimizer.services.monitor import SystemSnapshot
from pc_optimizer.ui.theme import LIGHT, Palette, status_color
from pc_optimizer.ui.widgets import Card, MetricCard, named, repolish
from pc_optimizer.utils.formatting import format_bytes, format_percent, format_rate, format_uptime

HISTORY_POINTS = 60


class HealthBanner(Card):
    """Estado geral + critérios usados, que o usuário pode expandir."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        row = QHBoxLayout()
        self.dot = QLabel("●")
        self.dot.setStyleSheet("font-size: 18pt;")
        texts = QVBoxLayout()
        self.headline = named(QLabel("Analisando…"), "SectionTitle")
        self.summary = named(QLabel(""), "Muted")
        self.summary.setWordWrap(True)
        texts.addWidget(self.headline)
        texts.addWidget(self.summary)
        self.toggle = QPushButton("Ver critérios")
        self.toggle.setCheckable(True)
        self.toggle.toggled.connect(self._on_toggle)
        row.addWidget(self.dot, 0, Qt.AlignmentFlag.AlignTop)
        row.addLayout(texts, 1)
        row.addWidget(self.toggle, 0, Qt.AlignmentFlag.AlignTop)
        self.body.addLayout(row)
        self.details = named(QLabel(""), "Muted")
        self.details.setWordWrap(True)
        self.details.setTextFormat(Qt.TextFormat.RichText)
        self.details.setVisible(False)
        self.body.addWidget(self.details)
        self._palette = LIGHT

    def set_palette(self, palette: Palette) -> None:
        self._palette = palette

    def _on_toggle(self, checked: bool) -> None:
        self.details.setVisible(checked)
        self.toggle.setText("Ocultar critérios" if checked else "Ver critérios")

    def show_report(self, report: HealthReport) -> None:
        overall = report.overall
        color = status_color(self._palette, overall.name)
        self.dot.setStyleSheet(f"font-size: 18pt; color: {color};")
        self.headline.setText(f"Saúde do computador: {overall.label}")
        worst = report.worst()
        if worst:
            self.summary.setText("; ".join(f"{c.title}: {c.value}" for c in worst))
        else:
            self.summary.setText("Nenhuma das verificações abaixo encontrou problema.")
        rows = []
        for check in report.checks:
            c = status_color(self._palette, check.status.name)
            rows.append(
                f"<p><b style='color:{c}'>{check.status.label}</b> · <b>{check.title}</b>: "
                f"{check.value}<br/><span>{check.criterion}</span></p>"
            )
        rows.append(
            "<p><i>Integridade do Windows, saúde dos discos, atualizações e serviços "
            "são verificados no módulo Diagnóstico.</i></p>"
        )
        self.details.setText("".join(rows))


class UsageChart(QChartView):
    """CPU e memória nos últimos 60 segundos."""

    def __init__(self, parent: QWidget | None = None) -> None:
        chart = QChart()
        super().__init__(chart, parent)
        self.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.setMinimumHeight(200)
        chart.setMargins(QMargins(0, 0, 0, 0))
        chart.setBackgroundRoundness(0)
        chart.legend().setAlignment(Qt.AlignmentFlag.AlignBottom)
        self.cpu = QLineSeries()
        self.cpu.setName("CPU")
        self.memory = QLineSeries()
        self.memory.setName("Memória")
        chart.addSeries(self.cpu)
        chart.addSeries(self.memory)
        self.axis_x = QValueAxis()
        self.axis_x.setRange(-HISTORY_POINTS, 0)
        self.axis_x.setLabelFormat("%d s")
        self.axis_x.setTickCount(7)
        self.axis_y = QValueAxis()
        self.axis_y.setRange(0, 100)
        self.axis_y.setLabelFormat("%d%%")
        self.axis_y.setTickCount(5)
        chart.addAxis(self.axis_x, Qt.AlignmentFlag.AlignBottom)
        chart.addAxis(self.axis_y, Qt.AlignmentFlag.AlignLeft)
        for series in (self.cpu, self.memory):
            series.attachAxis(self.axis_x)
            series.attachAxis(self.axis_y)
        self._cpu: deque[float] = deque(maxlen=HISTORY_POINTS)
        self._mem: deque[float] = deque(maxlen=HISTORY_POINTS)

    def set_palette(self, p: Palette) -> None:
        chart = self.chart()
        chart.setBackgroundBrush(QColor(p.surface))
        chart.legend().setLabelColor(QColor(p.text_muted))
        for axis in (self.axis_x, self.axis_y):
            axis.setLabelsColor(QColor(p.text_muted))
            axis.setGridLineColor(QColor(p.chart_grid))
            axis.setLinePenColor(QColor(p.chart_grid))
        self.cpu.setPen(QPen(QColor(p.accent), 2))
        self.memory.setPen(QPen(QColor(p.attention), 2))
        self.setStyleSheet(f"background: {p.surface};")

    def push(self, cpu: float, memory: float) -> None:
        self._cpu.append(cpu)
        self._mem.append(memory)
        for series, values in ((self.cpu, self._cpu), (self.memory, self._mem)):
            offset = len(values) - 1
            series.replace([QPointF(i - offset, v) for i, v in enumerate(values)])


class DisksCard(Card):
    """Espaço em cada unidade local."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.body.addWidget(named(QLabel("Unidades"), "SectionTitle"))
        self._rows = QVBoxLayout()
        self._rows.setSpacing(10)
        self.body.addLayout(self._rows)
        self._widgets: dict[str, tuple[QLabel, QProgressBar, QLabel]] = {}

    def update_disks(self, snap: SystemSnapshot) -> None:
        current = {d.mountpoint for d in snap.disks}
        for mount in list(self._widgets):
            if mount not in current:
                for w in self._widgets.pop(mount):
                    w.deleteLater()
        system = snap.system_disk()
        for disk in snap.disks:
            if disk.mountpoint not in self._widgets:
                name = QLabel()
                bar = QProgressBar()
                bar.setRange(0, 100)
                bar.setTextVisible(False)
                info = named(QLabel(), "Muted")
                for w in (name, bar, info):
                    self._rows.addWidget(w)
                self._widgets[disk.mountpoint] = (name, bar, info)
            name, bar, info = self._widgets[disk.mountpoint]
            suffix = " (sistema)" if disk is system else ""
            name.setText(f"<b>{disk.mountpoint}</b>{suffix} · {disk.fstype}")
            bar.setValue(round(disk.percent))
            level = "critical" if disk.percent >= 95 else "attention" if disk.percent >= 90 else ""
            if bar.property("level") != level:
                bar.setProperty("level", level)
                repolish(bar)
            info.setText(
                f"{format_bytes(disk.free)} livres de {format_bytes(disk.total)} "
                f"({100 - disk.percent:.0f}% livre)"
            )


class DashboardPage(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.evaluator = HealthEvaluator()
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        outer.addWidget(scroll)
        content = QWidget()
        scroll.setWidget(content)
        layout = QVBoxLayout(content)
        layout.setContentsMargins(32, 28, 32, 28)
        layout.setSpacing(16)
        layout.addWidget(named(QLabel("Início"), "PageTitle"))

        self.health = HealthBanner()
        layout.addWidget(self.health)

        grid = QGridLayout()
        grid.setSpacing(12)
        self.cpu = MetricCard("Processador", with_bar=True)
        self.memory = MetricCard("Memória", with_bar=True)
        self.disk_activity = MetricCard("Atividade de disco", with_bar=True)
        self.uptime = MetricCard("Tempo ligado")
        self.processes = MetricCard("Processos em execução")
        self.startup = MetricCard("Programas na inicialização")
        self.startup.set("…", "Lendo as entradas de inicialização")
        self.temperature = MetricCard("Temperatura da placa de vídeo")
        self.set_gpu_temperature(None, enabled=False)
        cards = (
            self.cpu,
            self.memory,
            self.disk_activity,
            self.uptime,
            self.processes,
            self.startup,
            self.temperature,
        )
        for i, card in enumerate(cards):
            grid.addWidget(card, i // 4, i % 4)
        for col in range(4):
            grid.setColumnStretch(col, 1)
        layout.addLayout(grid)

        chart_card = Card()
        chart_card.body.addWidget(named(QLabel("Uso nos últimos 60 segundos"), "SectionTitle"))
        self.chart = UsageChart()
        chart_card.body.addWidget(self.chart)
        layout.addWidget(chart_card)

        self.disks = DisksCard()
        layout.addWidget(self.disks)
        layout.addStretch(1)
        self.last_report: HealthReport | None = None

    def set_palette(self, palette: Palette) -> None:
        self.health.set_palette(palette)
        self.chart.set_palette(palette)
        if self.last_report is not None:
            self.health.show_report(self.last_report)

    def update_snapshot(self, snap: SystemSnapshot) -> None:
        self.cpu.set(
            format_percent(snap.cpu_percent),
            f"{snap.cpu_count} processadores lógicos",
            snap.cpu_percent,
        )
        self.memory.set(
            format_percent(snap.memory_percent),
            f"{format_bytes(snap.memory_used)} de {format_bytes(snap.memory_total)}",
            snap.memory_percent,
        )
        if snap.disk_busy_percent is not None:
            self.disk_activity.set(
                format_percent(snap.disk_busy_percent),
                f"Leitura {format_rate(snap.disk_read_bps)} · "
                f"gravação {format_rate(snap.disk_write_bps)}",
                snap.disk_busy_percent,
            )
        else:
            self.disk_activity.set(
                format_rate(
                    None
                    if snap.disk_read_bps is None or snap.disk_write_bps is None
                    else snap.disk_read_bps + snap.disk_write_bps
                ),
                f"Leitura {format_rate(snap.disk_read_bps)} · "
                f"gravação {format_rate(snap.disk_write_bps)}",
            )
        self.uptime.set(format_uptime(snap.uptime_seconds), "desde a última inicialização")
        self.processes.set(str(snap.process_count))
        self.chart.push(snap.cpu_percent, snap.memory_percent)
        self.disks.update_disks(snap)
        report = self.evaluator.evaluate(snap)
        self.last_report = report
        self.health.show_report(report)

    def set_gpu_temperature(
        self, readings: list[GpuTemperature] | None, enabled: bool = True, error: str = ""
    ) -> None:
        """Temperatura opcional (NVIDIA). Desligada por padrão."""
        if not enabled:
            self.temperature.set("Desligada", "Opcional: ative em Configurações")
        elif error:
            self.temperature.set("—", f"Não foi possível ler: {error}")
        elif readings is None:
            self.temperature.set("—", "Nenhuma placa NVIDIA encontrada")
        elif not readings:
            self.temperature.set("—", "A placa não informou a temperatura")
        else:
            hottest = max(readings, key=lambda r: r.celsius)
            self.temperature.set(f"{hottest.celsius} °C", hottest.name)

    def set_startup_count(self, count: int | None) -> None:
        """Contagem de programas ativos na inicialização (None = não foi possível ler)."""
        self.evaluator.startup_count = count
        if count is None:
            self.startup.set("—", "Não foi possível ler a inicialização")
        else:
            self.startup.set(str(count), "ativos ao entrar no Windows")

    @property
    def overall_status(self) -> Status | None:
        return None if self.last_report is None else self.last_report.overall
