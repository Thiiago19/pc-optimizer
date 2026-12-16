"""Telas de Ferramentas, Histórico, SMART e temperatura opcional."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from pytestqt.qtbot import QtBot

from pc_optimizer.core.audit import AuditLog
from pc_optimizer.core.elevation import Operation, OperationResult
from pc_optimizer.modules.history.service import HistoryService
from pc_optimizer.modules.tools.gpu import GpuTemperature
from pc_optimizer.modules.tools.power import PowerPlans
from pc_optimizer.ui.pages.dashboard import DashboardPage
from pc_optimizer.ui.pages.disks import DisksPage
from pc_optimizer.ui.pages.history import HistoryCard
from pc_optimizer.ui.pages.tools import ToolsPage
from pc_optimizer.ui.temperature import GpuTemperatureFeed
from tests.diag_env import FakeRunner, snapshot
from tests.startup_env import StartupEnv, make_startup_env
from tests.unit.test_tools_history import BALANCED, HIGH, FakePowercfg


@pytest.fixture
def audit(tmp_path: Path) -> Iterator[AuditLog]:
    log = AuditLog(tmp_path / "audit")
    yield log
    log.close()


@pytest.fixture
def senv(tmp_path: Path) -> Iterator[StartupEnv]:
    env = make_startup_env(tmp_path)
    yield env
    env.audit.close()


def make_tools(qtbot: QtBot, audit: AuditLog) -> tuple[ToolsPage, FakeRunner, FakePowercfg,
                                                       list[str]]:  # fmt: skip
    runner, fake, opened = FakeRunner(), FakePowercfg(), []
    page = ToolsPage(runner, PowerPlans(fake, audit), lambda: (0, "ok"), opened.append, audit)
    qtbot.addWidget(page)
    page.elevated.synchronous = True
    page.elevated.show_result = lambda _r: None
    page.elevated.confirm = lambda _t, _c: True
    page.confirm = lambda _t: True
    page.notify = lambda _t: None
    page.load_plans()
    return page, runner, fake, opened


def test_tools_restore_point(qtbot: QtBot, audit: AuditLog) -> None:
    page, runner, _fake, _o = make_tools(qtbot, audit)
    page.restore_btn.click()
    assert runner.calls == [(Operation.RESTORE_POINT, None)]


def test_tools_power_plan_switch_and_undo(qtbot: QtBot, audit: AuditLog) -> None:
    page, _r, fake, _o = make_tools(qtbot, audit)
    assert page.plan_combo.count() == 3
    assert not page.undo_plan_btn.isEnabled()
    page.plan_combo.setCurrentIndex(page.plan_combo.findData(HIGH))
    page.apply_plan_btn.click()
    assert fake.active == HIGH
    assert page.undo_plan_btn.isEnabled()
    page.undo_plan_btn.click()
    assert fake.active == BALANCED


def test_tools_dns_and_shortcuts(qtbot: QtBot, audit: AuditLog) -> None:
    page, _r, _f, opened = make_tools(qtbot, audit)
    page.dns_btn.click()
    assert page.dns_status.text() == "Cache de DNS limpo."
    assert audit.events()[-1]["kind"] == "dns_flushed"
    page.tool_buttons["eventvwr"].click()
    assert opened == ["eventvwr"]


def test_tools_dns_needs_confirmation(qtbot: QtBot, audit: AuditLog) -> None:
    page, _r, _f, _o = make_tools(qtbot, audit)
    page.confirm = lambda _t: False
    page.dns_btn.click()
    assert page.dns_status.text() == ""


def test_history_card_undo(qtbot: QtBot, senv: StartupEnv) -> None:
    entry = next(e for e in senv.manager.scan() if e.name == "OneDrive")
    senv.manager.set_enabled(entry, False)
    card = HistoryCard(HistoryService(senv.audit, senv.manager))
    qtbot.addWidget(card)
    messages: list[str] = []
    card.notify = messages.append
    card.confirm = lambda _t: True
    card.refresh()
    assert card.table.rowCount() == 1
    assert not card.undo_btn.isEnabled()
    card.table.selectRow(0)
    assert card.undo_btn.isEnabled()
    card.undo_btn.click()
    assert messages[-1].startswith("Feito")
    assert next(e for e in senv.manager.scan() if e.name == "OneDrive").enabled
    assert card.table.rowCount() == 3  # mudança, reativação e o registro "Desfeito"


def test_disks_smart_columns(qtbot: QtBot) -> None:
    runner = FakeRunner()
    page = DisksPage(snapshot, runner)
    qtbot.addWidget(page)
    page.elevated.synchronous = True
    page.elevated.confirm = lambda _t, _c: True
    page.load_now()
    assert page.disks.item(0, 8).text() == "Ler com o botão acima"
    payload = ('[{"device_id": 0, "temperature": 38, "wear": 2, "power_on_hours": 12000},'
               ' {"device_id": 1, "read_errors_uncorrected": 4}]')  # fmt: skip
    page._on_result(OperationResult("disk_reliability", None, 0, payload, 0.0, 1.0))
    assert page.disks.item(0, 5).text() == "38 °C"
    assert page.disks.item(0, 7).text() == "12.000"
    assert page.disks.item(0, 8).text() == "Sem alertas"
    assert page.disks.item(1, 5).text() == "não informa"
    assert "não corrigido" in page.disks.item(1, 8).text()


def test_disks_smart_button_requests_operation(qtbot: QtBot) -> None:
    runner = FakeRunner()
    page = DisksPage(snapshot, runner)
    qtbot.addWidget(page)
    page.elevated.synchronous = True
    page.elevated.confirm = lambda _t, _c: True
    page.elevated.notify = lambda _t: None
    page.load_now()
    page.smart_btn.click()
    assert runner.calls == [(Operation.DISK_RELIABILITY, None)]


def test_dashboard_temperature_states(qtbot: QtBot) -> None:
    page = DashboardPage()
    qtbot.addWidget(page)
    assert page.temperature.value.text() == "Desligada"
    page.set_gpu_temperature(None)
    assert "Nenhuma placa NVIDIA" in page.temperature.detail.text()
    page.set_gpu_temperature([GpuTemperature("A", 40), GpuTemperature("B", 65)])
    assert page.temperature.value.text() == "65 °C"
    page.set_gpu_temperature(None, error="falhou")
    assert "falhou" in page.temperature.detail.text()


def test_gpu_feed_is_off_by_default(qtbot: QtBot) -> None:
    calls: list[int] = []
    feed = GpuTemperatureFeed(lambda: calls.append(1) or [GpuTemperature("A", 50)])  # type: ignore[func-returns-value]
    assert not feed.active
    with qtbot.waitSignal(feed.reading, timeout=3000) as blocker:
        feed.set_enabled(True)
    assert feed.active
    assert blocker.args[0][0].celsius == 50
    feed.set_enabled(False)
    assert not feed.active


def test_disks_smart_missing_disk_says_not_reported(qtbot: QtBot) -> None:
    page = DisksPage(snapshot, FakeRunner())
    qtbot.addWidget(page)
    page.load_now()
    page._on_result(OperationResult("disk_reliability", None, 0, '[{"device_id": 0}]', 0, 1))
    assert page.disks.item(2, 8).text() == "Não informado pelo disco"
