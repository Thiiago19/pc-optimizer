"""Contadores de confiabilidade (SMART) dos discos, lidos pelo auxiliar elevado.

O Windows expõe esses contadores em ``MSFT_StorageReliabilityCounter``, só para
administradores. Campos que o disco não informa ficam None (nada é estimado).
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import asdict, dataclass
from typing import Any

from pc_optimizer.modules.dashboard.health import Status

WEAR_ATTENTION = 90  # % de vida útil consumida (SSD)
FIELDS = {
    "Temperature": "temperature",
    "TemperatureMax": "temperature_max",
    "Wear": "wear",
    "PowerOnHours": "power_on_hours",
    "ReadErrorsTotal": "read_errors_total",
    "WriteErrorsTotal": "write_errors_total",
    "ReadErrorsUncorrected": "read_errors_uncorrected",
    "WriteErrorsUncorrected": "write_errors_uncorrected",
}


@dataclass(frozen=True, slots=True)
class DiskReliability:
    device_id: int
    temperature: int | None = None
    temperature_max: int | None = None
    wear: int | None = None
    power_on_hours: int | None = None
    read_errors_total: int | None = None
    write_errors_total: int | None = None
    read_errors_uncorrected: int | None = None
    write_errors_uncorrected: int | None = None

    def evaluate(self) -> tuple[Status, list[str]]:
        """Estado e motivos, só com o que o disco informou."""
        reasons = []
        uncorrected = (self.read_errors_uncorrected or 0) + (self.write_errors_uncorrected or 0)
        if uncorrected > 0:
            reasons.append(f"{uncorrected} erro(s) não corrigido(s)")
        if self.wear is not None and self.wear >= WEAR_ATTENTION:
            reasons.append(f"{self.wear}% da vida útil consumida")
        if (
            self.temperature is not None
            and self.temperature_max
            and self.temperature >= self.temperature_max
        ):
            reasons.append(f"temperatura {self.temperature} °C no limite do fabricante")
        return (Status.ATTENTION if reasons else Status.OK), reasons


def _value(raw: Any) -> int | None:
    try:
        value = int(raw)
    except (TypeError, ValueError):
        return None
    # 0 em temperatura máxima e similares significa "não informado" em vários discos.
    return value if value >= 0 else None


def parse_rows(rows: list[dict[str, Any]]) -> list[DiskReliability]:
    result = []
    for row in rows:
        try:
            device = int(row.get("DeviceId"))  # type: ignore[arg-type]
        except (TypeError, ValueError):
            continue
        values = {attr: _value(row.get(src)) for src, attr in FIELDS.items()}
        if values["temperature"] == 0:
            values["temperature"] = None
        if values["temperature_max"] == 0:
            values["temperature_max"] = None
        result.append(DiskReliability(device, **values))
    return sorted(result, key=lambda r: r.device_id)


def collect_json(query: Callable[[str, str], list[dict[str, Any]]]) -> str:
    """Executado dentro do auxiliar elevado: devolve JSON com os contadores."""
    from pc_optimizer.winsys.wmi import STORAGE_NS

    columns = ", ".join(["DeviceId", *FIELDS])
    wql = f"SELECT {columns} FROM MSFT_StorageReliabilityCounter"  # noqa: S608 (colunas fixas)
    rows = query(STORAGE_NS, wql)
    return json.dumps([asdict(r) for r in parse_rows(rows)])


def from_json(text: str) -> list[DiskReliability]:
    data = json.loads(text or "[]")
    if not isinstance(data, list):
        raise ValueError("formato inesperado")
    return [DiskReliability(**item) for item in data if isinstance(item, dict)]
