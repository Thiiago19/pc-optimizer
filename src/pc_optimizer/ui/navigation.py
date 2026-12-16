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
    NavEntry("home", "Início", "", None),
    NavEntry("cleaner", "Limpeza", "", 2),
    NavEntry("startup", "Inicialização", "", 3),
    NavEntry("processes", "Processos", "", 3),
    NavEntry("diagnostics", "Diagnóstico", "", 4),
    NavEntry("disk", "Discos", "", 4),
    NavEntry("privacy", "Privacidade", "", 2),
    NavEntry("tools", "Ferramentas", "", 5),
    NavEntry("settings", "Configurações", "", None),
)
