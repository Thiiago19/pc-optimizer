"""Guardião de operações: o único ponto do app que remove arquivos.

Fluxo: um módulo analisa e monta um ``Plan``; o usuário revisa e aprova
(``Approval``); o Guardião revalida cada item imediatamente antes de agir, registra
tudo na auditoria e devolve um relatório. Qualquer dúvida resulta em item pulado,
nunca em remoção.
"""

from __future__ import annotations

import os
import stat
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from datetime import timedelta
from enum import StrEnum
from pathlib import Path
from time import time_ns

from pc_optimizer.core.audit import AuditLog
from pc_optimizer.core.plan import Approval, DeleteMode, Plan, PlanItem
from pc_optimizer.core.protection import ProtectionPolicy, is_within, normalize
from pc_optimizer.winsys.fileops import FileOps
from pc_optimizer.winsys.recycle_bin import RecycleBinOps

_FILE_ATTRIBUTE_REPARSE_POINT = 0x400
RECYCLE_BIN_MODULE = "recycle_bin"


class ApprovalError(PermissionError):
    """O Plano não foi aprovado pelo usuário, ou mudou depois da aprovação."""


@dataclass(frozen=True, slots=True)
class CleanupRule:
    """Lista de permissão: onde e o que uma categoria de limpeza pode remover.

    - ``roots``: únicas pastas em que a regra atua.
    - ``recursive``: se False, só arquivos diretamente dentro de uma raiz.
    - ``min_age``: evita remover arquivos em uso recente.
    - ``allowed_extensions``: libera extensões normalmente tratadas como pessoais
      (ex.: ``.db`` para o cache de miniaturas). Nunca libera locais protegidos.
    - ``only_extensions``: se definido, só arquivos com essas extensões.
    - ``file_prefixes`` / ``file_names``: se definidos, o nome do arquivo precisa
      começar com um prefixo ou ser exatamente um dos nomes.
    """

    rule_id: str
    category: str
    roots: tuple[Path, ...]
    min_age: timedelta = timedelta(hours=24)
    allowed_extensions: frozenset[str] = frozenset()
    file_prefixes: tuple[str, ...] = ()
    only_extensions: frozenset[str] = frozenset()
    file_names: frozenset[str] = frozenset()
    recursive: bool = True

    def name_allowed(self, path: Path) -> bool:
        name = path.name.lower()
        if self.file_names and name not in {n.lower() for n in self.file_names}:
            return False
        if self.file_prefixes and not name.startswith(tuple(p.lower() for p in self.file_prefixes)):
            return False
        return not (self.only_extensions and path.suffix.lower() not in self.only_extensions)


class Outcome(StrEnum):
    REMOVED = "removed"
    SKIPPED = "skipped"
    REFUSED = "refused"  # violaria uma regra de proteção
    FAILED = "failed"  # erro do sistema (em uso, sem permissão)


@dataclass(frozen=True, slots=True)
class ItemResult:
    item: PlanItem
    outcome: Outcome
    reason: str = ""


@dataclass(slots=True)
class ExecutionReport:
    plan_id: str
    mode: DeleteMode
    results: list[ItemResult] = field(default_factory=list)

    def count(self, outcome: Outcome) -> int:
        return sum(1 for r in self.results if r.outcome is outcome)

    @property
    def bytes_removed(self) -> int:
        return sum(r.item.size for r in self.results if r.outcome is Outcome.REMOVED)


@dataclass(frozen=True, slots=True)
class Verdict:
    outcome: Outcome | None  # None = pode prosseguir
    reason: str = ""

    @property
    def allowed(self) -> bool:
        return self.outcome is None


_OK = Verdict(None)


