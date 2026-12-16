"""Ponto de entrada do PC Optimizer."""

from __future__ import annotations

import logging
import platform
import struct
import sys

from pc_optimizer import APP_NAME, __version__
from pc_optimizer.core.logging_setup import configure_logging
from pc_optimizer.core.privileges import is_admin
from pc_optimizer.core.settings import app_data_dir

log = logging.getLogger(__name__)


def check_environment() -> str | None:
    """Motivo pelo qual o app não pode rodar aqui, ou None."""
    if sys.platform != "win32":
        return f"{APP_NAME} funciona apenas no Windows."
    if struct.calcsize("P") * 8 != 64:
        return f"{APP_NAME} requer Windows 64 bits."
    build = sys.getwindowsversion().build
    if build < 10240:
        return f"{APP_NAME} requer Windows 10 ou 11."
    return None


def main() -> int:
    data_dir = app_data_dir()
    configure_logging(data_dir / "logs")
    log.info("%s %s em %s (admin=%s)", APP_NAME, __version__, platform.platform(), is_admin())
    problem = check_environment()
    if problem:
        print(problem, file=sys.stderr)
        return 1
    # A interface gráfica chega na Entrega 1.
    print(f"{APP_NAME} {__version__}: interface gráfica disponível a partir da Entrega 1.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
