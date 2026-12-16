"""Planos de energia via powercfg. Trocar o plano é reversível pelo próprio app."""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass

from pc_optimizer.core.audit import AuditLog

_LINE = re.compile(
    r"([0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12})"
    r"\s*(?:\((.*)\))?\s*(\*)?\s*$"
)
GUID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")

# Run: (argumentos do powercfg) -> (código de saída, texto)
PowerRun = Callable[[list[str]], tuple[int, str]]


@dataclass(frozen=True, slots=True)
class PowerPlan:
    guid: str
    name: str
    active: bool


def parse_plans(text: str) -> list[PowerPlan]:
    """Lê a saída de ``powercfg /list`` (qualquer idioma: só GUID, parênteses e '*')."""
    plans = []
    for line in text.splitlines():
        match = _LINE.search(line.strip())
        if match:
            guid, name, star = match.groups()
            plans.append(PowerPlan(guid.lower(), (name or guid).strip(), star is not None))
    return plans


class PowerPlans:
    def __init__(self, run: PowerRun, audit: AuditLog | None = None) -> None:
        self._run = run
        self._audit = audit
        self.previous: str | None = None  # plano antes da última troca feita pelo app

    def list(self) -> list[PowerPlan]:
        code, text = self._run(["/list"])
        if code != 0:
            raise OSError(f"powercfg retornou {code}")
        return parse_plans(text)

    def activate(self, guid: str) -> None:
        guid = guid.lower()
        if not GUID_RE.match(guid):
            raise ValueError("Identificador de plano inválido")
        plans = self.list()
        if guid not in {p.guid for p in plans}:
            raise ValueError("Plano não encontrado")
        before = next((p.guid for p in plans if p.active), None)
        code, text = self._run(["/setactive", guid])
        if code != 0:
            raise OSError(text.strip() or f"powercfg retornou {code}")
        self.previous = before
        if self._audit is not None:
            self._audit.record("power_plan_changed", before=before, after=guid,
                               reversible=True)  # fmt: skip

    def restore_previous(self) -> str | None:
        if self.previous is None:
            return None
        target = self.previous
        self.activate(target)
        return target
