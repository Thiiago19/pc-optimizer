"""Relatório HTML de uma limpeza, salvo na pasta de dados do app."""

from __future__ import annotations

from datetime import datetime
from html import escape
from pathlib import Path

from pc_optimizer.core.guardian import Outcome
from pc_optimizer.modules.cleaner.engine import CleanupOutcome, ScanSession
from pc_optimizer.utils.formatting import format_bytes

_OUTCOME_LABEL = {
    Outcome.REMOVED: "Removido",
    Outcome.SKIPPED: "Pulado",
    Outcome.REFUSED: "Recusado (proteção)",
    Outcome.FAILED: "Falhou",
}
MAX_DETAIL_ROWS = 2000


def render_html(title: str, session: ScanSession, outcome: CleanupOutcome, when: datetime) -> str:
    files = outcome.files
    rows = []
    for result in session.results.values():
        rows.append(
            f"<tr><td>{escape(result.category.title)}</td>"
            f"<td>{result.count}</td><td>{escape(format_bytes(result.bytes))}</td>"
            f"<td>{escape(result.status_text())}</td></tr>"
        )
    summary = [f"<li>Espaço liberado: <b>{escape(format_bytes(outcome.bytes_freed))}</b></li>"]
    if files is not None:
        mode = "enviados para a Lixeira" if files.mode.value == "recycle" else "excluídos"
        summary.append(
            f"<li>Arquivos {mode}: {files.count(Outcome.REMOVED)}; pulados: "
            f"{files.count(Outcome.SKIPPED)}; recusados pela proteção: "
            f"{files.count(Outcome.REFUSED)}; com erro: {files.count(Outcome.FAILED)}</li>"
        )
    if outcome.recycle_bin_emptied is not None:
        state = "esvaziada" if outcome.recycle_bin_emptied else "não pôde ser esvaziada"
        summary.append(
            f"<li>Lixeira {state} ({escape(format_bytes(outcome.recycle_bin_bytes))})</li>"
        )
    details = []
    if files is not None:
        problems = [r for r in files.results if r.outcome is not Outcome.REMOVED]
        removed = [r for r in files.results if r.outcome is Outcome.REMOVED]
        for r in (problems + removed)[:MAX_DETAIL_ROWS]:
            details.append(
                f"<tr><td>{escape(_OUTCOME_LABEL[r.outcome])}</td>"
                f"<td>{escape(str(r.item.path))}</td>"
                f"<td>{escape(format_bytes(r.item.size))}</td><td>{escape(r.reason)}</td></tr>"
            )
        if len(files.results) > MAX_DETAIL_ROWS:
            details.append(
                f"<tr><td colspan='4'>… e mais {len(files.results) - MAX_DETAIL_ROWS} itens "
                "(lista completa no registro de auditoria)</td></tr>"
            )
    plan_ids = ", ".join(escape(p) for p in outcome.plan_ids)
    return f"""<!DOCTYPE html>
<html lang="pt-BR"><head><meta charset="utf-8"><title>{escape(title)}</title>
<style>
body {{ font-family: "Segoe UI", sans-serif; margin: 32px; color: #1b1b1b; }}
table {{ border-collapse: collapse; width: 100%; margin: 12px 0 24px; font-size: 13px; }}
th, td {{ border-bottom: 1px solid #e0e0e0; padding: 6px 8px; text-align: left; }}
th {{ background: #f3f3f3; }}
td:nth-child(2) {{ word-break: break-all; }}
</style></head><body>
<h1>{escape(title)}</h1>
<p>{escape(when.strftime("%d/%m/%Y %H:%M:%S"))} · Planos: {plan_ids}</p>
<h2>Resumo</h2><ul>{"".join(summary)}</ul>
<h2>Categorias analisadas</h2>
<table><tr><th>Categoria</th><th>Itens</th><th>Tamanho</th><th>Observações</th></tr>
{"".join(rows)}</table>
<h2>Itens</h2>
<table><tr><th>Resultado</th><th>Arquivo</th><th>Tamanho</th><th>Motivo</th></tr>
{"".join(details)}</table>
</body></html>
"""


def save_report(directory: Path, prefix: str, html: str, when: datetime) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{prefix}-{when.strftime('%Y%m%d-%H%M%S')}.html"
    path.write_text(html, encoding="utf-8")
    return path
