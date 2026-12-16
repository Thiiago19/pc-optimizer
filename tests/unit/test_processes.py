"""Coleta de processos."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest

from pc_optimizer.core.protection import ProcessProtection
from tests.startup_env import OWN_PID, ProcEnv, make_proc_env


@pytest.fixture
def penv(tmp_path: Path) -> Iterator[ProcEnv]:
    env = make_proc_env(tmp_path)
    yield env
    env.audit.close()


def test_snapshot_lists_all_processes(penv: ProcEnv) -> None:
    rows = penv.manager.snapshot()
    assert {r.pid for r in rows} == set(penv.procs)


def test_cpu_is_normalized_by_core_count(penv: ProcEnv) -> None:
    chrome = next(r for r in penv.manager.snapshot() if r.pid == 2000)
    assert chrome.cpu_percent == pytest.approx(40.0)  # 320% / 8 núcleos
    assert chrome.high_cpu
    assert chrome.memory_percent == pytest.approx(25.0)
    assert chrome.high_memory


def test_classification(penv: ProcEnv) -> None:
    rows = {r.pid: r for r in penv.manager.snapshot()}
    assert rows[OWN_PID].protection is ProcessProtection.SELF
    assert rows[900].protection is ProcessProtection.SECURITY
    assert rows[1000].protection is ProcessProtection.WARN
    assert rows[1000].can_terminate
    assert rows[2100].protection is ProcessProtection.NORMAL
    notepad = rows[2100]
    assert not notepad.high_cpu
    assert not notepad.high_memory


def test_critical_check_cached_per_process(penv: ProcEnv) -> None:
    calls: list[int] = []
    original = penv.manager._critical_check
    penv.manager._critical_check = lambda pid: calls.append(pid) or original(pid)  # type: ignore[func-returns-value]
    penv.manager.snapshot()
    penv.manager.snapshot()
    assert len(calls) == len(penv.procs)
