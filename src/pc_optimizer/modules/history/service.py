"""Histórico legível das operações e desfazer o que é reversível.

Fonte única: a auditoria. Eventos por arquivo (``item``) não aparecem aqui; o resumo
de cada limpeza sim. Desfazer existe para mudanças de inicialização e de plano de
energia; limpezas enviadas à Lixeira são restauradas pela própria Lixeira.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any

from pc_optimizer.core.audit import AuditLog
from pc_optimizer.core.elevation import SPECS, Operation
from pc_optimizer.modules.startup.manager import Source, StartupManager
from pc_optimizer.modules.tools.power import PowerPlans
from pc_optimizer.utils.formatting import format_bytes

HIDDEN = frozenset({"item", "plan_started", "elevated_started"})


@dataclass(frozen=True, slots=True)
class HistoryEntry:
    index: int  # posição na auditoria
    at: datetime | None
    title: str
    detail: str
    undo_kind: str | None = None  # "startup" | "power"
    data: dict[str, Any] | None = None


def _op_label(value: object) -> str:
    try:
        return SPECS[Operation(str(value))].label
    except ValueError:
        return str(value)


def describe(index: int, event: dict[str, Any]) -> HistoryEntry | None:
    kind = event.get("kind", "")
    if kind in HIDDEN:
        return None
    try:
        at = datetime.fromisoformat(str(event.get("at"))).astimezone()
    except ValueError:
        at = None
    e = event
    if kind == "plan_finished":
        where = "Lixeira" if e.get("reversible") else "exclusão definitiva"
        return HistoryEntry(index, at, "Limpeza concluída",
                            f"{e.get('removed', 0)} arquivo(s), "
                            f"{format_bytes(e.get('bytes_removed', 0) or 0)} ({where}); "
                            f"{e.get('refused', 0)} recusado(s) pela proteção")  # fmt: skip
    if kind == "plan_rejected":
        return HistoryEntry(index, at, "Limpeza recusada", "aprovação inválida; nada removido")
    if kind == "recycle_bin_emptied":
        size = format_bytes(e.get("bytes", 0) or 0)
        return HistoryEntry(index, at, "Lixeira esvaziada", f"{e.get('items', 0)} item(ns), {size}")
    if kind == "startup_changed":
        state = "reativado" if e.get("enabled") else "desativado"
        return HistoryEntry(index, at, f"Inicialização: {e.get('entry')} {state}",
                            str(e.get("command", "")), "startup", e)  # fmt: skip
    if kind == "startup_change_failed":
        return HistoryEntry(index, at, f"Inicialização: falha em {e.get('entry')}",
                            str(e.get("error", "")))  # fmt: skip
    if kind == "process_terminated":
        return HistoryEntry(index, at, f"Processo encerrado: {e.get('name')}",
                            f"PID {e.get('pid')} · resultado: {e.get('result')}")  # fmt: skip
    if kind == "process_terminate_failed":
        return HistoryEntry(index, at, f"Encerrar {e.get('name')}: acesso negado", "")
    if kind == "elevated_finished":
        vol = f" ({e['volume']})" if e.get("volume") else ""
        result = (f"recusado: {e['refused']}" if e.get("refused")
                  else f"código {e.get('returncode')}")  # fmt: skip
        return HistoryEntry(index, at, f"{_op_label(e.get('operation'))}{vol}", result)
    if kind == "elevated_not_started":
        return HistoryEntry(index, at, f"{_op_label(e.get('operation'))}: não iniciado",
                            str(e.get("error", "")))  # fmt: skip
    if kind == "power_plan_changed":
        return HistoryEntry(index, at, "Plano de energia alterado",
                            f"{e.get('before')} → {e.get('after')}", "power", e)  # fmt: skip
    if kind == "undo":
        return HistoryEntry(index, at, "Desfeito", str(e.get("what", "")))
    return HistoryEntry(index, at, kind.replace("_", " ").capitalize(), "")


class HistoryService:
    def __init__(
        self,
        audit: AuditLog,
        startup: StartupManager | None = None,
        power: PowerPlans | None = None,
    ) -> None:
        self._audit = audit
        self._startup = startup
        self._power = power

    def entries(self, limit: int = 500) -> list[HistoryEntry]:
        events = self._audit.events()
        result = []
        for index, event in enumerate(events):
            entry = describe(index, event)
            if entry is not None:
                result.append(entry)
        return list(reversed(result))[:limit]

    def can_undo(self, entry: HistoryEntry) -> bool:
        if entry.undo_kind == "startup":
            return self._startup is not None
        if entry.undo_kind == "power":
            return self._power is not None and bool((entry.data or {}).get("before"))
        return False

    def undo(self, entry: HistoryEntry) -> str:
        """Devolve o estado anterior. Retorna a descrição do que foi feito."""
        data = entry.data or {}
        if entry.undo_kind == "startup" and self._startup is not None:
            name = str(data.get("entry"))
            source = Source(str(data.get("source")))
            target = next(
                (e for e in self._startup.scan() if e.name == name and e.source is source),
                None,
            )
            if target is None:
                raise LookupError(f"“{name}” não está mais na inicialização")
            wanted = not bool(data.get("enabled"))
            if target.enabled == wanted:
                return f"“{name}” já está {'ativo' if wanted else 'desativado'}"
            self._startup.set_enabled(target, wanted)
            what = f"{name} {'reativado' if wanted else 'desativado'}"
        elif entry.undo_kind == "power" and self._power is not None:
            before = str(data.get("before") or "")
            self._power.activate(before)
            what = f"plano de energia {before} restaurado"
        else:
            raise ValueError("Esta operação não pode ser desfeita pelo app")
        self._audit.record("undo", what=what, of=entry.index)
        return what
