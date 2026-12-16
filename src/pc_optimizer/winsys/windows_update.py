"""Histórico do Windows Update (somente leitura, via COM)."""

from __future__ import annotations

import sys
from datetime import UTC, datetime

_OPERATION_INSTALL = 1
_RESULT_SUCCEEDED = 2
_RESULT_SUCCEEDED_WITH_ERRORS = 3


def last_successful_install(max_entries: int = 200) -> datetime | None:
    """Data da última atualização instalada com sucesso, ou None se não houver."""
    if sys.platform != "win32":
        return None
    import pythoncom
    import pywintypes
    import win32com.client

    pythoncom.CoInitialize()
    try:
        session = win32com.client.Dispatch("Microsoft.Update.Session")
        searcher = session.CreateUpdateSearcher()
        total = int(searcher.GetTotalHistoryCount())
        if total == 0:
            return None
        latest: datetime | None = None
        for entry in searcher.QueryHistory(0, min(total, max_entries)):
            if entry.Operation != _OPERATION_INSTALL:
                continue
            if entry.ResultCode not in (_RESULT_SUCCEEDED, _RESULT_SUCCEEDED_WITH_ERRORS):
                continue
            when = datetime.fromtimestamp(entry.Date.timestamp(), tz=UTC)
            if latest is None or when > latest:
                latest = when
        return latest
    except pywintypes.com_error as exc:
        raise OSError(f"Windows Update: {exc}") from exc
