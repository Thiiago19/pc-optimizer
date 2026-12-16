"""Segurança do módulo Inicialização: nada é apagado e tudo é reversível."""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path

import pytest

from pc_optimizer.modules.startup.manager import (
    APPROVED_BASE,
    RUN_KEY,
    StartupEntry,
)
from pc_optimizer.winsys.registry import Hive
from tests.startup_env import StartupEnv, make_startup_env

pytestmark = pytest.mark.safety


@pytest.fixture
def senv(tmp_path: Path) -> Iterator[StartupEnv]:
    env = make_startup_env(tmp_path)
    yield env
    env.audit.close()


def entry(env: StartupEnv, name: str) -> StartupEntry:
    return next(e for e in env.manager.scan() if e.name == name)


def test_disable_then_enable_keeps_original_command(senv: StartupEnv) -> None:
    run_before = {v.name: v.data for v in senv.registry.values(Hive.HKCU, RUN_KEY)}
    senv.manager.set_enabled(entry(senv, "OneDrive"), False)
    assert not entry(senv, "OneDrive").enabled
    senv.manager.set_enabled(entry(senv, "OneDrive"), True)
    assert entry(senv, "OneDrive").enabled
    run_after = {v.name: v.data for v in senv.registry.values(Hive.HKCU, RUN_KEY)}
    assert run_after == run_before
    assert senv.registry.deletes == []
    # Só StartupApproved foi escrito.
    assert all(key.startswith(APPROVED_BASE) for _hive, key, _n in senv.registry.writes)


def test_startup_folder_file_is_never_touched(senv: StartupEnv) -> None:
    lnk = senv.folders.user / "Spotify.lnk"
    content = lnk.read_bytes()
    senv.manager.set_enabled(entry(senv, "Spotify.lnk"), False)
    assert lnk.read_bytes() == content
    assert not entry(senv, "Spotify.lnk").enabled
    assert senv.registry.writes == [(Hive.HKCU, f"{APPROVED_BASE}\\StartupFolder", "Spotify.lnk")]


def test_reenable_previously_disabled_entry(senv: StartupEnv) -> None:
    discord = entry(senv, "Discord")
    assert not discord.enabled
    senv.manager.set_enabled(discord, True)
    assert entry(senv, "Discord").enabled


@pytest.mark.parametrize("name", ["SecurityHealth", "Setup", "Updater"])
def test_locked_entries_are_never_changed(senv: StartupEnv, name: str) -> None:
    before = senv.snapshot()
    with pytest.raises(ValueError):
        senv.manager.set_enabled(entry(senv, name), False)
    assert senv.snapshot() == before
    assert senv.registry.writes == []
    assert not senv.backup.exists()


def test_backup_written_before_change(senv: StartupEnv) -> None:
    senv.manager.set_enabled(entry(senv, "Discord"), True)
    data = json.loads(senv.backup.read_text(encoding="utf-8"))
    assert data[-1]["entry"] == "Discord"
    assert data[-1]["before"].startswith("03000000")
    events = [e for e in senv.audit.events() if e["kind"] == "startup_changed"]
    assert events[-1]["entry"] == "Discord"
    assert events[-1]["enabled"] is True


def test_hklm_without_admin_fails_cleanly(senv: StartupEnv) -> None:
    senv.registry.read_only_hives.add(Hive.HKLM)
    before = senv.snapshot()
    with pytest.raises(PermissionError):
        senv.manager.set_enabled(entry(senv, "RtkAudio"), False)
    assert senv.snapshot() == before
    assert entry(senv, "RtkAudio").enabled
    kinds = [e["kind"] for e in senv.audit.events()]
    assert "startup_change_failed" in kinds
    assert "startup_changed" not in kinds


def test_corrupted_backup_file_does_not_block(senv: StartupEnv) -> None:
    senv.backup.parent.mkdir(parents=True)
    senv.backup.write_text("{not json", encoding="utf-8")
    senv.manager.set_enabled(entry(senv, "OneDrive"), False)
    assert isinstance(json.loads(senv.backup.read_text(encoding="utf-8")), list)
