"""Consultas WMI somente leitura (via pywin32, sem dependência extra)."""

from __future__ import annotations

import logging
import sys
from typing import Any

log = logging.getLogger(__name__)

STORAGE_NS = r"root\Microsoft\Windows\Storage"
SECURITY_CENTER_NS = r"root\SecurityCenter2"


def query(namespace: str, wql: str) -> list[dict[str, Any]]:
    """Linhas como dicionários. Lista vazia fora do Windows; OSError em falha."""
    if sys.platform != "win32":
        return []
    import pythoncom
    import pywintypes
    import win32com.client

    pythoncom.CoInitialize()  # pode rodar fora da thread principal
    try:
        service = win32com.client.GetObject(
            f"winmgmts:{{impersonationLevel=impersonate}}!\\\\.\\{namespace}"
        )
        rows = service.ExecQuery(wql)
        return [{p.Name: p.Value for p in row.Properties_} for row in rows]
    except pywintypes.com_error as exc:
        raise OSError(f"WMI {namespace}: {exc}") from exc
