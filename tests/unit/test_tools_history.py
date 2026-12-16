"""Ferramentas (energia, GPU, SMART) e Histórico."""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path

import pytest

from pc_optimizer.core.audit import AuditLog
from pc_optimizer.modules.dashboard.health import Status
from pc_optimizer.modules.disks.reliability import (
    DiskReliability,
    collect_json,
    from_json,
)
from pc_optimizer.modules.history.service import HistoryService, describe
from pc_optimizer.modules.tools.gpu import parse_nvidia_smi, read_gpu_temperatures
from pc_optimizer.modules.tools.power import PowerPlans, parse_plans
from pc_optimizer.modules.tools.shortcuts import TOOLS_BY_KEY, open_tool
from tests.startup_env import StartupEnv, make_startup_env

BALANCED = "381b4222-f694-41f0-9685-ff5bb260df2e"
HIGH = "8c5e7fda-e8bf-4a96-9a85-a6e23a8c635c"
POWERCFG_PT = f"""
Esquemas de Energia Existentes (* Ativo)
-----------------------------------
GUID do Esquema de Energia: {BALANCED}  (Equilibrado) *
GUID do Esquema de Energia: {HIGH}  (Alto desempenho)
GUID do Esquema de Energia: a1841308-3541-4fab-bc81-f71556f20b4a  (Economia de energia)
"""


class FakePowercfg:
    def __init__(self) -> None:
        self.active = BALANCED
        self.calls: list[list[str]] = []

    def __call__(self, args: list[str]) -> tuple[int, str]:
        self.calls.append(args)
        if args[0] == "/list":
            text = POWERCFG_PT.replace(" *", "")
            text = text.replace(f"{self.active}  (", f"{self.active}  (").replace(
                f"{self.active}  ({self._name(self.active)})",
                f"{self.active}  ({self._name(self.active)}) *",
            )
            return 0, text
        if args[0] == "/setactive":
            self.active = args[1]
            return 0, ""
        return 1, "?"

    @staticmethod
    def _name(guid: str) -> str:
        return {BALANCED: "Equilibrado", HIGH: "Alto desempenho"}.get(guid, "Economia de energia")


@pytest.fixture
def audit(tmp_path: Path) -> Iterator[AuditLog]:
    log = AuditLog(tmp_path / "audit")
    yield log
    log.close()


@pytest.fixture
def senv(tmp_path: Path) -> Iterator[StartupEnv]:
    env = make_startup_env(tmp_path)
    yield env
    env.audit.close()


def test_parse_power_plans_any_language() -> None:
    plans = parse_plans(POWERCFG_PT)
    assert [(p.name, p.active) for p in plans] == [
        ("Equilibrado", True), ("Alto desempenho", False), ("Economia de energia", False),
    ]  # fmt: skip


def test_activate_and_restore_power_plan(audit: AuditLog) -> None:
    fake = FakePowercfg()
    power = PowerPlans(fake, audit)
    power.activate(HIGH)
    assert fake.active == HIGH
    assert power.previous == BALANCED
    assert audit.events()[-1]["kind"] == "power_plan_changed"
    assert power.restore_previous() == BALANCED
    assert fake.active == BALANCED


@pytest.mark.parametrize("bad", ["x", "381b4222; del", "00000000-0000-0000-0000-000000000000"])
def test_activate_rejects_unknown_plans(audit: AuditLog, bad: str) -> None:
    fake = FakePowercfg()
    with pytest.raises(ValueError):
        PowerPlans(fake, audit).activate(bad)
    assert all(c[0] != "/setactive" for c in fake.calls)


def test_nvidia_smi_parsing() -> None:
    text = "NVIDIA GeForce RTX 4070, 52\nNVIDIA, Quadro, 61\nlixo\nGPU, [N/A]\n"
    readings = parse_nvidia_smi(text)
    assert [(r.name, r.celsius) for r in readings] == [
        ("NVIDIA GeForce RTX 4070", 52), ("NVIDIA, Quadro", 61),
    ]  # fmt: skip


