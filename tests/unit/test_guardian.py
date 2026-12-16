from __future__ import annotations

import pytest

from pc_optimizer.core.guardian import ApprovalError, Outcome
from pc_optimizer.core.plan import Approval, DeleteMode, Plan
from tests.conftest import Env


def test_removes_old_temp_file_to_recycle_bin(env: Env) -> None:
    target = env.make_file(env.folders.temp / "setup123.tmp", content=b"a" * 100)
    plan = Plan(module="cleaner", items=(env.item(target),))
    report = env.guardian.execute(plan, Approval.for_plan(plan))
    assert report.count(Outcome.REMOVED) == 1
    assert report.bytes_removed == 100
    assert env.fileops.recycled == [target]
    assert not target.exists()


def test_permanent_mode_uses_delete(env: Env) -> None:
    target = env.make_file(env.windows_temp / "x.log")
    item = env.item(target, "windows_temp")
    plan = Plan(module="cleaner", items=(item,), mode=DeleteMode.PERMANENT)
    env.guardian.execute(plan, Approval.for_plan(plan))
    assert env.fileops.deleted == [target]
    assert not plan.reversible


def test_os_errors_become_failed_items(env: Env) -> None:
    target = env.make_file(env.folders.temp / "emuso.tmp")
    env.fileops.fail_with = PermissionError(13, "em uso")
    plan = Plan(module="cleaner", items=(env.item(target),))
    report = env.guardian.execute(plan, Approval.for_plan(plan))
    assert report.results[0].outcome is Outcome.FAILED
    assert target.exists()


def test_missing_file_is_skipped(env: Env) -> None:
    target = env.make_file(env.folders.temp / "sumiu.tmp")
    item = env.item(target)
    target.unlink()
    plan = Plan(module="cleaner", items=(item,))
    report = env.guardian.execute(plan, Approval.for_plan(plan))
    assert report.results[0].outcome is Outcome.SKIPPED


def test_every_execution_is_audited(env: Env) -> None:
    ok = env.make_file(env.folders.temp / "ok.tmp")
    bad = env.make_file(env.folders.documents / "bad.tmp")
    plan = Plan(module="cleaner", items=(env.item(ok), env.item(bad)))
    env.guardian.execute(plan, Approval.for_plan(plan))
    events = env.audit.events(plan.plan_id)
    kinds = [e["kind"] for e in events]
    assert kinds == ["plan_started", "item", "item", "plan_finished"]
    assert events[1]["outcome"] == "removed"
    assert events[2]["outcome"] == "refused"
    assert events[-1]["removed"] == 1 and events[-1]["refused"] == 1
    assert env.audit.jsonl_path.read_text(encoding="utf-8").count("\n") == 4


def test_rejected_plan_is_audited(env: Env) -> None:
    plan = Plan(module="cleaner", items=())
    with pytest.raises(ApprovalError):
        env.guardian.execute(plan, None)
    assert [e["kind"] for e in env.audit.events(plan.plan_id)] == ["plan_rejected"]
