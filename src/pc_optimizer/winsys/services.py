"""Estado de serviços do Windows (somente leitura: nada aqui altera serviços)."""

from __future__ import annotations

import sys
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class ServiceState:
    name: str
    display_name: str
    status: str  # running, stopped, ...
    start_type: str  # automatic, manual, disabled


def service_state(name: str) -> ServiceState | None:
    """None se o serviço não existir."""
    if sys.platform != "win32":
        return None
    import psutil

    try:
        info = psutil.win_service_get(name).as_dict()
    except psutil.NoSuchProcess:
        return None
    return ServiceState(
        name=name,
        display_name=str(info.get("display_name") or name),
        status=str(info.get("status") or ""),
        start_type=str(info.get("start_type") or ""),
    )
