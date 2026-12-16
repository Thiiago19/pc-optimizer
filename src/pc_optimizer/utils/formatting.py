"""Formatação de valores para exibição em português."""

from __future__ import annotations


def format_bytes(value: float) -> str:
    """1536 -> '1.5 KB'. Usa base 1024, como o Explorador de Arquivos."""
    size = float(value)
    for unit in ("B", "KB", "MB", "GB"):
        if abs(size) < 1024:
            return f"{size:.0f} {unit}" if unit == "B" else f"{size:.1f} {unit}".replace(".", ",")
        size /= 1024
    return f"{size:.1f} TB".replace(".", ",")


def format_rate(bytes_per_second: float | None) -> str:
    if bytes_per_second is None:
        return "—"
    return f"{format_bytes(bytes_per_second)}/s"


def format_uptime(seconds: float) -> str:
    total = int(max(0, seconds))
    days, rem = divmod(total, 86400)
    hours, rem = divmod(rem, 3600)
    minutes = rem // 60
    if days:
        return f"{days} d {hours} h {minutes} min"
    if hours:
        return f"{hours} h {minutes} min"
    return f"{minutes} min"


def format_percent(value: float | None) -> str:
    return "—" if value is None else f"{value:.0f}%"
