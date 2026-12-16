from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from pytestqt.qtbot import QtBot

from pc_optimizer.ui.pages.cleanup import CleanupDeps, CleanupPage
from tests.cleanup_env import CleanupEnv, make_cleanup_env


@pytest.fixture
def cenv(tmp_path: Path) -> Iterator[CleanupEnv]:
    env = make_cleanup_env(tmp_path)
    yield env
    env.audit.close()


@pytest.fixture
def page(qtbot: QtBot, cenv: CleanupEnv, tmp_path: Path) -> CleanupPage:
    p = CleanupPage(
        "Limpeza", "intro", CleanupDeps(cenv.engine, tmp_path / "reports"), cenv.cleaner, "limpeza"
    )
    qtbot.addWidget(p)
    return p


def _analyze(page: CleanupPage, qtbot: QtBot) -> None:
    page.analyze()
    qtbot.waitUntil(lambda: page.session is not None and page._task is None, timeout=10000)


def test_clean_disabled_before_analysis(page: CleanupPage) -> None:
    assert not page.clean_btn.isEnabled()
    assert "Analisar" in page.total.text()


def test_analysis_fills_table_and_defaults(page: CleanupPage, qtbot: QtBot) -> None:
    _analyze(page, qtbot)
    selected = set(page.selected_keys())
    assert "user_temp" in selected
    assert "recycle_bin" not in selected  # irreversível: fora do padrão
    assert "Espaço recuperável estimado" in page.total.text()
    assert page.clean_btn.isEnabled()


def test_declined_confirmation_removes_nothing(
    page: CleanupPage, qtbot: QtBot, cenv: CleanupEnv
) -> None:
    _analyze(page, qtbot)
    texts: list[str] = []
    page.confirm = lambda text: texts.append(text) or False  # type: ignore[func-returns-value]
    page.clean()
    assert texts and "Será removido" in texts[0]
    assert (cenv.folders.temp / "old.tmp").exists()
    assert cenv.fileops.recycled == []


def test_confirmed_cleanup_runs_and_writes_report(
    page: CleanupPage, qtbot: QtBot, cenv: CleanupEnv
) -> None:
    _analyze(page, qtbot)
    page.set_selected({"user_temp"})
    page.confirm = lambda text: True
    page.clean()
    qtbot.waitUntil(lambda: page.last_outcome is not None, timeout=10000)
    assert not (cenv.folders.temp / "old.tmp").exists()
    assert (cenv.folders.windows / "Temp" / "w.tmp").exists()
    assert page.last_report is not None and page.last_report.exists()
    assert page.result.isVisibleTo(page)
    assert all(p.exists() for p in cenv.personal_files())


def test_permanent_mode_is_announced(page: CleanupPage, qtbot: QtBot) -> None:
    _analyze(page, qtbot)
    page.recycle.setChecked(False)
    texts: list[str] = []
    page.confirm = lambda text: texts.append(text) or False  # type: ignore[func-returns-value]
    page.clean()
    assert "definitivamente" in texts[0]
    assert "Não pode ser desfeito" in texts[0]
