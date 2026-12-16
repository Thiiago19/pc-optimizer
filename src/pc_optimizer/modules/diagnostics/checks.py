"""Verificações do Diagnóstico. Todas só leem; nenhuma altera o sistema.

Cada verificação devolve um ``Finding`` com o valor medido, o critério usado e uma
orientação. ``status`` None significa "não foi possível verificar" (nunca é mostrado
como "tudo certo").
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from pc_optimizer.modules.dashboard.health import Status
from pc_optimizer.modules.disks.info import Health, MediaType, StorageSnapshot
from pc_optimizer.winsys.registry import Hive, RegistryOps
from pc_optimizer.winsys.services import ServiceState

log = logging.getLogger(__name__)

EVENT_DAYS = 7
UPDATE_RECOMMENDATION_DAYS = 40  # o Windows publica atualizações todo mês
UPDATE_ATTENTION_DAYS = 90


@dataclass(frozen=True, slots=True)
class Finding:
    key: str
    title: str
    status: Status | None
    value: str
    criterion: str
    advice: str = ""

    @property
    def status_label(self) -> str:
        return "Não verificado" if self.status is None else self.status.label


# --- Reinicialização pendente ------------------------------------------------------------

REBOOT_KEYS = (
    r"SOFTWARE\Microsoft\Windows\CurrentVersion\WindowsUpdate\Auto Update\RebootRequired",
    r"SOFTWARE\Microsoft\Windows\CurrentVersion\Component Based Servicing\RebootPending",
)
SESSION_MANAGER = r"SYSTEM\CurrentControlSet\Control\Session Manager"


def pending_reboot(registry: RegistryOps) -> Finding:
    reasons = []
    if registry.key_exists(Hive.HKLM, REBOOT_KEYS[0]):
        reasons.append("Windows Update")
    if registry.key_exists(Hive.HKLM, REBOOT_KEYS[1]):
        reasons.append("instalação de componentes do Windows")
    renames = registry.get(Hive.HKLM, SESSION_MANAGER, "PendingFileRenameOperations")
    if renames is not None and renames.data:
        reasons.append("arquivos aguardando substituição")
    criterion = "Marcadores de reinicialização pendente no Registro do Windows"
    if reasons:
        return Finding(
            "reboot", "Reinicialização pendente", Status.RECOMMENDATION,
            "Sim: " + ", ".join(reasons), criterion,
            "Reinicie o computador para concluir atualizações e instalações.",
        )  # fmt: skip
    return Finding("reboot", "Reinicialização pendente", Status.OK, "Não", criterion)


# --- Windows Update ---------------------------------------------------------------------


def update_history(last: datetime | None, now: datetime | None = None) -> Finding:
    now = now or datetime.now(UTC)
    criterion = (
        f"Recomendação após {UPDATE_RECOMMENDATION_DAYS} dias sem instalar atualizações; "
        f"atenção após {UPDATE_ATTENTION_DAYS} dias"
    )
    title = "Última atualização instalada"
    if last is None:
        return Finding("updates", title, Status.ATTENTION, "Nenhuma no histórico", criterion,
                       "Abra Configurações > Windows Update e verifique se há "
                       "atualizações.")  # fmt: skip
    days = (now - last).days
    value = f"{last.astimezone().strftime('%d/%m/%Y')} (há {days} dias)"
    if days >= UPDATE_ATTENTION_DAYS:
        status = Status.ATTENTION
    elif days >= UPDATE_RECOMMENDATION_DAYS:
        status = Status.RECOMMENDATION
    else:
        status = Status.OK
    advice = (
        ""
        if status is Status.OK
        else "Abra Configurações > Windows Update e procure "
        "atualizações. O PC Optimizer não altera o Windows Update."
    )
    return Finding("updates", title, status, value, criterion, advice)


# --- Serviços essenciais ----------------------------------------------------------------

# Serviços que devem estar em execução, e serviços que só não podem estar desativados.
MUST_RUN = {
    "EventLog": "Log de eventos",
    "Winmgmt": "Instrumentação do Windows (WMI)",
    "mpssvc": "Firewall do Windows",
    "CryptSvc": "Serviços de criptografia",
    "Dnscache": "Cliente DNS",
    "Dhcp": "Cliente DHCP",
}
MUST_NOT_BE_DISABLED = {
    "wuauserv": "Windows Update",
    "BITS": "Transferência inteligente em segundo plano (BITS)",
}


def services_check(get: Callable[[str], ServiceState | None]) -> Finding:
    problems = []
    for name, label in MUST_RUN.items():
        state = get(name)
        if state is not None and state.status != "running":
            problems.append(f"{label} parado")
    for name, label in {**MUST_RUN, **MUST_NOT_BE_DISABLED}.items():
        state = get(name)
        if state is not None and state.start_type == "disabled":
            problems.append(f"{label} desativado")
    criterion = "Serviços básicos do Windows em execução e Windows Update/BITS não desativados"
    if problems:
        return Finding(
            "services", "Serviços essenciais", Status.ATTENTION,
            "; ".join(dict.fromkeys(problems)), criterion,
            "O PC Optimizer não altera serviços. Se você não desativou de propósito, "
            "reative em services.msc ou procure quem fez a alteração.",
        )  # fmt: skip
    return Finding("services", "Serviços essenciais", Status.OK, "Todos normais", criterion)


# --- Proteção antivírus -----------------------------------------------------------------


def decode_product_state(state: int) -> tuple[bool, bool]:
    """(ativo, definições atualizadas) a partir do productState da Central de Segurança."""
    text = f"{state:06x}"
    return text[2:4] in ("10", "11"), text[4:6] == "00"


def antivirus_check(rows: list[dict[str, Any]]) -> Finding:
    criterion = "Pelo menos um antivírus ativo e atualizado, segundo a Central de Segurança"
    title = "Proteção antivírus"
    if not rows:
        return Finding("antivirus", title, Status.ATTENTION, "Nenhum antivírus registrado",
                       criterion, "Abra Segurança do Windows e verifique a proteção.")  # fmt: skip
    active = []
    outdated = []
    for row in rows:
        name = str(row.get("displayName") or "Antivírus")
        on, updated = decode_product_state(int(row.get("productState") or 0))
        if on:
            active.append(name)
            if not updated:
                outdated.append(name)
    if not active:
        return Finding("antivirus", title, Status.ATTENTION, "Nenhum antivírus ativo",
                       criterion, "Abra Segurança do Windows e ative a proteção.")  # fmt: skip
    if outdated:
        return Finding("antivirus", title, Status.RECOMMENDATION,
                       f"{', '.join(outdated)}: definições desatualizadas", criterion,
                       "Atualize as definições do antivírus.")  # fmt: skip
    return Finding("antivirus", title, Status.OK, ", ".join(active) + " ativo", criterion)


# --- Eventos do sistema -----------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class EventRule:
    key: str
    title: str
    provider: str
    ids: tuple[int, ...]
    attention_at: int
    recommendation_at: int
    advice: str


EVENT_RULES = (
    EventRule("bugcheck", "Telas azuis (erros fatais)",
              "Microsoft-Windows-WER-SystemErrorReporting", (1001,), 1, 1,
              "Erros fatais costumam vir de drivers ou de hardware. Veja o Visualizador "
              "de Eventos para o código do erro."),
    EventRule("disk_errors", "Erros de leitura em disco", "disk", (7, 51, 153), 1, 1,
              "Erros de disco podem indicar falha. Faça backup e verifique a saúde em "
              "Discos."),
    EventRule("whea", "Erros de hardware (WHEA)", "Microsoft-Windows-WHEA-Logger",
              (1, 17, 18, 19, 20, 47), 3, 1,
              "Erros de hardware corrigidos são comuns em pequena quantidade; muitos "
              "podem indicar problema em processador, memória ou PCIe."),
    EventRule("unexpected_shutdown", "Desligamentos inesperados",
              "Microsoft-Windows-Kernel-Power", (41,), 3, 1,
              "Pode ser falta de energia, botão de energia pressionado ou travamento."),
)  # fmt: skip

EventCounter = Callable[[str, tuple[int, ...], int], tuple[int, datetime | None]]


def event_checks(count: EventCounter) -> list[Finding]:
    findings = []
    for rule in EVENT_RULES:
        criterion = (
            f"Eventos dos últimos {EVENT_DAYS} dias no log Sistema "
            f"(atenção a partir de {rule.attention_at})"
        )
        try:
            n, latest = count(rule.provider, rule.ids, EVENT_DAYS)
        except OSError as exc:
            findings.append(Finding(rule.key, rule.title, None, f"Erro ao ler: {exc}",
                                    criterion))  # fmt: skip
            continue
        if n >= rule.attention_at:
            status = Status.ATTENTION
        elif n >= rule.recommendation_at:
            status = Status.RECOMMENDATION
        else:
            status = Status.OK
        value = "Nenhum" if n == 0 else f"{n} (último em {_fmt(latest)})"
        findings.append(Finding(rule.key, rule.title, status, value, criterion,
                                rule.advice if n else ""))  # fmt: skip
    return findings


def _fmt(when: datetime | None) -> str:
    return "data desconhecida" if when is None else when.astimezone().strftime("%d/%m %H:%M")


# --- Discos -----------------------------------------------------------------------------


def disk_checks(snap: StorageSnapshot) -> list[Finding]:
    findings = []
    criterion = "Estado de saúde informado pelo Windows (inclui alertas SMART de falha)"
    for disk in snap.disks:
        status = {
            Health.HEALTHY: Status.OK,
            Health.WARNING: Status.ATTENTION,
            Health.UNHEALTHY: Status.CRITICAL,
            Health.UNKNOWN: None,
        }[disk.health]
        advice = (
            "Faça backup dos seus arquivos agora e considere substituir o disco."
            if status in (Status.ATTENTION, Status.CRITICAL)
            else ""
        )
        findings.append(Finding(f"disk:{disk.number}", f"Saúde do disco {disk.name}", status,
                                disk.health.label, criterion, advice))  # fmt: skip
    has_ssd = any(d.media is MediaType.SSD for d in snap.disks)
    if has_ssd:
        crit = "TRIM ativado no sistema de arquivos quando há SSD"
        if snap.trim is None:
            findings.append(Finding("trim", "TRIM para SSD", None, "Não foi possível ler",
                                    crit))  # fmt: skip
        elif snap.trim:
            findings.append(Finding("trim", "TRIM para SSD", Status.OK, "Ativado", crit))
        else:
            findings.append(Finding("trim", "TRIM para SSD", Status.RECOMMENDATION,
                                    "Desativado", crit,
                                    "Com o TRIM desativado o SSD perde desempenho com o "
                                    "tempo. Ele pode ser reativado pelo comando 'fsutil "
                                    "behavior set DisableDeleteNotify 0' como "
                                    "administrador."))  # fmt: skip
    return findings


# --- Execução ---------------------------------------------------------------------------


@dataclass
class DiagnosticsSources:
    registry: RegistryOps
    last_update: Callable[[], datetime | None]
    service: Callable[[str], ServiceState | None]
    antivirus: Callable[[], list[dict[str, Any]]]
    events: EventCounter
    storage: Callable[[], StorageSnapshot]


class DiagnosticsService:
    def __init__(self, sources: DiagnosticsSources) -> None:
        self._s = sources

    def run(self) -> list[Finding]:
        s = self._s
        steps: list[tuple[str, str, Callable[[], list[Finding]]]] = [
            ("reboot", "Reinicialização pendente", lambda: [pending_reboot(s.registry)]),
            ("updates", "Última atualização instalada",
             lambda: [update_history(s.last_update())]),
            ("services", "Serviços essenciais", lambda: [services_check(s.service)]),
            ("antivirus", "Proteção antivírus", lambda: [antivirus_check(s.antivirus())]),
            ("disks", "Saúde dos discos", lambda: disk_checks(s.storage())),
            ("events", "Eventos do sistema", lambda: event_checks(s.events)),
        ]  # fmt: skip
        findings: list[Finding] = []
        for key, title, step in steps:
            try:
                findings.extend(step())
            except Exception as exc:  # uma verificação com erro não derruba as outras
                log.exception("falha na verificação %s", key)
                findings.append(Finding(key, title, None, f"Erro ao verificar: {exc}", ""))
        return findings
