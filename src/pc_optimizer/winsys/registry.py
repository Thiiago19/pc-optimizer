"""Acesso mínimo ao Registro do Windows.

Só leitura de chaves e escrita de valores binários de ``StartupApproved``. Não há
função para apagar chaves: o app não faz limpeza de Registro.
"""

from __future__ import annotations

import sys
from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol


class Hive(StrEnum):
    HKCU = "HKCU"
    HKLM = "HKLM"


class View(StrEnum):
    NATIVE = "64"  # visão de 64 bits
    WOW64 = "32"  # visão de 32 bits (WOW6432Node)


@dataclass(frozen=True, slots=True)
class RegValue:
    name: str
    data: object
    kind: int


class RegistryOps(Protocol):
    def values(self, hive: Hive, key: str, view: View = View.NATIVE) -> list[RegValue]:
        """Valores da chave; lista vazia se a chave não existir."""

    def get(self, hive: Hive, key: str, name: str, view: View = View.NATIVE) -> RegValue | None:
        """Um valor, ou None se não existir."""

    def key_exists(self, hive: Hive, key: str, view: View = View.NATIVE) -> bool:
        """True se a chave existir (somente leitura)."""

    def set_binary(self, hive: Hive, key: str, name: str, data: bytes) -> None:
        """Grava REG_BINARY, criando a chave se preciso. PermissionError sem privilégio."""

    def delete_value(self, hive: Hive, key: str, name: str) -> None:
        """Remove um valor (usado só para desfazer uma alteração do próprio app)."""


REG_BINARY = 3


class WindowsRegistry:
    def _open(self, hive: Hive, key: str, view: View, write: bool = False):  # type: ignore[no-untyped-def]
        import winreg

        root = winreg.HKEY_CURRENT_USER if hive is Hive.HKCU else winreg.HKEY_LOCAL_MACHINE
        access = winreg.KEY_READ | (
            winreg.KEY_WOW64_32KEY if view is View.WOW64 else winreg.KEY_WOW64_64KEY
        )
        if write:
            access |= winreg.KEY_SET_VALUE
            return winreg.CreateKeyEx(root, key, 0, access)
        return winreg.OpenKey(root, key, 0, access)

    def values(self, hive: Hive, key: str, view: View = View.NATIVE) -> list[RegValue]:
        if sys.platform != "win32":
            return []
        import winreg

        try:
            handle = self._open(hive, key, view)
        except OSError:
            return []
        result: list[RegValue] = []
        with handle:
            index = 0
            while True:
                try:
                    name, data, kind = winreg.EnumValue(handle, index)
                except OSError:
                    break
                result.append(RegValue(name, data, kind))
                index += 1
        return result

    def get(self, hive: Hive, key: str, name: str, view: View = View.NATIVE) -> RegValue | None:
        if sys.platform != "win32":
            return None
        import winreg

        try:
            with self._open(hive, key, view) as handle:
                data, kind = winreg.QueryValueEx(handle, name)
        except OSError:
            return None
        return RegValue(name, data, kind)

    def key_exists(self, hive: Hive, key: str, view: View = View.NATIVE) -> bool:
        if sys.platform != "win32":
            return False
        try:
            with self._open(hive, key, view):
                return True
        except FileNotFoundError:
            return False

    def set_binary(self, hive: Hive, key: str, name: str, data: bytes) -> None:
        if sys.platform != "win32":
            raise OSError("Registro disponível apenas no Windows")
        import winreg

        with self._open(hive, key, View.NATIVE, write=True) as handle:
            winreg.SetValueEx(handle, name, 0, winreg.REG_BINARY, data)

    def delete_value(self, hive: Hive, key: str, name: str) -> None:
        if sys.platform != "win32":
            raise OSError("Registro disponível apenas no Windows")
        import winreg

        with self._open(hive, key, View.NATIVE, write=True) as handle:
            winreg.DeleteValue(handle, name)


class MemoryRegistry:
    """Registro em memória para testes."""

    def __init__(self) -> None:
        self.data: dict[tuple[Hive, View, str], dict[str, RegValue]] = {}
        self.read_only_hives: set[Hive] = set()
        self.keys: set[tuple[Hive, View, str]] = set()

    def _k(self, hive: Hive, key: str, view: View) -> tuple[Hive, View, str]:
        return (hive, view, key.lower())

    def put(
        self, hive: Hive, key: str, name: str, data: object, kind: int = 1, view: View = View.NATIVE
    ) -> None:
        self.data.setdefault(self._k(hive, key, view), {})[name.lower()] = RegValue(
            name, data, kind
        )

    def values(self, hive: Hive, key: str, view: View = View.NATIVE) -> list[RegValue]:
        return list(self.data.get(self._k(hive, key, view), {}).values())

    def get(self, hive: Hive, key: str, name: str, view: View = View.NATIVE) -> RegValue | None:
        return self.data.get(self._k(hive, key, view), {}).get(name.lower())

    def key_exists(self, hive: Hive, key: str, view: View = View.NATIVE) -> bool:
        return self._k(hive, key, view) in self.data or self._k(hive, key, view) in self.keys

    def add_key(self, hive: Hive, key: str, view: View = View.NATIVE) -> None:
        self.keys.add(self._k(hive, key, view))

    def set_binary(self, hive: Hive, key: str, name: str, data: bytes) -> None:
        if hive in self.read_only_hives:
            raise PermissionError(5, "Acesso negado")
        self.put(hive, key, name, data, REG_BINARY)

    def delete_value(self, hive: Hive, key: str, name: str) -> None:
        if hive in self.read_only_hives:
            raise PermissionError(5, "Acesso negado")
        self.data.get(self._k(hive, key, View.NATIVE), {}).pop(name.lower(), None)
