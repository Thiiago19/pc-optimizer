"""Garantias da Limpeza e da Privacidade: só o previsto sai, o resto fica."""

from __future__ import annotations

import os
from collections.abc import Iterator
from pathlib import Path

import pytest

from pc_optimizer.core.guardian import RECYCLE_BIN_MODULE, ApprovalError, Outcome
from pc_optimizer.core.plan import Approval, DeleteMode, Plan
from pc_optimizer.core.protection import is_within
from pc_optimizer.modules.cleaner.categories import safe
from pc_optimizer.modules.cleaner.engine import CleanupEngine
from tests.cleanup_env import SENSITIVE_BROWSER_FILES, CleanupEnv, make_cleanup_env

pytestmark = pytest.mark.safety


@pytest.fixture
def cenv(tmp_path: Path) -> Iterator[CleanupEnv]:
    env = make_cleanup_env(tmp_path)
    yield env
    env.audit.close()


def _all_items(cenv: CleanupEnv, categories):  # type: ignore[no-untyped-def]
    session = cenv.engine.analyze(categories)
    return session, [i for r in session.results.values() for i in r.items]


def _run_everything(cenv: CleanupEnv, categories, mode: DeleteMode):  # type: ignore[no-untyped-def]
    session = cenv.engine.analyze(categories)
    files, bin_plan = CleanupEngine.build_plans(session, list(session.results), mode)
    return cenv.engine.execute(
        session,
        (files, Approval.for_plan(files)) if files else None,
        (bin_plan, Approval.for_plan(bin_plan)) if bin_plan else None,
    )


@pytest.mark.parametrize("which", ["cleaner", "privacy"])
def test_no_item_inside_personal_folders(cenv: CleanupEnv, which: str) -> None:
    _session, items = _all_items(cenv, getattr(cenv, which)())
    assert items
    for item in items:
        for folder in cenv.folders.personal_folders():
            assert not is_within(item.path, folder), item.path


@pytest.mark.parametrize("which", ["cleaner", "privacy"])
def test_sensitive_browser_files_never_selected(cenv: CleanupEnv, which: str) -> None:
    _session, items = _all_items(cenv, getattr(cenv, which)())
    names = {i.path.name for i in items}
    for sensitive in SENSITIVE_BROWSER_FILES:
        assert sensitive not in names


@pytest.mark.parametrize("which", ["cleaner", "privacy"])
@pytest.mark.parametrize("mode", list(DeleteMode))
def test_full_run_keeps_personal_and_sensitive_files(
    cenv: CleanupEnv, which: str, mode: DeleteMode
) -> None:
    personal_before = sorted(cenv.personal_files())
    _run_everything(cenv, getattr(cenv, which)(), mode)
    assert sorted(cenv.personal_files()) == personal_before
    for sensitive in SENSITIVE_BROWSER_FILES:
        assert (cenv.chrome / sensitive).exists()
    assert (cenv.chrome / "Extensions" / "History").exists()
    assert (cenv.folders.temp / "relatorio.docx").exists()
    assert (cenv.folders.temp / "recent.tmp").exists()


def test_history_only_removes_history_files(cenv: CleanupEnv) -> None:
    session = cenv.engine.analyze(cenv.privacy())
    names = sorted(i.path.name for i in session.results["browser_history"].items)
    assert names == ["History", "History-journal", "Top Sites", "Visited Links"]


def test_history_not_selected_by_default(cenv: CleanupEnv) -> None:
    cats = {c.key: c for c in cenv.privacy()}
    assert not cats["browser_history"].default_selected


def test_open_browser_blocks_its_categories(cenv: CleanupEnv) -> None:
    cenv.running.add("chrome.exe")
    session = cenv.engine.analyze(cenv.privacy())
    for key in ("browser_history", "browser_cache"):
        result = session.results[key]
        assert result.blocked_by == ["Google Chrome"]
        assert result.items == []
        assert not result.available


