"""Comandos simples sem privilégio: cache DNS e powercfg."""

from __future__ import annotations

import ctypes
import os
import subprocess
import sys
from pathlib import Path


def _system32() -> Path:
    return Path(os.environ.get("SYSTEMROOT", "C:\\Windows")) / "System32"


def _run(command: list[str], timeout: int = 30) -> tuple[int, str]:
    if sys.platform != "win32":
        raise OSError("Disponível apenas no Windows")
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    proc = subprocess.run(  # noqa: S603 (lista fixa, sem shell)
        command, capture_output=True, timeout=timeout, creationflags=flags, check=False
    )
    encoding = f"cp{ctypes.windll.kernel32.GetOEMCP()}"
    out = (proc.stdout + proc.stderr).decode(encoding, errors="replace")
    return proc.returncode, out


def flush_dns() -> tuple[int, str]:
    """ipconfig /flushdns: apaga só o cache de nomes; o Windows o recria sozinho."""
    return _run([str(_system32() / "ipconfig.exe"), "/flushdns"])


def powercfg(args: list[str]) -> tuple[int, str]:
    return _run([str(_system32() / "powercfg.exe"), *args])
