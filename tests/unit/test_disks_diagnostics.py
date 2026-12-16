"""Leitura de discos e verificações do Diagnóstico."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from pc_optimizer.modules.dashboard.health import Status
from pc_optimizer.modules.diagnostics import checks
from pc_optimizer.modules.disks.info import (
    FILESYSTEM_KEY,
    TRIM_VALUE,
    Health,
    MediaType,
    trim_enabled,
)
from pc_optimizer.winsys.event_log import build_xpath, parse_system_time
from pc_optimizer.winsys.registry import Hive, MemoryRegistry
from pc_optimizer.winsys.services import ServiceState
from tests.diag_env import diagnostics, services, snapshot


def test_physical_disks_parsed() -> None:
    snap = snapshot()
    assert [(d.number, d.media, d.bus, d.health) for d in snap.disks] == [
        (0, MediaType.SSD, "NVMe", Health.HEALTHY),
        (1, MediaType.HDD, "SATA", Health.WARNING),
        (2, MediaType.UNKNOWN, "USB", Health.HEALTHY),
    ]


def test_only_fixed_lettered_volumes_mapped_to_disks() -> None:
    snap = snapshot()
    assert [v.letter for v in snap.volumes] == ["C:", "D:", "E:"]
    media = {v.letter: snap.media_of(v) for v in snap.volumes}
    assert media == {"C:": MediaType.SSD, "D:": MediaType.HDD, "E:": MediaType.UNKNOWN}


def test_volume_spanning_mixed_disks_is_unknown() -> None:
    snap = snapshot()
    from dataclasses import replace

    spanned = replace(snap.volumes[0], disk_numbers=(0, 1))
    assert snap.media_of(spanned) is MediaType.UNKNOWN


@pytest.mark.parametrize(("value", "expected"), [(None, True), (0, True), (1, False)])
def test_trim(value: int | None, expected: bool) -> None:
    reg = MemoryRegistry()
    if value is not None:
        reg.put(Hive.HKLM, FILESYSTEM_KEY, TRIM_VALUE, value, 4)
    assert trim_enabled(reg) is expected


def test_pending_reboot() -> None:
    reg = MemoryRegistry()
    assert checks.pending_reboot(reg).status is Status.OK
    reg.add_key(Hive.HKLM, checks.REBOOT_KEYS[0])
    finding = checks.pending_reboot(reg)
    assert finding.status is Status.RECOMMENDATION
    assert "Windows Update" in finding.value


@pytest.mark.parametrize(
    ("days", "status"),
    [(5, Status.OK), (45, Status.RECOMMENDATION), (100, Status.ATTENTION)],
)
def test_update_history(days: int, status: Status) -> None:
    now = datetime(2026, 12, 16, tzinfo=UTC)
    assert checks.update_history(now - timedelta(days=days), now).status is status


def test_update_history_empty_is_attention() -> None:
    assert checks.update_history(None).status is Status.ATTENTION


def test_services_flag_stopped_and_disabled() -> None:
    assert checks.services_check(services()).status is Status.OK
    bad = services({
        "mpssvc": ServiceState("mpssvc", "Firewall", "stopped", "automatic"),
        "wuauserv": ServiceState("wuauserv", "WU", "stopped", "disabled"),
    })  # fmt: skip
    finding = checks.services_check(bad)
    assert finding.status is Status.ATTENTION
    assert "Firewall do Windows parado" in finding.value
    assert "Windows Update desativado" in finding.value
    assert "não altera serviços" in finding.advice


@pytest.mark.parametrize(
    ("state", "on", "updated"),
    [(397568, True, True), (397584, True, False), (393472, False, True)],
)
def test_decode_product_state(state: int, on: bool, updated: bool) -> None:
    assert checks.decode_product_state(state) == (on, updated)


def test_antivirus_check() -> None:
    assert checks.antivirus_check([]).status is Status.ATTENTION
    off = [{"displayName": "X", "productState": 393472}]
    assert checks.antivirus_check(off).status is Status.ATTENTION
    old = [{"displayName": "X", "productState": 397584}]
    assert checks.antivirus_check(old).status is Status.RECOMMENDATION


def test_event_checks_thresholds() -> None:
    counts = {"Microsoft-Windows-Kernel-Power": 1, "disk": 2}

    def count(provider: str, _ids: tuple[int, ...], _days: int) -> tuple[int, datetime | None]:
        return counts.get(provider, 0), datetime(2026, 12, 10, tzinfo=UTC)

    by_key = {f.key: f for f in checks.event_checks(count)}
    assert by_key["unexpected_shutdown"].status is Status.RECOMMENDATION
    assert by_key["disk_errors"].status is Status.ATTENTION
    assert by_key["bugcheck"].status is Status.OK


def test_event_read_error_is_not_verified() -> None:
    def fail(*_a: object) -> tuple[int, datetime | None]:
        raise OSError("acesso negado")

    assert all(f.status is None for f in checks.event_checks(fail))


def test_disk_checks_and_trim() -> None:
    by_key = {f.key: f for f in checks.disk_checks(snapshot())}
    assert by_key["disk:0"].status is Status.OK
    assert by_key["disk:1"].status is Status.ATTENTION
    assert by_key["trim"].status is Status.OK


def test_service_isolates_failures() -> None:
    def boom() -> list[dict[str, object]]:
        raise RuntimeError("WMI indisponível")

    findings = diagnostics(antivirus=boom).run()
    av = next(f for f in findings if f.key == "antivirus")
    assert av.status is None
    assert av.status_label == "Não verificado"
    assert any(f.key == "reboot" and f.status is Status.OK for f in findings)


def test_event_log_helpers() -> None:
    xpath = build_xpath("disk", (7, 51), 7)
    assert "Provider[@Name='disk']" in xpath
    assert "EventID=7 or EventID=51" in xpath
    assert "604800000" in xpath
    when = parse_system_time("<TimeCreated SystemTime='2026-12-10T08:30:00.1234567Z'/>")
    assert when == datetime(2026, 12, 10, 8, 30, 0, 123456, tzinfo=UTC)
    assert parse_system_time("<x/>") is None


def test_drive_letter_as_char16_number() -> None:
    from pc_optimizer.modules.disks.info import parse_volumes

    rows = [{"DriveLetter": 67, "FileSystem": "NTFS", "Size": 10, "SizeRemaining": 5,
             "HealthStatus": 0, "DriveType": 3},
            {"DriveLetter": 0, "FileSystem": "NTFS", "Size": 1, "SizeRemaining": 1,
             "HealthStatus": 0, "DriveType": 3}]  # fmt: skip
    volumes = parse_volumes(rows, [{"DiskNumber": 0, "DriveLetter": 67}])
    assert [(v.letter, v.disk_numbers) for v in volumes] == [("C:", (0,))]
