"""Operações de arquivo de baixo nível. Só o Guardião deve usar este módulo."""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Protocol


class FileOps(Protocol):
    """Remoção de um único arquivo já validado pelo Guardião."""

    def recycle(self, path: Path) -> None:
        """Envia para a Lixeira. Lança OSError em caso de falha."""

    def delete(self, path: Path) -> None:
        """Remove definitivamente. Lança OSError em caso de falha."""


class WindowsFileOps:
    """Implementação real via Shell do Windows."""

    # Constantes de shellapi.h
    _FO_DELETE = 0x0003
    _FOF_SILENT = 0x0004
    _FOF_NOCONFIRMATION = 0x0010
    _FOF_ALLOWUNDO = 0x0040
    _FOF_NOERRORUI = 0x0400
    # Se o arquivo não puder ir para a Lixeira (ex.: grande demais ou unidade sem Lixeira),
    # o Windows avisa o usuário em vez de apagar definitivamente em silêncio.
    _FOF_WANTNUKEWARNING = 0x4000

    def recycle(self, path: Path) -> None:
        if sys.platform != "win32":
            raise OSError("Lixeira disponível apenas no Windows")
        import ctypes
        from ctypes import wintypes

        class SHFILEOPSTRUCTW(ctypes.Structure):
            _fields_ = (
                ("hwnd", wintypes.HWND),
                ("wFunc", wintypes.UINT),
                ("pFrom", wintypes.LPCWSTR),
                ("pTo", wintypes.LPCWSTR),
                ("fFlags", ctypes.c_ushort),
                ("fAnyOperationsAborted", wintypes.BOOL),
                ("hNameMappings", ctypes.c_void_p),
                ("lpszProgressTitle", wintypes.LPCWSTR),
            )

        flags = (
            self._FOF_ALLOWUNDO
            | self._FOF_NOCONFIRMATION
            | self._FOF_SILENT
            | self._FOF_NOERRORUI
            | self._FOF_WANTNUKEWARNING
        )
        op = SHFILEOPSTRUCTW(
            hwnd=None,
            wFunc=self._FO_DELETE,
            pFrom=os.fspath(path) + "\0",  # a API exige lista terminada em dois nulos
            pTo=None,
            fFlags=flags,
        )
        result = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op))
        if result != 0:
            raise OSError(result, f"SHFileOperationW falhou com código 0x{result:X}")
        if op.fAnyOperationsAborted:
            raise OSError("operação cancelada pelo usuário")

    def delete(self, path: Path) -> None:
        path.unlink()
