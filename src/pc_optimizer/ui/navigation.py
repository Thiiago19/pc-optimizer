"""Itens do menu lateral, na ordem definida no briefing."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class NavEntry:
    key: str
    label: str
    glyph: str  # código do ícone nas fontes Segoe Fluent Icons / MDL2 Assets
    delivery: int | None  # entrega em que a página fica pronta; None = já disponível


NAV_ENTRIES: tuple[NavEntry, ...] = (
    NavEntry("home", "Início", "\ue80f", None),
    NavEntry("cleaner", "Limpeza", "\uea99", None),
    NavEntry("startup", "Inicialização", "\ue7e8", None),
    NavEntry("processes", "Processos", "\ue9f5", None),
    NavEntry("diagnostics", "Diagnóstico", "\ue95e", None),
    NavEntry("disk", "Discos", "\ueda2", None),
    NavEntry("privacy", "Privacidade", "\uea18", None),
    NavEntry("tools", "Ferramentas", "\ue90f", None),
    NavEntry("settings", "Configurações", "\ue713", None),
)
