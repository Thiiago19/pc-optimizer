"""Informações de executáveis: fabricante, descrição, versão e atalhos (.lnk)."""

from __future__ import annotations

import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True, slots=True)
class FileDetails:
    company: str | None = None
    description: str | None = None
    version: str | None = None


def file_details(path: Path) -> FileDetails:
    """Lê o recurso de versão do arquivo. Campos ausentes ficam None."""
    if sys.platform != "win32" or not path.is_file():
        return FileDetails()
    try:
        import win32api

        # Os stubs só aceitam chaves fixas; as chaves de texto dependem do idioma.
        get_info: Any = win32api.GetFileVersionInfo
        info = get_info(str(path), "\\VarFileInfo\\Translation")
        if not info:
            return FileDetails()
        lang, codepage = info[0]
        base = f"\\StringFileInfo\\{lang:04x}{codepage:04x}\\"

        def read(field: str) -> str | None:
            try:
                value = get_info(str(path), base + field)
            except Exception:  # campo ausente
                return None
            return str(value).strip() or None

        return FileDetails(read("CompanyName"), read("FileDescription"), read("FileVersion"))
    except Exception:  # arquivo sem recurso de versão ou sem acesso
        return FileDetails()


def resolve_shortcut(path: Path) -> tuple[Path | None, str]:
    """(alvo, argumentos) de um atalho .lnk; (None, "") se não for possível."""
    if sys.platform != "win32" or path.suffix.lower() != ".lnk":
        return (None, "")
    try:
        import pythoncom
        import win32com.client

        pythoncom.CoInitialize()  # pode rodar fora da thread principal
        shell = win32com.client.Dispatch("WScript.Shell")
        link = shell.CreateShortcut(str(path))
        target = str(link.TargetPath or "")
        return (Path(target) if target else None, str(link.Arguments or ""))
    except Exception:  # atalho corrompido ou COM indisponível
        return (None, "")
