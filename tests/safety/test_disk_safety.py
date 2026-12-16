"""Segurança de Discos e Diagnóstico.

- SSD nunca é desfragmentado (nem pela interface, nem pelo auxiliar elevado).
- Reparos (SFC /SCANNOW, DISM /RestoreHealth) só rodam com confirmação explícita.
- O diagnóstico só lê: não chama o auxiliar elevado.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from pc_optimizer.core.elevation import SPECS, Operation, build_command, helper_main
from pc_optimizer.modules.disks.info import MediaType, optimization_for
from tests.diag_env import FakeRunner, diagnostics

pytestmark = pytest.mark.safety

SYS32 = Path("C:/Windows/System32")


@pytest.mark.parametrize("media", [m for m in MediaType if m is not MediaType.HDD])
def test_only_hdd_gets_defrag(media: MediaType) -> None:
    assert optimization_for(media) is not Operation.DISK_DEFRAG_HDD


def test_ssd_gets_trim_only() -> None:
    assert optimization_for(MediaType.SSD) is Operation.DISK_RETRIM
    command = build_command(Operation.DISK_RETRIM, "C:", SYS32)
    assert "/L" in command
    assert "/D" not in command
    assert "/O" not in command


@pytest.mark.parametrize("media", ["ssd", "unknown", "scm", None])
def test_helper_refuses_defrag_unless_hdd(tmp_path: Path, media: str | None) -> None:
    ran: list[list[str]] = []
    out = tmp_path / f"result-{'d' * 32}.json"
    code = helper_main(
        ["disk_defrag_hdd", "C:", str(out)],
        tmp_path,
        lambda _v: media,
        lambda c, _t: (ran.append(c), (0, b""))[1],  # type: ignore[func-returns-value]
        SYS32,
    )
    assert code == 0
    assert ran == []
    result = json.loads(out.read_text(encoding="utf-8"))
    assert result["refused"]
    assert "SSD" in result["refused"]


def test_helper_defrags_confirmed_hdd(tmp_path: Path) -> None:
    ran: list[list[str]] = []
    out = tmp_path / f"result-{'e' * 32}.json"
    helper_main(["disk_defrag_hdd", "D:", str(out)], tmp_path, lambda _v: "hdd",
                lambda c, _t: (ran.append(c), (0, b""))[1], SYS32)  # type: ignore[func-returns-value]  # fmt: skip
    assert ran == [[str(SYS32 / "defrag.exe"), "D:", "/D", "/V"]]


def test_no_chkdsk_repair_flags() -> None:
    command = build_command(Operation.CHKDSK_READONLY, "C:", SYS32)
    assert not {"/F", "/R", "/X", "/B", "/spotfix", "/scan"} & {c.upper() for c in command}


def test_verification_ops_do_not_repair() -> None:
    assert "/VERIFYONLY" in build_command(Operation.SFC_VERIFY, None, SYS32)
    for op in (Operation.DISM_CHECK, Operation.DISM_SCAN):
        assert "/RestoreHealth" not in build_command(op, None, SYS32)


@pytest.mark.parametrize(
    "op", [Operation.SFC_REPAIR, Operation.DISM_REPAIR, Operation.DISK_RETRIM,
           Operation.DISK_DEFRAG_HDD],
)  # fmt: skip
def test_changing_operations_are_flagged(op: Operation) -> None:
    assert SPECS[op].changes_system


def test_diagnostics_page_never_runs_elevated_operations(qtbot) -> None:  # type: ignore[no-untyped-def]
    from pc_optimizer.ui.pages.diagnostics import DiagnosticsPage

    runner = FakeRunner()
    page = DiagnosticsPage(diagnostics(), runner)
    qtbot.addWidget(page)
    page.run_now()
    assert page.findings
    assert runner.calls == []


def test_repair_requires_explicit_confirmation(qtbot) -> None:  # type: ignore[no-untyped-def]
    from pc_optimizer.ui.pages.diagnostics import DiagnosticsPage

    runner = FakeRunner()
    page = DiagnosticsPage(diagnostics(), runner)
    qtbot.addWidget(page)
    asked: list[bool] = []
    page.elevated.synchronous = True
    page.elevated.show_result = lambda _r: None
    page.elevated.confirm = lambda _t, changes: asked.append(changes) or False  # type: ignore[func-returns-value]
    page.op_buttons[Operation.SFC_REPAIR].click()
    page.op_buttons[Operation.DISM_REPAIR].click()
    assert asked == [True, True]
    assert runner.calls == []
