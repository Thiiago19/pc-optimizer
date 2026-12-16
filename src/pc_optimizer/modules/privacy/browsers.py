"""Detecção de perfis de navegadores instalados.

Só localiza pastas; quem decide o que pode ser removido são as regras de limpeza e o
Guardião. Cookies, senhas, sessões, favoritos e dados de formulário nunca entram em
nenhuma regra.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

import psutil


class Engine(StrEnum):
    CHROMIUM = "chromium"
    FIREFOX = "firefox"


@dataclass(frozen=True, slots=True)
class BrowserProfile:
    browser: str
    process: str  # nome do executável, para checar se está aberto
    engine: Engine
    profile_dir: Path
    profile_name: str

    @property
    def label(self) -> str:
        return f"{self.browser} ({self.profile_name})"


# (nome, executável, caminho de "User Data" relativo a %LOCALAPPDATA%)
CHROMIUM_BROWSERS: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    ("Google Chrome", "chrome.exe", ("Google", "Chrome", "User Data")),
    ("Microsoft Edge", "msedge.exe", ("Microsoft", "Edge", "User Data")),
    ("Brave", "brave.exe", ("BraveSoftware", "Brave-Browser", "User Data")),
    ("Vivaldi", "vivaldi.exe", ("Vivaldi", "User Data")),
)


def _chromium_profiles(user_data: Path) -> list[Path]:
    if not user_data.is_dir():
        return []
    found = []
    for child in sorted(user_data.iterdir()):
        if child.is_symlink() or not child.is_dir():
            continue
        if (child.name == "Default" or child.name.startswith("Profile ")) and (
            child / "Preferences"
        ).is_file():
            found.append(child)
    return found


def detect_profiles(local_appdata: Path) -> list[BrowserProfile]:
    profiles: list[BrowserProfile] = []
    for name, exe, rel in CHROMIUM_BROWSERS:
        for profile in _chromium_profiles(local_appdata.joinpath(*rel)):
            profiles.append(BrowserProfile(name, exe, Engine.CHROMIUM, profile, profile.name))
    firefox_root = local_appdata / "Mozilla" / "Firefox" / "Profiles"
    if firefox_root.is_dir():
        for profile in sorted(firefox_root.iterdir()):
            if profile.is_dir() and not profile.is_symlink():
                profiles.append(
                    BrowserProfile(
                        "Mozilla Firefox", "firefox.exe", Engine.FIREFOX, profile, profile.name
                    )
                )
    return profiles


def running_process_names() -> frozenset[str]:
    names: set[str] = set()
    for proc in psutil.process_iter(["name"]):
        name = proc.info.get("name")
        if isinstance(name, str):
            names.add(name.lower())
    return frozenset(names)


def browsers_running(profiles: Iterable[BrowserProfile], running: frozenset[str]) -> list[str]:
    return sorted({p.browser for p in profiles if p.process.lower() in running})
