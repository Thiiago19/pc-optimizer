"""Planos de operação: o que uma análise propõe e o usuário aprova.

Um Plano é imutável. O Guardião só executa um Plano cuja assinatura (``digest``)
confere com a aprovação dada pelo usuário, então nada pode ser acrescentado depois.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path


class DeleteMode(StrEnum):
    """Como os arquivos de um Plano são removidos."""

    RECYCLE = "recycle"  # padrão: vai para a Lixeira e pode ser restaurado
    PERMANENT = "permanent"  # só com escolha explícita do usuário


@dataclass(frozen=True, slots=True)
class PlanItem:
    """Um arquivo identificado por uma análise.

    ``size`` e ``mtime_ns`` são os valores vistos na análise; se mudarem até a
    execução, o item é pulado.
    """

    path: Path
    rule_id: str
    size: int
    mtime_ns: int

    def to_dict(self) -> dict[str, object]:
        return {
            "path": str(self.path),
            "rule_id": self.rule_id,
            "size": self.size,
            "mtime_ns": self.mtime_ns,
        }


@dataclass(frozen=True, slots=True)
class Plan:
    """Conjunto de itens proposto por um módulo, aguardando aprovação."""

    module: str
    items: tuple[PlanItem, ...]
    mode: DeleteMode = DeleteMode.RECYCLE
    plan_id: str = field(default_factory=lambda: uuid.uuid4().hex)
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))

    @property
    def total_bytes(self) -> int:
        return sum(item.size for item in self.items)

    @property
    def reversible(self) -> bool:
        return self.mode is DeleteMode.RECYCLE

    def digest(self) -> str:
        """Assinatura estável do conteúdo do Plano."""
        payload = {
            "plan_id": self.plan_id,
            "module": self.module,
            "mode": self.mode.value,
            "items": [item.to_dict() for item in self.items],
        }
        raw = json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")
        return hashlib.sha256(raw).hexdigest()


@dataclass(frozen=True, slots=True)
class Approval:
    """Confirmação do usuário para um Plano específico."""

    plan_id: str
    plan_digest: str
    approved_at: datetime

    @classmethod
    def for_plan(cls, plan: Plan) -> Approval:
        return cls(plan_id=plan.plan_id, plan_digest=plan.digest(), approved_at=datetime.now(UTC))

    def matches(self, plan: Plan) -> bool:
        return self.plan_id == plan.plan_id and self.plan_digest == plan.digest()
