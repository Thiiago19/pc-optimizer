from __future__ import annotations

from collections.abc import Iterator
from datetime import datetime
from pathlib import Path

import pytest

from pc_optimizer.core.plan import Approval, DeleteMode
from pc_optimizer.modules.cleaner.categories import CategoryKind
from pc_optimizer.modules.cleaner.engine import CleanupEngine
from pc_optimizer.modules.cleaner.report import render_html, save_report
from pc_optimizer.modules.privacy.browsers import Engine, browsers_running
from tests.cleanup_env import CleanupEnv, make_cleanup_env


@pytest.fixture
def cenv(tmp_path: Path) -> Iterator[CleanupEnv]:
    env = make_cleanup_env(tmp_path)
    yield env
    env.audit.close()


def test_cleaner_has_the_eight_categories(cenv: CleanupEnv) -> None:
    keys = [c.key for c in cenv.cleaner()]
    assert keys == [
        "windows_temp",
        "user_temp",
        "app_cache",
        "browser_cache",
        "recycle_bin",
        "old_logs",
        "thumbnails",
        "setup_temp",
    ]


def test_profiles_detected(cenv: CleanupEnv) -> None:
    profiles = cenv.profiles()
    assert {(p.browser, p.engine) for p in profiles} == {
        ("Google Chrome", Engine.CHROMIUM),
        ("Mozilla Firefox", Engine.FIREFOX),
    }
    assert browsers_running(profiles, frozenset({"firefox.exe"})) == ["Mozilla Firefox"]


def test_analysis_totals_and_recycle_bin(cenv: CleanupEnv) -> None:
    session = cenv.engine.analyze(cenv.cleaner())
    rb = session.results["recycle_bin"]
    assert rb.category.kind is CategoryKind.RECYCLE_BIN
    assert rb.bytes == 5000 and rb.count == 3
    assert session.results["browser_cache"].bytes == 3 * 1000 + 2000
    assert session.total_bytes == sum(r.bytes for r in session.results.values() if r.available)


def test_analysis_does_not_remove_anything(cenv: CleanupEnv) -> None:
    before = sorted(p for p in cenv.root.rglob("*"))
    cenv.engine.analyze(cenv.cleaner())
    assert sorted(p for p in cenv.root.rglob("*")) == before
    assert cenv.fileops.recycled == [] and cenv.recycle_bin.emptied == 0


def test_execute_cleans_selected_and_empties_bin(cenv: CleanupEnv) -> None:
    session = cenv.engine.analyze(cenv.cleaner())
    files, bin_plan = CleanupEngine.build_plans(
        session, ["user_temp", "recycle_bin"], DeleteMode.RECYCLE
    )
    assert files is not None and bin_plan is not None
    outcome = cenv.engine.execute(
        session, (files, Approval.for_plan(files)), (bin_plan, Approval.for_plan(bin_plan))
    )
    assert outcome.recycle_bin_emptied is True
    assert outcome.bytes_freed == 5000 + 600
    assert not (cenv.folders.temp / "old.tmp").exists()
    assert (cenv.folders.windows / "Temp" / "w.tmp").exists()  # não selecionado
    kinds = [e["kind"] for e in cenv.audit.events()]
    assert "recycle_bin_emptied" in kinds and "plan_finished" in kinds


def test_build_plans_skips_unavailable(cenv: CleanupEnv) -> None:
    cenv.running.add("chrome.exe")
    session = cenv.engine.analyze(cenv.cleaner())
    files, bin_plan = CleanupEngine.build_plans(session, ["browser_cache"], DeleteMode.RECYCLE)
    assert files is None and bin_plan is None


def test_report_escapes_and_saves(cenv: CleanupEnv, tmp_path: Path) -> None:
    evil = cenv.folders.temp / "<script>alert(1)</script>.tmp"
    try:
        from tests.cleanup_env import touch

        touch(evil)
    except OSError:
        pytest.skip("nome inválido neste sistema")
    session = cenv.engine.analyze(cenv.cleaner())
    files, _ = CleanupEngine.build_plans(session, ["user_temp"], DeleteMode.RECYCLE)
    assert files is not None
    outcome = cenv.engine.execute(session, (files, Approval.for_plan(files)), None)
    when = datetime(2026, 12, 16, 10, 0, 0)
    html = render_html("Limpeza: relatório", session, outcome, when)
    assert "<script>alert" not in html
    assert "&lt;script&gt;" in html
    path = save_report(tmp_path / "r", "limpeza", html, when)
    assert path.name == "limpeza-20261216-100000.html"
    assert path.read_text(encoding="utf-8").startswith("<!DOCTYPE html>")
