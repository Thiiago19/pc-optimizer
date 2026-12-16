"""Telas de Inicialização e Processos."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from pytestqt.qtbot import QtBot

from pc_optimizer.modules.dashboard.health import STARTUP_RECOMMENDATION_COUNT, Status
from pc_optimizer.ui.pages.dashboard import DashboardPage
from pc_optimizer.ui.pages.processes import ProcessesPage
from pc_optimizer.ui.pages.startup import StartupPage
from pc_optimizer.winsys.registry import Hive
from tests.startup_env import ProcEnv, StartupEnv, make_proc_env, make_startup_env


@pytest.fixture
def senv(tmp_path: Path) -> Iterator[StartupEnv]:
    env = make_startup_env(tmp_path)
    yield env
    env.audit.close()


@pytest.fixture
def penv(tmp_path: Path) -> Iterator[ProcEnv]:
    env = make_proc_env(tmp_path)
    yield env
    env.audit.close()


@pytest.fixture
def spage(qtbot: QtBot, senv: StartupEnv) -> StartupPage:
    page = StartupPage(senv.manager, reveal=lambda _p: None)
    qtbot.addWidget(page)
    page.notify = lambda _t: None
    page.load_now()
    return page


@pytest.fixture
def ppage(qtbot: QtBot, penv: ProcEnv) -> ProcessesPage:
    page = ProcessesPage(penv.manager, reveal=lambda _p: None, auto_refresh=False)
    qtbot.addWidget(page)
    page.notify = lambda _t: None
    page.load_now()
    return page


def key(senv: StartupEnv, name: str) -> str:
    return next(e.key for e in senv.manager.scan() if e.name == name)


def test_startup_lists_entries_and_counts(spage: StartupPage) -> None:
    assert spage.table.rowCount() == 9
    assert "6 ativos" in spage.status.text()


def test_startup_disable_requires_confirmation(spage: StartupPage, senv: StartupEnv) -> None:
    spage.confirm = lambda _t: False
    spage.select_key(key(senv, "OneDrive"))
    assert spage.toggle_btn.text() == "Desativar"
    spage.toggle_selected()
    assert senv.registry.writes == []

    asked: list[str] = []
    spage.confirm = lambda t: asked.append(t) or True  # type: ignore[func-returns-value]
    spage.toggle_selected()
    assert asked
    selected = spage.selected_entry()
    assert selected is not None
    assert selected.name == "OneDrive"
    assert not selected.enabled
    assert spage.toggle_btn.text() == "Reativar"


def test_startup_reenable_needs_no_confirmation(spage: StartupPage, senv: StartupEnv) -> None:
    spage.confirm = lambda _t: pytest.fail("não deveria perguntar")  # type: ignore[assignment,return-value]
    spage.select_key(key(senv, "Discord"))
    spage.toggle_selected()
    entry = spage.selected_entry()
    assert entry is not None
    assert entry.enabled


def test_startup_locked_entry_button_disabled(spage: StartupPage, senv: StartupEnv) -> None:
    spage.select_key(key(senv, "SecurityHealth"))
    assert not spage.toggle_btn.isEnabled()
    assert "Somente leitura" in spage.details_text.text()


def test_startup_permission_error_is_reported(spage: StartupPage, senv: StartupEnv) -> None:
    messages: list[str] = []
    spage.notify = messages.append
    spage.confirm = lambda _t: True
    senv.registry.read_only_hives.add(Hive.HKLM)
    spage.select_key(key(senv, "RtkAudio"))
    spage.toggle_selected()
    assert messages
    assert "administrador" in messages[0]


def test_startup_count_signal(qtbot: QtBot, spage: StartupPage) -> None:
    with qtbot.waitSignal(spage.count_changed) as blocker:
        spage.load_now()
    assert blocker.args == [6]


def test_processes_table_and_filter(ppage: ProcessesPage, penv: ProcEnv) -> None:
    assert ppage.proxy.rowCount() == len(penv.procs)
    ppage.filter.setText("chrome")
    assert ppage.proxy.rowCount() == 1


def test_processes_protected_cannot_be_ended(ppage: ProcessesPage) -> None:
    assert ppage.select_pid(700)
    assert not ppage.end_btn.isEnabled()
    assert "Não pode ser encerrado" in ppage.details_text.text()


def test_processes_terminate_with_confirmation(ppage: ProcessesPage, penv: ProcEnv) -> None:
    assert ppage.select_pid(2100)
    assert ppage.end_btn.isEnabled()
    ppage.confirm = lambda _t: False
    ppage.terminate_selected()
    assert penv.procs[2100].terminated == 0
    ppage.confirm = lambda _t: True
    ppage.terminate_selected()
    assert penv.procs[2100].terminated == 1
    assert "encerrado" in ppage.status.text()


def test_processes_selection_survives_refresh(ppage: ProcessesPage) -> None:
    assert ppage.select_pid(2000)
    ppage.load_now()
    row = ppage.selected_row()
    assert row is not None
    assert row.pid == 2000


def test_dashboard_startup_count_and_health(qtbot: QtBot) -> None:
    page = DashboardPage()
    qtbot.addWidget(page)
    page.set_startup_count(STARTUP_RECOMMENDATION_COUNT + 1)
    assert page.startup.value.text() == str(STARTUP_RECOMMENDATION_COUNT + 1)
    check = page.evaluator._startup(STARTUP_RECOMMENDATION_COUNT + 1)
    assert check.status is Status.RECOMMENDATION
    assert page.evaluator._startup(STARTUP_RECOMMENDATION_COUNT).status is Status.OK
    page.set_startup_count(None)
    assert page.startup.value.text() == "—"