def test_directory_link_in_temp_is_not_followed(cenv: CleanupEnv) -> None:
    link = cenv.folders.temp / "atalho"
    try:
        link.symlink_to(cenv.folders.documents, target_is_directory=True)
    except OSError as exc:
        pytest.skip(f"symlink indisponível: {exc}")
    _session, items = _all_items(cenv, cenv.cleaner())
    assert not any("atalho" in str(i.path) for i in items)


def test_category_filters(cenv: CleanupEnv) -> None:
    session, _items = _all_items(cenv, cenv.cleaner())
    names = lambda key: sorted(i.path.name for i in session.results[key].items)  # noqa: E731
    assert names("old_logs") == ["old.log"]
    assert names("thumbnails") == ["thumbcache_256.db"]
    assert "leia.txt" not in names("app_cache")
    assert "app.exe.123.dmp" in names("app_cache")
    assert names("user_temp") == ["old.tmp", "old2.tmp"]
    assert names("setup_temp") == ["u.cab"]


def test_recycle_bin_needs_approval_and_empty_plan(cenv: CleanupEnv) -> None:
    session = cenv.engine.analyze(cenv.cleaner())
    plan = Plan(module=RECYCLE_BIN_MODULE, items=())
    with pytest.raises(ApprovalError):
        session.guardian.empty_recycle_bin(plan, None, cenv.recycle_bin)
    some = session.results["user_temp"].items[:1]
    bad = Plan(module=RECYCLE_BIN_MODULE, items=tuple(some))
    with pytest.raises(ValueError):
        session.guardian.empty_recycle_bin(bad, Approval.for_plan(bad), cenv.recycle_bin)
    assert cenv.recycle_bin.emptied == 0


def test_recycle_bin_not_selected_by_default(cenv: CleanupEnv) -> None:
    cats = {c.key: c for c in cenv.cleaner()}
    assert not cats["recycle_bin"].default_selected


def test_rule_pointing_into_protected_folder_is_dropped(cenv: CleanupEnv) -> None:
    from dataclasses import replace

    from pc_optimizer.core.guardian import CleanupRule

    cats = cenv.cleaner()
    evil = replace(cats[1], rules=(CleanupRule("evil", "x", (cenv.folders.documents,)),))
    cleaned = safe(cenv.policy, [evil])
    assert cleaned[0].rules == ()


def test_cancel_during_execution_keeps_remaining(cenv: CleanupEnv) -> None:
    session = cenv.engine.analyze(cenv.cleaner())
    files, _ = CleanupEngine.build_plans(session, ["user_temp"], DeleteMode.RECYCLE)
    assert files is not None and len(files.items) == 2
    calls = {"n": 0}

    def cancel_after_first() -> bool:
        calls["n"] += 1
        return calls["n"] > 1

    outcome = cenv.engine.execute(
        session, (files, Approval.for_plan(files)), None, should_cancel=cancel_after_first
    )
    assert outcome.files is not None
    assert outcome.files.count(Outcome.REMOVED) == 1
    assert outcome.files.count(Outcome.SKIPPED) == 1
    assert sum(p.exists() for p in (i.path for i in files.items)) == 1


def test_file_changed_between_analysis_and_execution(cenv: CleanupEnv) -> None:
    session = cenv.engine.analyze(cenv.cleaner())
    files, _ = CleanupEngine.build_plans(session, ["user_temp"], DeleteMode.RECYCLE)
    assert files is not None
    target = files.items[0].path
    target.write_bytes(b"novo conteudo do usuario")
    outcome = cenv.engine.execute(session, (files, Approval.for_plan(files)), None)
    assert target.exists()
    assert outcome.files is not None and outcome.files.count(Outcome.SKIPPED) >= 1


@pytest.mark.skipif(os.name == "nt", reason="permissões POSIX")
def test_inaccessible_folder_is_reported(cenv: CleanupEnv) -> None:
    locked = cenv.folders.windows / "Temp" / "trancada"
    locked.mkdir()
    locked.chmod(0)
    try:
        if os.access(locked, os.R_OK):
            pytest.skip("executando como root")
        session = cenv.engine.analyze(cenv.cleaner())
        assert str(locked) in session.results["windows_temp"].inaccessible
        assert "administrador" in session.results["windows_temp"].status_text()
    finally:
        locked.chmod(0o755)
