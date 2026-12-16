"""Leitura das origens de inicialização."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest

from pc_optimizer.modules.startup.manager import (
    DISABLED_VALUE_PREFIX,
    ENABLED_VALUE,
    Source,
    StartupEntry,
    executable_from_command,
    is_enabled,
)
from tests.startup_env import StartupEnv, make_startup_env


@pytest.fixture
def senv(tmp_path: Path) -> Iterator[StartupEnv]:
    env = make_startup_env(tmp_path)
    yield env
    env.audit.close()


def by_name(entries: list[StartupEntry], name: str) -> StartupEntry:
    return next(e for e in entries if e.name == name)


@pytest.mark.parametrize(
    ("command", "expected"),
    [
        ('"C:\\Program Files\\App\\app.exe" --min', "C:\\Program Files\\App\\app.exe"),
        ("C:\\Program Files\\App\\app.exe --min", "C:\\Program Files\\App\\app.exe"),
        ("C:\\Tools\\run.cmd", "C:\\Tools\\run.cmd"),
        ("%WINDIR%\\system32\\x.exe /a", "C:\\Windows\\system32\\x.exe"),
        ("rundll32.exe shell32.dll,Control_RunDLL", "rundll32.exe"),
        ("", None),
        ('"unterminated', None),
    ],
)
def test_executable_from_command(command: str, expected: str | None) -> None:
    assert executable_from_command(command, {"windir": "C:\\Windows"}) == expected


def test_is_enabled_follows_task_manager_convention() -> None:
    assert is_enabled(None)
    assert is_enabled(b"")
    assert is_enabled(ENABLED_VALUE)
    assert is_enabled(bytes([0x06]) + bytes(11))
    assert not is_enabled(DISABLED_VALUE_PREFIX + bytes(8))
    assert not is_enabled(bytes([0x07]) + bytes(11))


def test_scan_reads_every_source(senv: StartupEnv) -> None:
    entries = senv.manager.scan()
    sources = {e.name: e.source for e in entries}
    assert sources["OneDrive"] is Source.RUN_USER
    assert sources["RtkAudio"] is Source.RUN_MACHINE
    assert sources["Steam32"] is Source.RUN_MACHINE_32
    assert sources["Setup"] is Source.RUNONCE_USER
    assert sources["Spotify.lnk"] is Source.FOLDER_USER
    assert sources["Backup.lnk"] is Source.FOLDER_COMMON
    assert sources["Updater"] is Source.TASK
    assert "desktop.ini" not in sources


def test_scan_reports_state_details_and_locks(senv: StartupEnv) -> None:
    entries = senv.manager.scan()
    assert not by_name(entries, "Discord").enabled
    assert by_name(entries, "OneDrive").enabled
    onedrive = by_name(entries, "OneDrive")
    assert onedrive.executable == "C:\\Users\\t\\OneDrive.exe"
    assert onedrive.details.company == "Fabricante OneDrive"
    spotify = by_name(entries, "Spotify.lnk")
    assert spotify.command == '"C:\\Apps\\Spotify.exe" --min'
    assert not by_name(entries, "SecurityHealth").can_change
    assert not by_name(entries, "Setup").can_change
    assert not by_name(entries, "Updater").can_change
    assert by_name(entries, "RtkAudio").can_change


def test_enabled_count_matches_task_manager_rules(senv: StartupEnv) -> None:
    entries = senv.manager.scan()
    counted = {e.name for e in entries if e.counts_as_startup}
    # Discord está desativado; RunOnce e tarefas não entram na contagem.
    assert counted == {"OneDrive", "SecurityHealth", "RtkAudio", "Steam32", "Spotify.lnk",
                       "Backup.lnk"}  # fmt: skip


def test_disabled_entries_listed_after_enabled(senv: StartupEnv) -> None:
    entries = senv.manager.scan()
    states = [e.enabled for e in entries]
    assert states == sorted(states, reverse=True)
