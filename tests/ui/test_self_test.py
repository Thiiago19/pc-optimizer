"""Autoteste do executável: monta a janela inteira sem exibi-la."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from pytestqt.qtbot import QtBot

from pc_optimizer import main


def test_self_test_builds_every_page(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(main, "check_environment", lambda: None)
    out = tmp_path / "self-test.json"
    assert main.self_test(out, data_dir=tmp_path / "data") is True
    report = json.loads(out.read_text(encoding="utf-8"))
    assert report["ok"] is True
    from pc_optimizer.ui.navigation import NAV_ENTRIES

    assert set(report["pages"]) == {e.key for e in NAV_ENTRIES}
