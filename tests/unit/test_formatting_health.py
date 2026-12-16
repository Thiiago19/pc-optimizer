from __future__ import annotations

from dataclasses import replace

import pytest

from pc_optimizer.modules.dashboard.health import (
    MEMORY_HIGH_SECONDS,
    HealthEvaluator,
    Status,
)
from pc_optimizer.services.monitor import DiskUsage, SystemSnapshot
from pc_optimizer.utils.formatting import format_bytes, format_rate, format_uptime

GB = 1024**3


def snap(
    *,
    t: float = 1_000_000.0,
    mem: float = 40.0,
    free_gb: float = 200,
    total_gb: float = 500,
    boot_days: float = 1,
    extra: tuple[DiskUsage, ...] = (),
) -> SystemSnapshot:
    total = int(total_gb * GB)
    free = int(free_gb * GB)
    system = DiskUsage("C:\\", "C:\\", "NTFS", total, total - free, free)
    return SystemSnapshot(
        timestamp=t,
        cpu_percent=10,
        cpu_count=8,
        memory_total=16 * GB,
        memory_used=int(16 * GB * mem / 100),
        memory_percent=mem,
        disk_read_bps=0,
        disk_write_bps=0,
        disk_busy_percent=0,
        disks=(system, *extra),
        boot_time=t - boot_days * 86400,
        process_count=200,
        system_drive="C:\\",
    )


def test_formatting() -> None:
    assert format_bytes(512) == "512 B"
    assert format_bytes(1536) == "1,5 KB"
    assert format_bytes(5 * GB) == "5,0 GB"
    assert format_rate(None) == "—"
    assert format_uptime(90) == "1 min"
    assert format_uptime(2 * 86400 + 3 * 3600 + 120) == "2 d 3 h 2 min"


def test_all_ok() -> None:
    report = HealthEvaluator().evaluate(snap())
    assert report.overall is Status.OK
    assert report.worst() == ()


@pytest.mark.parametrize(
    ("free_gb", "total_gb", "expected"),
    [
        (20, 500, Status.CRITICAL),  # 4% livre
        (40, 500, Status.ATTENTION),  # 8% livre
        (12, 100, Status.ATTENTION),  # 12% livre, mas menos de 15 GB
        (100, 500, Status.OK),
    ],
)
def test_system_disk_thresholds(free_gb: float, total_gb: float, expected: Status) -> None:
    report = HealthEvaluator().evaluate(snap(free_gb=free_gb, total_gb=total_gb))
    check = next(c for c in report.checks if c.key == "system_disk")
    assert check.status is expected
    assert report.overall is expected


def test_memory_needs_five_sustained_minutes() -> None:
    ev = HealthEvaluator()
    start = 1_000_000.0
    report = None
    for i in range(0, MEMORY_HIGH_SECONDS, 10):
        report = ev.evaluate(snap(t=start + i, mem=95))
    assert report is not None
    assert next(c for c in report.checks if c.key == "memory").status is Status.OK
    report = ev.evaluate(snap(t=start + MEMORY_HIGH_SECONDS, mem=95))
    assert next(c for c in report.checks if c.key == "memory").status is Status.ATTENTION


def test_memory_dip_resets_attention() -> None:
    ev = HealthEvaluator()
    start = 1_000_000.0
    for i in range(0, MEMORY_HIGH_SECONDS + 10, 10):
        mem = 50 if i == 150 else 95
        report = ev.evaluate(snap(t=start + i, mem=mem))
    assert next(c for c in report.checks if c.key == "memory").status is Status.OK


def test_long_uptime_is_recommendation() -> None:
    report = HealthEvaluator().evaluate(snap(boot_days=20))
    assert report.overall is Status.RECOMMENDATION


def test_other_disk_low_space() -> None:
    d = DiskUsage("D:\\", "D:\\", "NTFS", 100 * GB, 98 * GB, 2 * GB)
    report = HealthEvaluator().evaluate(snap(extra=(d,)))
    check = next(c for c in report.checks if c.key == "disk:D:\\")
    assert check.status is Status.ATTENTION


def test_missing_disk_info_is_not_invented() -> None:
    report = HealthEvaluator().evaluate(replace(snap(), disks=()))
    check = next(c for c in report.checks if c.key == "system_disk")
    assert check.value == "não disponível"


def test_every_check_states_its_criterion() -> None:
    for check in HealthEvaluator().evaluate(snap(boot_days=30)).checks:
        assert check.criterion
