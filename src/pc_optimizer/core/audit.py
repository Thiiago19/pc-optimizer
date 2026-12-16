"""Registro de auditoria de todas as operações que alteram o sistema.

Cada evento é gravado em SQLite (para consulta e relatórios na interface) e em um
arquivo JSON Lines (legível sem o app). Falha ao gravar a auditoria interrompe a
operação: sem registro, não há alteração.
"""

from __future__ import annotations

import json
import sqlite3
import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

_SCHEMA = """
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    at TEXT NOT NULL,
    kind TEXT NOT NULL,
    plan_id TEXT,
    data TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_events_plan ON events(plan_id);
"""


class AuditLog:
    """Gravação de eventos de auditoria, segura para uso a partir de várias threads."""

    def __init__(self, directory: Path) -> None:
        directory.mkdir(parents=True, exist_ok=True)
        self.db_path = directory / "audit.sqlite3"
        self.jsonl_path = directory / "audit.jsonl"
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(self.db_path, check_same_thread=False)
        self._conn.executescript(_SCHEMA)
        self._conn.commit()

    def record(self, kind: str, **data: Any) -> None:
        at = datetime.now(UTC).isoformat()
        plan_id = data.get("plan_id")
        payload = json.dumps(data, ensure_ascii=False, sort_keys=True, default=str)
        line = json.dumps({"at": at, "kind": kind, **data}, ensure_ascii=False, default=str)
        with self._lock:
            self._conn.execute(
                "INSERT INTO events (at, kind, plan_id, data) VALUES (?, ?, ?, ?)",
                (at, kind, plan_id, payload),
            )
            self._conn.commit()
            with self.jsonl_path.open("a", encoding="utf-8") as fh:
                fh.write(line + "\n")

    def events(self, plan_id: str | None = None) -> list[dict[str, Any]]:
        query = "SELECT at, kind, data FROM events"
        params: tuple[str, ...] = ()
        if plan_id is not None:
            query += " WHERE plan_id = ?"
            params = (plan_id,)
        query += " ORDER BY id"
        with self._lock:
            rows = self._conn.execute(query, params).fetchall()
        result: list[dict[str, Any]] = []
        for at, kind, data in rows:
            event: dict[str, Any] = {"at": at, "kind": kind}
            event.update(json.loads(data))
            result.append(event)
        return result

    def close(self) -> None:
        with self._lock:
            self._conn.close()
