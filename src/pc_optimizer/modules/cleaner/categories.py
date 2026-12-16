"""Categorias de limpeza e as regras (lista de permissão) de cada uma.

Cada caminho aqui é uma pasta documentada que o Windows ou o aplicativo dono
recriam quando necessário. Nada fora destas pastas pode entrar em um Plano.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import timedelta
from enum import StrEnum

from pc_optimizer.core.guardian import CleanupRule
from pc_optimizer.core.protection import ProtectionError, ProtectionPolicy
from pc_optimizer.modules.privacy.browsers import BrowserProfile, Engine
from pc_optimizer.winsys.known_folders import KnownFolders

log = logging.getLogger(__name__)


class CategoryKind(StrEnum):
    FILES = "files"
    RECYCLE_BIN = "recycle_bin"


@dataclass(frozen=True, slots=True)
class Category:
    key: str
    title: str
    description: str
    kind: CategoryKind = CategoryKind.FILES
    rules: tuple[CleanupRule, ...] = ()
    requires_admin: bool = False
    browsers: tuple[BrowserProfile, ...] = ()  # precisam estar fechados
    default_selected: bool = True
    notes: tuple[str, ...] = field(default=())


# Arquivos de histórico dos navegadores Chromium. Não inclui "Cookies", "Login Data",
# "Web Data", "Bookmarks", "Sessions" nem "Preferences".
CHROMIUM_HISTORY_FILES = frozenset(
    {
        "History",
        "History-journal",
        "Visited Links",
        "Top Sites",
        "Top Sites-journal",
        "Shortcuts",
        "Shortcuts-journal",
    }
)
CHROMIUM_CACHE_DIRS = ("Cache", "Code Cache", "GPUCache")


def _windows_temp(f: KnownFolders) -> Category:
    return Category(
        "windows_temp",
        "Arquivos temporários do Windows",
        f"Arquivos com mais de 24 horas em {f.windows / 'Temp'}.",
        rules=(CleanupRule("windows_temp", "windows_temp", (f.windows / "Temp",)),),
        requires_admin=True,
    )


def _user_temp(f: KnownFolders) -> Category:
    return Category(
        "user_temp",
        "Arquivos temporários do usuário",
        f"Arquivos com mais de 24 horas em {f.temp}.",
        rules=(CleanupRule("user_temp", "user_temp", (f.temp,)),),
    )


def _app_cache(f: KnownFolders) -> Category:
    la = f.local_appdata
    return Category(
        "app_cache",
        "Cache de aplicações",
        "Cache de sombreadores do DirectX, cache de internet do Windows e despejos de "
        "falhas de programas (.dmp). O Windows recria o que for necessário.",
        rules=(
            CleanupRule("app_d3d", "app_cache", (la / "D3DSCache",), min_age=timedelta(hours=1)),
            CleanupRule(
                "app_inetcache",
                "app_cache",
                (la / "Microsoft" / "Windows" / "INetCache",),
                min_age=timedelta(hours=1),
            ),
            CleanupRule(
                "app_crashdumps",
                "app_cache",
                (la / "CrashDumps",),
                only_extensions=frozenset({".dmp"}),
            ),
        ),
    )


def _browser_cache(profiles: list[BrowserProfile]) -> Category:
    rules: list[CleanupRule] = []
    for i, p in enumerate(profiles):
        if p.engine is Engine.CHROMIUM:
            roots = tuple(p.profile_dir / d for d in CHROMIUM_CACHE_DIRS)
        else:
            roots = (p.profile_dir / "cache2",)
        rules.append(
            CleanupRule(f"browser_cache_{i}", "browser_cache", roots, min_age=timedelta(0))
        )
    names = ", ".join(sorted({p.browser for p in profiles})) or "nenhum navegador encontrado"
    return Category(
        "browser_cache",
        "Cache de navegadores",
        f"Páginas e imagens guardadas temporariamente ({names}). Não remove cookies, "
        "senhas, sessões, favoritos nem histórico.",
        rules=tuple(rules),
        browsers=tuple(profiles),
    )


def _recycle_bin() -> Category:
    return Category(
        "recycle_bin",
        "Lixeira",
        "Esvazia a Lixeira de todas as unidades. Esta ação não pode ser desfeita.",
        kind=CategoryKind.RECYCLE_BIN,
        default_selected=False,
    )


def _old_logs(f: KnownFolders) -> Category:
    return Category(
        "old_logs",
        "Arquivos de log antigos",
        f"Arquivos .log e .etl com mais de 30 dias em {f.windows / 'Logs'}.",
        rules=(
            CleanupRule(
                "old_logs",
                "old_logs",
                (f.windows / "Logs",),
                min_age=timedelta(days=30),
                only_extensions=frozenset({".log", ".etl"}),
            ),
        ),
        requires_admin=True,
    )


def _thumbnails(f: KnownFolders) -> Category:
    explorer = f.local_appdata / "Microsoft" / "Windows" / "Explorer"
    return Category(
        "thumbnails",
        "Miniaturas em cache",
        "Banco de miniaturas do Explorador (thumbcache_*.db). É recriado ao abrir as "
        "pastas; arquivos em uso pelo Explorador são pulados.",
        rules=(
            CleanupRule(
                "thumbnails",
                "thumbnails",
                (explorer,),
                min_age=timedelta(0),
                allowed_extensions=frozenset({".db"}),
                file_prefixes=("thumbcache_",),
                recursive=False,
            ),
        ),
    )


def _setup_temp(f: KnownFolders) -> Category:
    return Category(
        "setup_temp",
        "Arquivos temporários de instalação",
        "Downloads do Windows Update já usados, com mais de 10 dias "
        f"({f.windows / 'SoftwareDistribution' / 'Download'}).",
        rules=(
            CleanupRule(
                "setup_temp",
                "setup_temp",
                (f.windows / "SoftwareDistribution" / "Download",),
                min_age=timedelta(days=10),
            ),
        ),
        requires_admin=True,
    )


def _history(profiles: list[BrowserProfile]) -> Category:
    chromium = [p for p in profiles if p.engine is Engine.CHROMIUM]
    rules = tuple(
        CleanupRule(
            f"history_{i}",
            "browser_history",
            (p.profile_dir,),
            min_age=timedelta(0),
            file_names=CHROMIUM_HISTORY_FILES,
            recursive=False,
        )
        for i, p in enumerate(chromium)
    )
    notes = []
    if any(p.engine is Engine.FIREFOX for p in profiles):
        notes.append(
            "Firefox: o histórico fica no mesmo arquivo dos favoritos, então não é removido. "
            "Use Ctrl+Shift+Del no próprio Firefox."
        )
    names = ", ".join(sorted({p.browser for p in chromium})) or "nenhum navegador compatível"
    return Category(
        "browser_history",
        "Histórico de navegação",
        f"Páginas visitadas, sugestões da barra de endereços e mais visitados ({names}). "
        "Não remove cookies, senhas, sessões, favoritos nem downloads salvos.",
        rules=rules,
        browsers=tuple(chromium),
        default_selected=False,
        notes=tuple(notes),
    )


def safe(policy: ProtectionPolicy, categories: list[Category]) -> list[Category]:
    """Remove regras cujas raízes conflitam com locais protegidos (ex.: pasta redirecionada)."""
    result = []
    for cat in categories:
        kept = []
        for rule in cat.rules:
            try:
                for root in rule.roots:
                    policy.validate_rule_root(root)
            except ProtectionError as exc:
                log.warning("regra %s descartada: %s", rule.rule_id, exc)
                continue
            kept.append(rule)
        result.append(
            Category(
                cat.key,
                cat.title,
                cat.description,
                cat.kind,
                tuple(kept),
                cat.requires_admin,
                cat.browsers,
                cat.default_selected,
                cat.notes,
            )
        )
    return result


def cleaner_categories(f: KnownFolders, profiles: list[BrowserProfile]) -> list[Category]:
    """As 8 categorias do módulo Limpeza, na ordem do briefing."""
    return [
        _windows_temp(f),
        _user_temp(f),
        _app_cache(f),
        _browser_cache(profiles),
        _recycle_bin(),
        _old_logs(f),
        _thumbnails(f),
        _setup_temp(f),
    ]


def privacy_categories(f: KnownFolders, profiles: list[BrowserProfile]) -> list[Category]:
    return [_history(profiles), _browser_cache(profiles), _user_temp(f)]
