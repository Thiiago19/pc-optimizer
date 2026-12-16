"""Auxiliar elevado: lista fechada de operações, validação e resultado."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from pc_optimizer.core.audit import AuditLog
from pc_optimizer.core.elevation import (
    IN_PROCESS,
    SPECS,
    ElevatedRunner,
    ElevationCancelled,
    ElevationError,
    Operation,
    OperationResult,
    RefusedOperation,
    build_command,
    decode_output,
    helper_launch_command,
    helper_main,
)
from pc_optimizer.main import main

SYS32 = Path("C:/Windows/System32")


@pytest.mark.parametrize("op", [o for o in Operation if o not in IN_PROCESS])
def test_every_operation_has_fixed_command(op: Operation) -> None:
    volume = "c:" if SPECS[op].needs_volume else None
    command = build_command(op, volume, SYS32)
    assert SYS32 in Path(command[0]).parents
    if volume:
        assert "C:" in command


@pytest.mark.parametrize("bad", [None, "C", "C:\\", "C: /F", "CC:", "1:", "C:;del"])
def test_volume_validation(bad: str | None) -> None:
    with pytest.raises(RefusedOperation):
        build_command(Operation.CHKDSK_READONLY, bad, SYS32)


def test_operation_without_volume_rejects_one() -> None:
    with pytest.raises(RefusedOperation):
        build_command(Operation.SFC_VERIFY, "C:", SYS32)


def test_decode_utf16_and_progress() -> None:
    raw = "Verificação 10%\rVerificação 100%\r\nOK\r\n".encode("utf-16-le")
    assert decode_output(raw) == "Verificação 100%\nOK"
    assert decode_output("Disco ok\r\n\r\n\r\nfim".encode("cp850"), 850) == "Disco ok\n\nfim"
    assert decode_output(b"") == ""


def test_launch_command_from_source() -> None:
    _exe, params = helper_launch_command(Operation.CHKDSK_READONLY, "C:", Path("/x/result.json"))
    assert params.startswith("-m pc_optimizer --helper chkdsk_readonly C:")


def _helper(tmp_path: Path, args: list[str], media: str | None = "ssd") -> tuple[int, list]:  # type: ignore[type-arg]
    ran: list[list[str]] = []

    def run(command: list[str], _timeout: int) -> tuple[int, bytes]:
        ran.append(command)
        return 0, b"ok"

    code = helper_main(args, tmp_path, lambda _v: media, run, SYS32)
    return code, ran


def test_helper_runs_and_writes_result(tmp_path: Path) -> None:
    out = tmp_path / f"result-{'a' * 32}.json"
    code, ran = _helper(tmp_path, ["chkdsk_readonly", "D:", str(out)])
    assert code == 0
    assert ran == [[str(SYS32 / "chkdsk.exe"), "D:"]]
    data = json.loads(out.read_text(encoding="utf-8"))
    assert data["returncode"] == 0
    assert data["output"] == "ok"


@pytest.mark.parametrize(
    "args",
    [
        ["rm_rf", "C:"],
        ["format", "C:", "x"],
        ["sfc_verify"],
        ["chkdsk_readonly", "C:", "/tmp/elsewhere/result-" + "a" * 32 + ".json"],
    ],
)
def test_helper_rejects_bad_requests(tmp_path: Path, args: list[str]) -> None:
    code, ran = _helper(tmp_path, args)
    assert code == 2
    assert ran == []


def test_helper_rejects_bad_result_name(tmp_path: Path) -> None:
    code, ran = _helper(tmp_path, ["sfc_verify", str(tmp_path / "evil.json")])
    assert code == 2
    assert ran == []


def test_helper_never_overwrites(tmp_path: Path) -> None:
    out = tmp_path / f"result-{'b' * 32}.json"
    out.write_text("existente", encoding="utf-8")
    code, ran = _helper(tmp_path, ["sfc_verify", str(out)])
    assert code == 2
    assert ran == []
    assert out.read_text(encoding="utf-8") == "existente"


def test_main_helper_checks_folder_name(tmp_path: Path) -> None:
    assert main(["--helper", "sfc_verify", str(tmp_path / f"result-{'c' * 32}.json")]) == 2


def _runner(tmp_path: Path, audit: AuditLog, media: str = "hdd") -> ElevatedRunner:
    def launcher(_exe: str, params: str) -> int:
        args = params.split()[3:]  # remove "-m pc_optimizer --helper"
        return helper_main(args, tmp_path / "helper", lambda _v: media,
                           lambda _c, _t: (0, b"feito"), SYS32)  # fmt: skip

    return ElevatedRunner(tmp_path / "helper", audit, launcher)


def test_runner_roundtrip_and_audit(tmp_path: Path) -> None:
    audit = AuditLog(tmp_path / "audit")
    try:
        result = _runner(tmp_path, audit).run(Operation.CHKDSK_READONLY, "C:")
        assert isinstance(result, OperationResult)
        assert result.ok
        assert result.output == "feito"
        assert result.summary() == "Nenhum erro encontrado."
        kinds = [e["kind"] for e in audit.events()]
        assert kinds == ["elevated_started", "elevated_finished"]
        assert list((tmp_path / "helper").iterdir()) == []
    finally:
        audit.close()


def test_runner_validates_before_uac(tmp_path: Path) -> None:
    calls: list[str] = []
    runner = ElevatedRunner(tmp_path, None, lambda e, p: calls.append(p) or 0)  # type: ignore[func-returns-value]
    with pytest.raises(RefusedOperation):
        runner.run(Operation.DISK_RETRIM, "C:\\Windows")
    assert calls == []


def test_runner_uac_cancelled(tmp_path: Path) -> None:
    audit = AuditLog(tmp_path / "audit")

    def cancel(_e: str, _p: str) -> int:
        raise ElevationCancelled("recusado")

    try:
        with pytest.raises(ElevationCancelled):
            ElevatedRunner(tmp_path / "h", audit, cancel).run(Operation.SFC_VERIFY)
        assert audit.events()[-1]["kind"] == "elevated_not_started"
    finally:
        audit.close()


def test_runner_without_result_is_error(tmp_path: Path) -> None:
    with pytest.raises(ElevationError, match="sem resultado"):
        ElevatedRunner(tmp_path, None, lambda _e, _p: 2).run(Operation.SFC_VERIFY)


def test_restore_point_command_is_fixed() -> None:
    command = build_command(Operation.RESTORE_POINT, None, SYS32)
    assert command[-1] == (
        "Checkpoint-Computer -Description 'PC Optimizer' -RestorePointType MODIFY_SETTINGS"
    )
    assert "-NoProfile" in command


def test_in_process_operation_has_no_command() -> None:
    with pytest.raises(RefusedOperation):
        build_command(Operation.DISK_RELIABILITY, None, SYS32)


def test_helper_runs_in_process_handler(tmp_path: Path) -> None:
    out = tmp_path / f"result-{'f' * 32}.json"
    ran: list[list[str]] = []
    code = helper_main(["disk_reliability", str(out)], tmp_path, lambda _v: None,
                       lambda c, _t: (ran.append(c), (0, b""))[1], SYS32,  # type: ignore[func-returns-value]
                       in_process={Operation.DISK_RELIABILITY: lambda: "[]"})  # fmt: skip
    assert code == 0
    assert ran == []
    assert json.loads(out.read_text(encoding="utf-8"))["output"] == "[]"


def test_helper_without_in_process_handler_refuses(tmp_path: Path) -> None:
    out = tmp_path / f"result-{'9' * 32}.json"
    helper_main(["disk_reliability", str(out)], tmp_path, lambda _v: None)
    assert json.loads(out.read_text(encoding="utf-8"))["refused"]
