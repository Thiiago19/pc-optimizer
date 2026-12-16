"""Segurança do módulo Processos: processos protegidos nunca são encerrados."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import psutil
import pytest

from pc_optimizer.core.protection import ProcessProtection
from pc_optimizer.modules.processes.manager import (
    ProcessRow,
    ProtectedProcessError,
    TerminateResult,
)
from tests.startup_env import OWN_PID, ProcEnv, make_proc_env

pytestmark = pytest.mark.safety


@pytest.fixture
def penv(tmp_path: Path) -> Iterator[ProcEnv]:
    env = make_proc_env(tmp_path)
    yield env
    env.audit.close()


def row(env: ProcEnv, pid: int) -> ProcessRow:
    return next(r for r in env.manager.snapshot() if r.pid == pid)


@pytest.mark.parametrize("pid", [0, 4, 600, 700, 800, 900, 1100, OWN_PID])
def test_protected_processes_are_never_terminated(penv: ProcEnv, pid: int) -> None:
    target = row(penv, pid)
    assert not target.can_terminate
    with pytest.raises(ProtectedProcessError):
        penv.manager.terminate(target)
    assert all(p.terminated == 0 for p in penv.procs.values())


def test_kernel_critical_flag_wins_over_unknown_name(penv: ProcEnv) -> None:
    assert row(penv, 1100).protection is ProcessProtection.CRITICAL


def test_forged_row_is_rechecked_before_terminating(penv: ProcEnv) -> None:
    """Mesmo uma linha adulterada como NORMAL é reclassificada antes de encerrar."""
    real = row(penv, 700)
    forged = ProcessRow(**{**{f: getattr(real, f) for f in real.__slots__},
                           "protection": ProcessProtection.NORMAL})  # fmt: skip
    with pytest.raises(ProtectedProcessError):
        penv.manager.terminate(forged)
    assert penv.procs[700].terminated == 0


def test_process_that_became_critical_is_not_terminated(penv: ProcEnv) -> None:
    target = row(penv, 2100)
    penv.critical_pids.add(2100)
    with pytest.raises(ProtectedProcessError):
        penv.manager.terminate(target)
    assert penv.procs[2100].terminated == 0


def test_reused_pid_is_not_terminated(penv: ProcEnv) -> None:
    target = row(penv, 2100)
    penv.procs[2100]._created = 555.0  # outro programa recebeu o mesmo PID
    assert penv.manager.terminate(target) is TerminateResult.ALREADY_GONE
    assert penv.procs[2100].terminated == 0


def test_access_denied_becomes_permission_error(penv: ProcEnv) -> None:
    target = row(penv, 2100)
    penv.procs[2100].terminate_raises = psutil.AccessDenied(2100)
    with pytest.raises(PermissionError, match="administrador"):
        penv.manager.terminate(target)
    assert any(e["kind"] == "process_terminate_failed" for e in penv.audit.events())


def test_normal_process_is_terminated_and_audited(penv: ProcEnv) -> None:
    target = row(penv, 2100)
    assert penv.manager.terminate(target) is TerminateResult.TERMINATED
    assert penv.procs[2100].terminated == 1
    events = [e for e in penv.audit.events() if e["kind"] == "process_terminated"]
    assert events[-1]["pid"] == 2100


def test_slow_process_reports_still_running(penv: ProcEnv) -> None:
    penv.procs[2100].wait_raises = psutil.TimeoutExpired(5, 2100)
    assert penv.manager.terminate(row(penv, 2100)) is TerminateResult.STILL_RUNNING


def test_gone_process_reports_already_gone(penv: ProcEnv) -> None:
    target = row(penv, 2100)
    del penv.procs[2100]
    assert penv.manager.terminate(target) is TerminateResult.ALREADY_GONE
