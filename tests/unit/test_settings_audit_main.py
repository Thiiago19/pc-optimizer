from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from pc_optimizer.core.audit import AuditLog
from pc_optimizer.core.settings import Settings
from pc_optimizer.main import check_environment


def test_settings_roundtrip(tmp_path: Path) -> None:
    path = tmp_path / "s.json"
    Settings(theme="dark", monitor_interval_ms=2000).save(path)
    loaded = Settings.load(path)
    assert loaded.theme == "dark" and loaded.monitor_interval_ms == 2000


@pytest.mark.parametrize(
    "content",
    ["não é json", "[]", json.dumps({"theme": "neon", "monitor_interval_ms": 5})],
)
def test_settings_invalid_falls_back(tmp_path: Path, content: str) -> None:
    path = tmp_path / "s.json"
    path.write_text(content, encoding="utf-8")
    loaded = Settings.load(path)
    assert loaded.theme == "system" and loaded.monitor_interval_ms == 1000


def test_settings_missing_file(tmp_path: Path) -> None:
    assert Settings.load(tmp_path / "nao-existe.json") == Settings()


def test_audit_persists_across_instances(tmp_path: Path) -> None:
    log = AuditLog(tmp_path)
    log.record("x", plan_id="p1", value=1)
    log.close()
    again = AuditLog(tmp_path)
    events = again.events("p1")
    assert len(events) == 1
    assert events[0]["kind"] == "x" and events[0]["value"] == 1
    again.close()


def test_check_environment() -> None:
    problem = check_environment()
    if sys.platform == "win32":
        assert problem is None
    else:
        assert problem is not None and "Windows" in problem
