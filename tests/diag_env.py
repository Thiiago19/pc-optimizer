"""Dados falsos para Diagnóstico e Discos."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from pc_optimizer.core.elevation import Operation, OperationResult
from pc_optimizer.modules.diagnostics.checks import DiagnosticsService, DiagnosticsSources
from pc_optimizer.modules.disks.info import StorageReader, StorageSnapshot
from pc_optimizer.winsys.registry import MemoryRegistry
from pc_optimizer.winsys.services import ServiceState

PHYSICAL = [
    {"DeviceId": "0", "FriendlyName": "Samsung SSD 980", "MediaType": 4, "BusType": 17,
     "Size": 1_000_000_000_000, "HealthStatus": 0},
    {"DeviceId": "1", "FriendlyName": "WDC WD20", "MediaType": 3, "BusType": 11,
     "Size": 2_000_000_000_000, "HealthStatus": 1},
    {"DeviceId": "2", "FriendlyName": "Pendrive", "MediaType": 0, "BusType": 7,
     "Size": 32_000_000_000, "HealthStatus": 0},
]  # fmt: skip
VOLUMES = [
    {"DriveLetter": "C", "FileSystemLabel": "Windows", "FileSystem": "NTFS",
     "Size": 999_000_000_000, "SizeRemaining": 400_000_000_000, "HealthStatus": 0, "DriveType": 3},
    {"DriveLetter": "D", "FileSystemLabel": "Dados", "FileSystem": "NTFS",
     "Size": 2_000_000_000_000, "SizeRemaining": 1_000_000_000_000, "HealthStatus": 0,
     "DriveType": 3},
    {"DriveLetter": "E", "FileSystemLabel": "", "FileSystem": "FAT32",
     "Size": 32_000_000_000, "SizeRemaining": 1_000_000_000, "HealthStatus": 0, "DriveType": 3},
    {"DriveLetter": "F", "FileSystemLabel": "DVD", "FileSystem": "CDFS",
     "Size": 0, "SizeRemaining": 0, "HealthStatus": 0, "DriveType": 5},
    {"DriveLetter": None, "FileSystemLabel": "Recovery", "FileSystem": "NTFS",
     "Size": 1, "SizeRemaining": 1, "HealthStatus": 0, "DriveType": 3},
]  # fmt: skip
PARTITIONS = [
    {"DiskNumber": 0, "DriveLetter": "C"},
    {"DiskNumber": 0, "DriveLetter": "\x00"},
    {"DiskNumber": 1, "DriveLetter": "D"},
    {"DiskNumber": 2, "DriveLetter": "E"},
]


def fake_query(namespace: str, wql: str) -> list[dict[str, Any]]:
    if "MSFT_PhysicalDisk" in wql:
        return PHYSICAL
    if "MSFT_Volume" in wql:
        return VOLUMES
    if "MSFT_Partition" in wql:
        return PARTITIONS
    return []


def storage(registry: MemoryRegistry | None = None) -> StorageReader:
    return StorageReader(fake_query, registry or MemoryRegistry())


def snapshot() -> StorageSnapshot:
    return storage().read()


@dataclass
class FakeRunner:
    calls: list[tuple[Operation, str | None]] = field(default_factory=list)
    returncode: int = 0

    def run(self, op: Operation, volume: str | None = None) -> OperationResult:
        self.calls.append((op, volume))
        return OperationResult(op.value, volume, self.returncode, "saída", 0.0, 1.0)


def services(overrides: dict[str, ServiceState] | None = None):  # type: ignore[no-untyped-def]
    def get(name: str) -> ServiceState | None:
        if overrides and name in overrides:
            return overrides[name]
        manual = name in ("wuauserv", "BITS")
        return ServiceState(name, name, "stopped" if manual else "running",
                            "manual" if manual else "automatic")  # fmt: skip

    return get


def diagnostics(tmp: Path | None = None, **kw: Any) -> DiagnosticsService:
    src = DiagnosticsSources(
        registry=kw.get("registry", MemoryRegistry()),
        last_update=kw.get("last_update", lambda: datetime.now(UTC) - timedelta(days=5)),
        service=kw.get("service", services()),
        antivirus=kw.get("antivirus",
                         lambda: [{"displayName": "Microsoft Defender", "productState": 397568}]),
        events=kw.get("events", lambda _p, _i, _d: (0, None)),
        storage=kw.get("storage", snapshot),
    )  # fmt: skip
    return DiagnosticsService(src)
