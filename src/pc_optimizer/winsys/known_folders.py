"""Localização das pastas conhecidas do Windows (Documentos, Downloads, Temp etc.).

No Windows usa ``SHGetKnownFolderPath``, que respeita pastas redirecionadas
(por exemplo Documentos movidos para outra unidade ou para o OneDrive). Se a API
falhar, recorre às variáveis de ambiente.
"""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from pathlib import Path

# GUIDs oficiais (KNOWNFOLDERID) da documentação da Microsoft.
_FOLDERID = {
    "documents": "{FDD39AD0-238F-46AF-ADB4-6C85480369C7}",
    "pictures": "{33E28130-4E1E-4676-835A-98395C3BC3BB}",
    "videos": "{18989B1D-99B5-455B-841C-AB7C74E4DDFC}",
    "music": "{4BD8D571-6D19-48D3-BE97-422220080E43}",
    "downloads": "{374DE290-123F-4565-9164-39C4925E467B}",
    "desktop": "{B4BFCC3A-DB2C-424C-B029-7FE99A87C641}",
}


@dataclass(frozen=True, slots=True)
class KnownFolders:
    """Pastas relevantes para a proteção e as regras de limpeza."""

    profile: Path
    documents: Path
    pictures: Path
    videos: Path
    music: Path
    downloads: Path
    desktop: Path
    local_appdata: Path
    temp: Path
    windows: Path
    system_drive: Path
    program_files: tuple[Path, ...]
    onedrive: tuple[Path, ...] = ()

    def personal_folders(self) -> tuple[Path, ...]:
        return (
            self.documents,
            self.pictures,
            self.videos,
            self.music,
            self.downloads,
            self.desktop,
            *self.onedrive,
        )


def _env_path(name: str, default: str) -> Path:
    return Path(os.environ.get(name) or default)


def _shell_folder(key: str, fallback: Path) -> Path:
    if sys.platform != "win32":
        return fallback
    import ctypes
    import uuid
    from ctypes import wintypes

    class GUID(ctypes.Structure):
        _fields_ = (
            ("Data1", wintypes.DWORD),
            ("Data2", wintypes.WORD),
            ("Data3", wintypes.WORD),
            ("Data4", ctypes.c_ubyte * 8),
        )

    raw = uuid.UUID(_FOLDERID[key]).bytes_le
    guid = GUID.from_buffer_copy(raw)
    out = ctypes.c_wchar_p()
    shell32 = ctypes.windll.shell32
    ole32 = ctypes.windll.ole32
    try:
        result = shell32.SHGetKnownFolderPath(ctypes.byref(guid), 0, None, ctypes.byref(out))
        if result != 0 or not out.value:
            return fallback
        return Path(out.value)
    finally:
        ole32.CoTaskMemFree(out)


def detect() -> KnownFolders:
    """Detecta as pastas do usuário atual."""
    profile = _env_path("USERPROFILE", str(Path.home()))
    system_drive = Path((os.environ.get("SYSTEMDRIVE") or "C:") + os.sep)
    windows = _env_path("SYSTEMROOT", str(system_drive / "Windows"))
    program_files = tuple(
        dict.fromkeys(
            Path(value)
            for name in ("PROGRAMFILES", "PROGRAMFILES(X86)", "PROGRAMW6432")
            if (value := os.environ.get(name))
        )
    )
    onedrive = tuple(
        dict.fromkeys(
            Path(value)
            for name in ("ONEDRIVE", "ONEDRIVECONSUMER", "ONEDRIVECOMMERCIAL")
            if (value := os.environ.get(name))
        )
    )
    return KnownFolders(
        profile=profile,
        documents=_shell_folder("documents", profile / "Documents"),
        pictures=_shell_folder("pictures", profile / "Pictures"),
        videos=_shell_folder("videos", profile / "Videos"),
        music=_shell_folder("music", profile / "Music"),
        downloads=_shell_folder("downloads", profile / "Downloads"),
        desktop=_shell_folder("desktop", profile / "Desktop"),
        local_appdata=_env_path("LOCALAPPDATA", str(profile / "AppData" / "Local")),
        temp=_env_path("TEMP", str(profile / "AppData" / "Local" / "Temp")),
        windows=windows,
        system_drive=system_drive,
        program_files=program_files,
        onedrive=onedrive,
    )
