"""Análise e execução de limpeza.

A análise só lê o disco e devolve o que poderia ser removido. A execução recebe
Planos já aprovados pelo usuário e delega toda remoção ao Guardião.
"""

from __future__ import annotations

import os
import stat
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from pathlib import Path

from pc_optimizer.core.audit import AuditLog
from pc_optimizer.core.guardian import (
    RECYCLE_BIN_MODULE,
    CleanupRule,
    ExecutionReport,
    Guardian,
    Outcome,
)
from pc_optimizer.core.plan import Approval, DeleteMode, Plan, PlanItem
from pc_optimizer.core.protection import ProtectionPolicy, normalize
from pc_optimizer.modules.cleaner.categories import Category, CategoryKind
from pc_optimizer.modules.privacy.browsers import browsers_running
from pc_optimizer.winsys.fileops import FileOps
from pc_optimizer.winsys.recycle_bin import RecycleBinOps

_REPARSE = 0x400

Cancel = Callable[[], bool]
Progress = Callable[[int, int], None]


@dataclass(slots=True)
class CategoryScan:
    category: Category
    items: list[PlanItem] = field(default_factory=list)
    inaccessible: list[str] = field(default_factory=list)
    skipped_recent: int = 0
    refused: int = 0
    blocked_by: list[str] = field(default_factory=list)  # navegadores abertos
    recycle_bin: tuple[int, int] | None = None  # (bytes, itens)
    error: str | None = None

    @property
    def bytes(self) -> int:
        if self.category.kind is CategoryKind.RECYCLE_BIN:
            return self.recycle_bin[0] if self.recycle_bin else 0
        return sum(i.size for i in self.items)

    @property
    def count(self) -> int:
        if self.category.kind is CategoryKind.RECYCLE_BIN:
            return self.recycle_bin[1] if self.recycle_bin else 0
        return len(self.items)

    @property
    def available(self) -> bool:
        return not self.blocked_by and self.error is None and self.count > 0

    def status_text(self) -> str:
        parts: list[str] = []
        if self.blocked_by:
            parts.append(f"Feche {', '.join(self.blocked_by)} para incluir esta categoria")
        if self.error:
            parts.append(self.error)
        if self.inaccessible:
            parts.append(
                f"{len(self.inaccessible)} pasta(s) exigem administrador e não foram analisadas"
            )
        if self.skipped_recent:
            parts.append(f"{self.skipped_recent} arquivo(s) recentes ou em uso mantidos")
        parts.extend(self.category.notes)
        return ". ".join(parts)


@dataclass(slots=True)
class ScanSession:
    guardian: Guardian
    results: dict[str, CategoryScan]
    cancelled: bool = False

    @property
    def total_bytes(self) -> int:
        return sum(r.bytes for r in self.results.values() if r.available)


@dataclass(slots=True)
class CleanupOutcome:
    files: ExecutionReport | None = None
    recycle_bin_emptied: bool | None = None
    recycle_bin_bytes: int = 0
    plan_ids: list[str] = field(default_factory=list)

    @property
    def bytes_freed(self) -> int:
        freed = self.recycle_bin_bytes if self.recycle_bin_emptied else 0
        if self.files is not None:
            freed += self.files.bytes_removed
        return freed


