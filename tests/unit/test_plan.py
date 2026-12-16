from __future__ import annotations

import dataclasses
from pathlib import Path

from pc_optimizer.core.plan import Approval, DeleteMode, Plan, PlanItem


def _item(name: str, size: int = 1) -> PlanItem:
    return PlanItem(Path("/t") / name, "r", size, 0)


def test_digest_is_stable() -> None:
    plan = Plan(module="m", items=(_item("a"),))
    assert plan.digest() == plan.digest()


def test_digest_changes_with_items_and_mode() -> None:
    plan = Plan(module="m", items=(_item("a"),))
    assert plan.digest() != dataclasses.replace(plan, items=(_item("b"),)).digest()
    assert plan.digest() != dataclasses.replace(plan, mode=DeleteMode.PERMANENT).digest()


def test_total_bytes_and_reversible() -> None:
    plan = Plan(module="m", items=(_item("a", 10), _item("b", 5)))
    assert plan.total_bytes == 15
    assert plan.reversible


def test_approval_matches_only_its_plan() -> None:
    plan = Plan(module="m", items=(_item("a"),))
    approval = Approval.for_plan(plan)
    assert approval.matches(plan)
    assert not approval.matches(Plan(module="m", items=(_item("a"),)))
