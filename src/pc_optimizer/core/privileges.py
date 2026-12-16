"""Detecção de privilégios. A janela principal nunca roda elevada.

Funções que exigem administrador são sinalizadas na interface e, a partir da
Entrega 4, executadas por um processo auxiliar elevado de propósito único.
"""

from __future__ import annotations

import os
import sys


def is_admin() -> bool:
    """True se o processo atual tem privilégios de administrador."""
    if sys.platform == "win32":
        import ctypes

        try:
            return bool(ctypes.windll.shell32.IsUserAnAdmin())
        except OSError:
            return False
    return os.geteuid() == 0


ADMIN_REQUIRED_MESSAGE = (
    "Esta verificação precisa de privilégios de administrador. "
    "Ao continuar, o Windows vai pedir confirmação."
)
