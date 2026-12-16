"""Locais de dados do app e configurações do usuário."""

from __future__ import annotations

import json
import os
import sys
from dataclasses import asdict, dataclass, fields
from pathlib import Path
from typing import Any

APP_DIR_NAME = "PCOptimizer"


PORTABLE_FLAG = "portable.flag"


def is_frozen() -> bool:
    """True quando roda como executável compilado (Nuitka) e não como script Python."""
    return bool(getattr(sys, "frozen", False)) or "__compiled__" in globals()


def portable_data_dir(executable: Path | None = None) -> Path | None:
    """Pasta de dados da versão portátil, ou None se não for a versão portátil.

    A versão portátil é o executável compilado com o arquivo portable.flag ao lado.
    Os dados ficam numa pasta PCOptimizer junto do executável, e nada vai para o
    perfil do usuário. Rodando como script, a marca é ignorada.
    """
    if executable is None:
        if not is_frozen():
            return None
        executable = Path(sys.executable)
    folder = executable.resolve().parent
    if (folder / PORTABLE_FLAG).is_file():
        return folder / APP_DIR_NAME
    return None


def app_data_dir() -> Path:
    """Pasta de dados do app (configurações, auditoria, backups, logs)."""
    portable = portable_data_dir()
    if portable is not None:
        return portable
    if sys.platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
    else:
        base = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    return base / APP_DIR_NAME


@dataclass(slots=True)
class Settings:
    theme: str = "system"  # system | light | dark
    recycle_by_default: bool = True
    monitor_interval_ms: int = 1000
    gpu_temperature: bool = False  # opcional, desligado por padrão

    @classmethod
    def load(cls, path: Path) -> Settings:
        """Carrega de JSON. Valores ausentes ou inválidos voltam ao padrão."""
        try:
            raw: Any = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return cls()
        if not isinstance(raw, dict):
            return cls()
        defaults = cls()
        kwargs: dict[str, Any] = {}
        for f in fields(cls):
            value = raw.get(f.name)
            default = getattr(defaults, f.name)
            if isinstance(value, type(default)):
                kwargs[f.name] = value
        settings = cls(**kwargs)
        if settings.theme not in ("system", "light", "dark"):
            settings.theme = "system"
        if not 250 <= settings.monitor_interval_ms <= 10_000:
            settings.monitor_interval_ms = 1000
        return settings

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(asdict(self), indent=2), encoding="utf-8")
        tmp.replace(path)
