"""Contagem de eventos do log Sistema (somente leitura)."""

from __future__ import annotations

import logging
import re
import sys
from datetime import UTC, datetime

log = logging.getLogger(__name__)

_TIME_RE = re.compile(r"SystemTime=['\"]([^'\"]+)['\"]")


def build_xpath(provider: str, event_ids: tuple[int, ...], days: int) -> str:
    ids = " or ".join(f"EventID={i}" for i in event_ids)
    ms = days * 86_400_000
    return (
        f"*[System[Provider[@Name='{provider}'] and ({ids}) "
        f"and TimeCreated[timediff(@SystemTime) <= {ms}]]]"
    )


def parse_system_time(xml: str) -> datetime | None:
    match = _TIME_RE.search(xml)
    if not match:
        return None
    text = match.group(1).rstrip("Z")
    if "." in text:
        head, frac = text.split(".", 1)
        text = f"{head}.{frac[:6]}"
    try:
        return datetime.fromisoformat(text).replace(tzinfo=UTC)
    except ValueError:
        return None


def count_events(
    provider: str, event_ids: tuple[int, ...], days: int, channel: str = "System"
) -> tuple[int, datetime | None]:
    """(quantidade, data do mais recente) nos últimos ``days`` dias."""
    if sys.platform != "win32":
        return (0, None)
    import pywintypes
    import win32evtlog

    query = build_xpath(provider, event_ids, days)
    try:
        handle = win32evtlog.EvtQuery(
            channel,
            win32evtlog.EvtQueryChannelPath | win32evtlog.EvtQueryReverseDirection,
            query,
        )
    except pywintypes.error as exc:
        raise OSError(f"log {channel}: {exc}") from exc
    count = 0
    latest: datetime | None = None
    while True:
        events = win32evtlog.EvtNext(handle, 100, -1, 0)
        if not events:
            break
        if latest is None:
            xml = win32evtlog.EvtRender(events[0], win32evtlog.EvtRenderEventXml)
            latest = parse_system_time(xml)
        count += len(events)
    return (count, latest)