class Guardian:
    """Valida e executa Planos de remoção de arquivos."""

    def __init__(
        self,
        policy: ProtectionPolicy,
        rules: Iterable[CleanupRule],
        fileops: FileOps,
        audit: AuditLog,
        clock_ns: Callable[[], int] = time_ns,
    ) -> None:
        self._policy = policy
        self._fileops = fileops
        self._audit = audit
        self._clock_ns = clock_ns
        rules_by_id: dict[str, CleanupRule] = {}
        for rule in rules:
            if rule.rule_id in rules_by_id:
                raise ValueError(f"regra duplicada: {rule.rule_id}")
            for root in rule.roots:
                policy.validate_rule_root(root)
            rules_by_id[rule.rule_id] = rule
        self._rules: Mapping[str, CleanupRule] = rules_by_id

    @property
    def rules(self) -> Mapping[str, CleanupRule]:
        return self._rules

    def validate(self, item: PlanItem) -> Verdict:
        """Todas as barreiras, na ordem. Também usado pelos módulos durante a análise."""
        rule = self._rules.get(item.rule_id)
        if rule is None:
            return Verdict(Outcome.REFUSED, f"regra desconhecida: {item.rule_id}")

        path = item.path
        if not path.is_absolute():
            return Verdict(Outcome.REFUSED, "caminho relativo")

        violation = self._policy.path_violation(path)
        if violation is not None and not self._extension_exempt(rule, path, violation):
            return Verdict(Outcome.REFUSED, violation)

        if not any(is_within(path, root) for root in rule.roots):
            return Verdict(Outcome.REFUSED, "fora das pastas permitidas pela regra")

        if not rule.recursive and not any(
            normalize(path.parent) == normalize(root) for root in rule.roots
        ):
            return Verdict(Outcome.REFUSED, "fora das pastas permitidas pela regra")

        if not rule.name_allowed(path):
            return Verdict(Outcome.REFUSED, "nome de arquivo não previsto pela regra")

        try:
            st = os.lstat(path)
        except FileNotFoundError:
            return Verdict(Outcome.SKIPPED, "não existe mais")
        except OSError as exc:
            return Verdict(Outcome.FAILED, f"não foi possível ler: {exc.strerror or exc}")

        if stat.S_ISLNK(st.st_mode) or _is_reparse_point(st):
            return Verdict(Outcome.REFUSED, "link simbólico ou ponto de junção")
        if not stat.S_ISREG(st.st_mode):
            return Verdict(Outcome.REFUSED, "não é um arquivo comum")

        if st.st_size != item.size or st.st_mtime_ns != item.mtime_ns:
            return Verdict(Outcome.SKIPPED, "arquivo alterado desde a análise")

        age_ns = self._clock_ns() - st.st_mtime_ns
        if age_ns < rule.min_age.total_seconds() * 1_000_000_000:
            return Verdict(Outcome.SKIPPED, "modificado recentemente")

        return _OK

    def _check_approval(self, plan: Plan, approval: Approval | None) -> None:
        if approval is None or not approval.matches(plan):
            self._audit.record("plan_rejected", plan_id=plan.plan_id, module=plan.module)
            raise ApprovalError("Plano sem aprovação válida do usuário")

    def empty_recycle_bin(
        self, plan: Plan, approval: Approval | None, recycle_bin: RecycleBinOps
    ) -> bool:
        """Esvazia a Lixeira. Irreversível: exige um Plano próprio, aprovado e vazio."""
        if plan.module != RECYCLE_BIN_MODULE or plan.items:
            raise ValueError("Plano inválido para esvaziar a Lixeira")
        self._check_approval(plan, approval)
        size, count = recycle_bin.query()
        self._audit.record("recycle_bin_started", plan_id=plan.plan_id, bytes=size, items=count)
        try:
            recycle_bin.empty()
        except OSError as exc:
            self._audit.record("recycle_bin_failed", plan_id=plan.plan_id, error=str(exc))
            return False
        self._audit.record(
            "recycle_bin_emptied", plan_id=plan.plan_id, bytes=size, items=count, reversible=False
        )
        return True

    def execute(
        self,
        plan: Plan,
        approval: Approval | None,
        progress: Callable[[int, int], None] | None = None,
        should_cancel: Callable[[], bool] | None = None,
    ) -> ExecutionReport:
        """Executa um Plano aprovado. Sem aprovação válida, nada acontece.

        ``progress(feitos, total)`` é chamado após cada item. Se ``should_cancel``
        devolver True, os itens restantes são pulados.
        """
        self._check_approval(plan, approval)

        report = ExecutionReport(plan_id=plan.plan_id, mode=plan.mode)
        self._audit.record(
            "plan_started",
            plan_id=plan.plan_id,
            module=plan.module,
            mode=plan.mode.value,
            items=len(plan.items),
            bytes=plan.total_bytes,
        )
        total = len(plan.items)
        cancelled = False
        for done, item in enumerate(plan.items, start=1):
            if not cancelled and should_cancel is not None and should_cancel():
                cancelled = True
            if cancelled:
                result = ItemResult(item, Outcome.SKIPPED, "cancelado pelo usuário")
            else:
                result = self._execute_item(item, plan.mode)
            report.results.append(result)
            self._audit.record(
                "item",
                plan_id=plan.plan_id,
                path=str(item.path),
                rule_id=item.rule_id,
                size=item.size,
                outcome=result.outcome.value,
                reason=result.reason,
            )
            if progress is not None:
                progress(done, total)
        self._audit.record(
            "plan_finished",
            cancelled=cancelled,
            plan_id=plan.plan_id,
            removed=report.count(Outcome.REMOVED),
            skipped=report.count(Outcome.SKIPPED),
            refused=report.count(Outcome.REFUSED),
            failed=report.count(Outcome.FAILED),
            bytes_removed=report.bytes_removed,
            reversible=plan.reversible,
        )
        return report

    def _execute_item(self, item: PlanItem, mode: DeleteMode) -> ItemResult:
        verdict = self.validate(item)
        if verdict.outcome is not None:
            return ItemResult(item, verdict.outcome, verdict.reason)
        try:
            if mode is DeleteMode.RECYCLE:
                self._fileops.recycle(item.path)
            else:
                self._fileops.delete(item.path)
        except PermissionError:
            return ItemResult(item, Outcome.FAILED, "sem permissão ou arquivo em uso")
        except OSError as exc:
            return ItemResult(item, Outcome.FAILED, str(exc.strerror or exc))
        return ItemResult(item, Outcome.REMOVED)

    @staticmethod
    def _extension_exempt(rule: CleanupRule, path: Path, violation: str) -> bool:
        """Só a extensão pode ser liberada por regra; locais protegidos nunca."""
        return violation.startswith("tipo de arquivo pessoal") and (
            path.suffix.lower() in rule.allowed_extensions
        )


def _is_reparse_point(st: os.stat_result) -> bool:
    attrs = getattr(st, "st_file_attributes", 0)
    return bool(attrs & _FILE_ATTRIBUTE_REPARSE_POINT)