def test_no_nvidia_returns_none() -> None:
    assert read_gpu_temperatures(lambda: None) is None


def test_reliability_parse_and_evaluate() -> None:
    rows = [
        {"DeviceId": "0", "Temperature": 41, "TemperatureMax": 70, "Wear": 3,
         "PowerOnHours": 5123, "ReadErrorsUncorrected": 0, "WriteErrorsUncorrected": 0},
        {"DeviceId": "1", "Temperature": 0, "TemperatureMax": 0, "Wear": 95,
         "ReadErrorsUncorrected": 2},
        {"DeviceId": None},
    ]  # fmt: skip
    data = from_json(collect_json(lambda _ns, _q: rows))
    assert [r.device_id for r in data] == [0, 1]
    assert data[0].evaluate() == (Status.OK, [])
    assert data[1].temperature is None
    status, reasons = data[1].evaluate()
    assert status is Status.ATTENTION
    assert reasons == ["2 erro(s) não corrigido(s)", "95% da vida útil consumida"]


def test_reliability_hot_disk() -> None:
    status, reasons = DiskReliability(0, temperature=75, temperature_max=70).evaluate()
    assert status is Status.ATTENTION
    assert "75 °C" in reasons[0]


def test_reliability_bad_json() -> None:
    with pytest.raises(ValueError):
        from_json(json.dumps({"a": 1}))


def test_windows_tools_are_fixed_list() -> None:
    assert "taskmgr" in TOOLS_BY_KEY
    with pytest.raises(KeyError):
        open_tool("cmd")


def test_history_describes_and_hides_item_events(audit: AuditLog) -> None:
    audit.record("plan_started", plan_id="p")
    audit.record("item", plan_id="p", path="x")
    audit.record("plan_finished", plan_id="p", removed=3, bytes_removed=2048, refused=1,
                 reversible=True)  # fmt: skip
    audit.record("elevated_finished", operation="chkdsk_readonly", volume="C:", returncode=0)
    entries = HistoryService(audit).entries()
    assert [e.title for e in entries] == ["Verificar erros na unidade (C:)", "Limpeza concluída"]
    assert "3 arquivo(s)" in entries[1].detail
    assert "Lixeira" in entries[1].detail
    assert describe(0, {"kind": "algo_novo", "at": "x"}) is not None


def test_history_undo_startup_change(senv: StartupEnv) -> None:
    entry = next(e for e in senv.manager.scan() if e.name == "OneDrive")
    senv.manager.set_enabled(entry, False)
    service = HistoryService(senv.audit, senv.manager)
    change = next(e for e in service.entries() if e.undo_kind == "startup")
    assert service.can_undo(change)
    assert "reativado" in service.undo(change)
    assert next(e for e in senv.manager.scan() if e.name == "OneDrive").enabled
    assert senv.audit.events()[-1]["kind"] == "undo"


def test_history_undo_already_reverted(senv: StartupEnv) -> None:
    entry = next(e for e in senv.manager.scan() if e.name == "OneDrive")
    senv.manager.set_enabled(entry, False)
    service = HistoryService(senv.audit, senv.manager)
    change = next(e for e in service.entries() if e.undo_kind == "startup")
    service.undo(change)
    assert "já está ativo" in service.undo(change)


def test_history_undo_power(audit: AuditLog) -> None:
    fake = FakePowercfg()
    power = PowerPlans(fake, audit)
    power.activate(HIGH)
    service = HistoryService(audit, power=power)
    change = next(e for e in service.entries() if e.undo_kind == "power")
    service.undo(change)
    assert fake.active == BALANCED


def test_history_cannot_undo_cleanup(audit: AuditLog) -> None:
    audit.record("plan_finished", plan_id="p", removed=1, bytes_removed=1, reversible=True)
    service = HistoryService(audit)
    entry = service.entries()[0]
    assert not service.can_undo(entry)
    with pytest.raises(ValueError):
        service.undo(entry)
