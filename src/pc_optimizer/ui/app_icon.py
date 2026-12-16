"""Ícone do aplicativo na janela e na barra de tarefas."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtGui import QIcon

from pc_optimizer.core.settings import current_executable, is_frozen

ICON_NAME = "app.png"


def app_icon_path() -> Path:
    """Onde está o PNG do ícone: junto do executável compilado, ou na árvore do código."""
    if is_frozen():
        return Path(current_executable()).resolve().parent / "resources" / ICON_NAME
    # src/pc_optimizer/ui/app_icon.py -> raiz do repositório
    return Path(__file__).resolve().parents[3] / "packaging" / ICON_NAME


def app_icon() -> QIcon:
    path = app_icon_path()
    return QIcon(str(path)) if path.is_file() else QIcon()
