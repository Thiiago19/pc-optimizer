"""Leitura de discos físicos e volumes, e escolha segura da otimização.

Regra central: SSD nunca é desfragmentado. Para SSD a única otimização oferecida é o
TRIM (``defrag /L``); desfragmentação só para HD confirmado. Tipo desconhecido não
recebe nenhuma otimização.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from pc_optimizer.core.elevation import Operation
from pc_optimizer.winsys.registry import Hive, RegistryOps

FILESYSTEM_KEY = r"SYSTEM\CurrentControlSet\Control\FileSystem"
TRIM_VALUE = "DisableDeleteNotification"


class MediaType(StrEnum):
    SSD = "ssd"
    HDD = "hdd"
    SCM = "scm"
    UNKNOWN = "unknown"

    @property
    def label(self) -> str:
        return {
            MediaType.SSD: "SSD",
            MediaType.HDD: "HD",
            MediaType.SCM: "Memória persistente",
            MediaType.UNKNOWN: "Desconhecido",
        }[self]


_MEDIA = {3: MediaType.HDD, 4: MediaType.SSD, 5: MediaType.SCM}
_BUS = {1: "SCSI", 3: "ATA", 6: "Fibre Channel", 7: "USB", 8: "RAID", 9: "iSCSI",
        10: "SAS", 11: "SATA", 12: "SD", 13: "MMC", 15: "Virtual", 17: "NVMe"}  # fmt: skip


class Health(StrEnum):
    HEALTHY = "healthy"
    WARNING = "warning"
    UNHEALTHY = "unhealthy"
    UNKNOWN = "unknown"

    @property
    def label(self) -> str:
        return {
            Health.HEALTHY: "Saudável",
            Health.WARNING: "Alerta",
            Health.UNHEALTHY: "Com falha",
            Health.UNKNOWN: "Desconhecida",
        }[self]


_HEALTH = {0: Health.HEALTHY, 1: Health.WARNING, 2: Health.UNHEALTHY}


@dataclass(frozen=True, slots=True)
class PhysicalDisk:
    number: int
    name: str
    media: MediaType
    bus: str
    size: int
    health: Health


@dataclass(frozen=True, slots=True)
class Volume:
    letter: str  # "C:"
    label: str
    filesystem: str
    size: int
    free: int
    health: Health
    disk_numbers: tuple[int, ...]

    @property
    def used_percent(self) -> float:
        return 0.0 if self.size <= 0 else (self.size - self.free) * 100.0 / self.size


def _int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _letter(value: Any) -> str:
    """DriveLetter é char16 no WMI: chega como número (67) ou texto ("C")."""
    if isinstance(value, int):
        return chr(value).upper() if 65 <= value <= 90 or 97 <= value <= 122 else ""
    text = str(value or "").strip("\x00 ").upper()
    return text if len(text) == 1 and text.isalpha() else ""


def parse_physical_disks(rows: list[dict[str, Any]]) -> list[PhysicalDisk]:
    disks = []
    for row in rows:
        disks.append(
            PhysicalDisk(
                number=_int(row.get("DeviceId"), -1),
                name=str(row.get("FriendlyName") or "Disco"),
                media=_MEDIA.get(_int(row.get("MediaType")), MediaType.UNKNOWN),
                bus=_BUS.get(_int(row.get("BusType")), "Outro"),
                size=_int(row.get("Size")),
                health=_HEALTH.get(_int(row.get("HealthStatus"), 5), Health.UNKNOWN),
            )
        )
    return sorted(disks, key=lambda d: d.number)


def parse_volumes(
    volume_rows: list[dict[str, Any]], partition_rows: list[dict[str, Any]]
) -> list[Volume]:
    """Só volumes fixos com letra. Liga cada letra aos discos físicos que a compõem."""
    disks_by_letter: dict[str, set[int]] = {}
    for part in partition_rows:
        letter = _letter(part.get("DriveLetter"))
        if letter:
            disks_by_letter.setdefault(letter, set()).add(_int(part.get("DiskNumber"), -1))
    volumes = []
    for row in volume_rows:
        letter = _letter(row.get("DriveLetter"))
        if not letter or _int(row.get("DriveType")) != 3:  # 3 = disco fixo
            continue
        volumes.append(
            Volume(
                letter=f"{letter}:",
                label=str(row.get("FileSystemLabel") or ""),
                filesystem=str(row.get("FileSystem") or ""),
                size=_int(row.get("Size")),
                free=_int(row.get("SizeRemaining")),
                health=_HEALTH.get(_int(row.get("HealthStatus"), 5), Health.UNKNOWN),
                disk_numbers=tuple(sorted(disks_by_letter.get(letter, set()))),
            )
        )
    return sorted(volumes, key=lambda v: v.letter)


def volume_media(volume: Volume, disks: list[PhysicalDisk]) -> MediaType:
    """Tipo da unidade. Se for composta por discos de tipos diferentes: desconhecido."""
    kinds = {d.media for d in disks if d.number in volume.disk_numbers}
    if len(kinds) != 1:
        return MediaType.UNKNOWN
    return kinds.pop()


def optimization_for(media: MediaType) -> Operation | None:
    """SSD → TRIM; HD → desfragmentação; qualquer outro caso → nada."""
    if media is MediaType.SSD:
        return Operation.DISK_RETRIM
    if media is MediaType.HDD:
        return Operation.DISK_DEFRAG_HDD
    return None


def trim_enabled(registry: RegistryOps) -> bool | None:
    """TRIM do NTFS. Ausente = padrão do Windows (ativado). None se ilegível."""
    try:
        value = registry.get(Hive.HKLM, FILESYSTEM_KEY, TRIM_VALUE)
    except OSError:
        return None
    if value is None:
        return True
    return _int(value.data, 0) == 0


@dataclass(frozen=True, slots=True)
class StorageSnapshot:
    disks: list[PhysicalDisk]
    volumes: list[Volume]
    trim: bool | None

    def media_of(self, volume: Volume) -> MediaType:
        return volume_media(volume, self.disks)


Query = Callable[[str, str], list[dict[str, Any]]]


class StorageReader:
    def __init__(self, query: Query, registry: RegistryOps) -> None:
        self._query = query
        self._registry = registry

    def read(self) -> StorageSnapshot:
        from pc_optimizer.winsys.wmi import STORAGE_NS

        disks = parse_physical_disks(
            self._query(
                STORAGE_NS,
                "SELECT DeviceId, FriendlyName, MediaType, BusType, Size, HealthStatus "
                "FROM MSFT_PhysicalDisk",
            )
        )
        volumes = parse_volumes(
            self._query(
                STORAGE_NS,
                "SELECT DriveLetter, FileSystemLabel, FileSystem, Size, SizeRemaining, "
                "HealthStatus, DriveType FROM MSFT_Volume",
            ),
            self._query(STORAGE_NS, "SELECT DiskNumber, DriveLetter FROM MSFT_Partition"),
        )
        return StorageSnapshot(disks, volumes, trim_enabled(self._registry))

    def media_type_of(self, letter: str) -> str | None:
        """Usado pelo auxiliar elevado antes de desfragmentar."""
        snap = self.read()
        volume = next((v for v in snap.volumes if v.letter == letter.upper()), None)
        return None if volume is None else snap.media_of(volume).value