class CleanupEngine:
    def __init__(
        self,
        policy: ProtectionPolicy,
        fileops: FileOps,
        recycle_bin: RecycleBinOps,
        audit: AuditLog,
        running_processes: Callable[[], frozenset[str]],
    ) -> None:
        self._policy = policy
        self._fileops = fileops
        self._recycle_bin = recycle_bin
        self._audit = audit
        self._running = running_processes

    def analyze(
        self,
        categories: Iterable[Category],
        should_cancel: Cancel | None = None,
        progress: Progress | None = None,
    ) -> ScanSession:
        cats = list(categories)
        rules: dict[str, CleanupRule] = {}
        for cat in cats:
            for rule in cat.rules:
                rules[rule.rule_id] = rule
        guardian = Guardian(self._policy, rules.values(), self._fileops, self._audit)
        running = self._running()
        session = ScanSession(guardian, {})
        for index, cat in enumerate(cats):
            if should_cancel is not None and should_cancel():
                session.cancelled = True
                break
            result = CategoryScan(cat)
            if cat.kind is CategoryKind.RECYCLE_BIN:
                try:
                    result.recycle_bin = self._recycle_bin.query()
                except OSError as exc:
                    result.error = f"Não foi possível consultar a Lixeira: {exc}"
            else:
                result.blocked_by = browsers_running(cat.browsers, running)
                if not result.blocked_by:
                    for rule in cat.rules:
                        _walk(rule, guardian, result, should_cancel)
            session.results[cat.key] = result
            if progress is not None:
                progress(index + 1, len(cats))
        return session

    @staticmethod
    def build_plans(
        session: ScanSession, keys: Iterable[str], mode: DeleteMode
    ) -> tuple[Plan | None, Plan | None]:
        """(Plano de arquivos, Plano da Lixeira) para as categorias escolhidas."""
        seen: set[str] = set()
        items: list[PlanItem] = []
        empty_bin = False
        for key in keys:
            result = session.results.get(key)
            if result is None or not result.available:
                continue
            if result.category.kind is CategoryKind.RECYCLE_BIN:
                empty_bin = True
                continue
            for item in result.items:
                norm = normalize(item.path)
                if norm not in seen:
                    seen.add(norm)
                    items.append(item)
        files = Plan(module="cleaner", items=tuple(items), mode=mode) if items else None
        bin_plan = Plan(module=RECYCLE_BIN_MODULE, items=()) if empty_bin else None
        return files, bin_plan

    def execute(
        self,
        session: ScanSession,
        files: tuple[Plan, Approval] | None,
        recycle_bin: tuple[Plan, Approval] | None,
        progress: Progress | None = None,
        should_cancel: Cancel | None = None,
    ) -> CleanupOutcome:
        outcome = CleanupOutcome()
        # A Lixeira é esvaziada antes, para que os arquivos enviados a ela agora
        # continuem restauráveis.
        if recycle_bin is not None:
            plan, approval = recycle_bin
            outcome.plan_ids.append(plan.plan_id)
            size, _count = _safe_query(self._recycle_bin)
            outcome.recycle_bin_emptied = session.guardian.empty_recycle_bin(
                plan, approval, self._recycle_bin
            )
            outcome.recycle_bin_bytes = size
        if files is not None:
            plan, approval = files
            outcome.plan_ids.append(plan.plan_id)
            outcome.files = session.guardian.execute(plan, approval, progress, should_cancel)
        return outcome


def _safe_query(bin_ops: RecycleBinOps) -> tuple[int, int]:
    try:
        return bin_ops.query()
    except OSError:
        return (0, 0)


def _walk(
    rule: CleanupRule, guardian: Guardian, result: CategoryScan, cancel: Cancel | None
) -> None:
    """Percorre as raízes da regra sem seguir links nem junções."""
    for root in rule.roots:
        try:
            root_st = os.lstat(root)
        except OSError:
            continue
        if (
            not stat.S_ISDIR(root_st.st_mode)
            or getattr(root_st, "st_file_attributes", 0) & _REPARSE
        ):
            continue
        stack = [Path(root)]
        while stack:
            if cancel is not None and cancel():
                return
            directory = stack.pop()
            try:
                with os.scandir(directory) as it:
                    entries = list(it)
            except PermissionError:
                result.inaccessible.append(str(directory))
                continue
            except OSError:
                continue
            for entry in entries:
                try:
                    st = entry.stat(follow_symlinks=False)
                except OSError:
                    continue
                if stat.S_ISLNK(st.st_mode) or getattr(st, "st_file_attributes", 0) & _REPARSE:
                    continue
                if stat.S_ISDIR(st.st_mode):
                    if rule.recursive:
                        stack.append(Path(entry.path))
                    continue
                if not stat.S_ISREG(st.st_mode):
                    continue
                item = PlanItem(Path(entry.path), rule.rule_id, st.st_size, st.st_mtime_ns)
                verdict = guardian.validate(item)
                if verdict.allowed:
                    result.items.append(item)
                elif verdict.outcome is Outcome.REFUSED:
                    result.refused += 1
                else:
                    result.skipped_recent += 1
