"""Consultas de processo que o psutil não oferece."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

PROCESS_QUERY_LIMITED_INFORMATION = 0x1000


def is_process_critical(pid: int) -> bool:
    """True se o Windows marcou o processo como crítico (encerrá-lo trava o sistema).

    Usa ``IsProcessCritical`` (Windows 8.1+). Sem acesso ao processo, responde False e a
    proteção por nome continua valendo.
    """
    if sys.platform != "win32" or pid <= 0:
        return False
    import ctypes
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    kernel32.IsProcessCritical.restype = wintypes.BOOL
    kernel32.IsProcessCritical.argtypes = (wintypes.HANDLE, ctypes.POINTER(wintypes.BOOL))
    kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return False
    try:
        critical = wintypes.BOOL(False)
        if not kernel32.IsProcessCritical(handle, ctypes.byref(critical)):
            return False
        return bool(critical.value)
    finally:
        kernel32.CloseHandle(handle)


def reveal_in_explorer(path: Path) -> None:
    """Abre o Explorador com o arquivo selecionado. Não executa o arquivo."""
    if sys.platform != "win32":
        raise OSError("Disponível apenas no Windows")
    if not path.exists():
        raise FileNotFoundError(str(path))
    subprocess.Popen(["explorer.exe", "/select,", str(path)])  # noqa: S603, S607
