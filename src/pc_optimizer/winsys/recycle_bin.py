"""Consulta e esvaziamento da Lixeira de todas as unidades."""

from __future__ import annotations

import sys
from typing import Protocol


class RecycleBinOps(Protocol):
    def query(self) -> tuple[int, int]:
        """(bytes, quantidade de itens) na Lixeira de todas as unidades."""

    def empty(self) -> None:
        """Esvazia a Lixeira. Lança OSError em caso de falha."""


class WindowsRecycleBin:
    _SHERB_NOCONFIRMATION = 0x1
    _SHERB_NOPROGRESSUI = 0x2
    _SHERB_NOSOUND = 0x4
    _S_OK = 0
    _E_UNEXPECTED = -2147418113  # 0x8000FFFF: devolvido quando a Lixeira já está vazia

    def query(self) -> tuple[int, int]:
        if sys.platform != "win32":
            return (0, 0)
        import ctypes
        from ctypes import wintypes

        class SHQUERYRBINFO(ctypes.Structure):
            _fields_ = (
                ("cbSize", wintypes.DWORD),
                ("i64Size", ctypes.c_longlong),
                ("i64NumItems", ctypes.c_longlong),
            )

        info = SHQUERYRBINFO()
        info.cbSize = ctypes.sizeof(SHQUERYRBINFO)
        result = ctypes.windll.shell32.SHQueryRecycleBinW(None, ctypes.byref(info))
        if result != self._S_OK:
            raise OSError(result, f"SHQueryRecycleBinW falhou: 0x{result & 0xFFFFFFFF:X}")
        return (int(info.i64Size), int(info.i64NumItems))

    def empty(self) -> None:
        if sys.platform != "win32":
            raise OSError("Lixeira disponível apenas no Windows")
        import ctypes

        flags = self._SHERB_NOCONFIRMATION | self._SHERB_NOPROGRESSUI | self._SHERB_NOSOUND
        result = ctypes.windll.shell32.SHEmptyRecycleBinW(None, None, flags)
        if result not in (self._S_OK, self._E_UNEXPECTED):
            raise OSError(result, f"SHEmptyRecycleBinW falhou: 0x{result & 0xFFFFFFFF:X}")
