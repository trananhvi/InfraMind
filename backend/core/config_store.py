"""
core/config_store.py  —  SQLite-backed per-stack configuration
"""
from __future__ import annotations
import json, os, sqlite3, threading
from pathlib import Path

DB_PATH = Path(os.getenv("INFRAMIND_DB", "inframind.db"))

_lock = threading.Lock()

def _conn() -> sqlite3.Connection:
    c = sqlite3.connect(str(DB_PATH))
    c.row_factory = sqlite3.Row
    return c

def init_db() -> None:
    with _lock, _conn() as c:
        c.execute("""
            CREATE TABLE IF NOT EXISTS stack_config (
                stack_id TEXT PRIMARY KEY,
                fields   TEXT NOT NULL DEFAULT '{}',
                status   TEXT NOT NULL DEFAULT 'disconnected',
                message  TEXT NOT NULL DEFAULT ''
            )
        """)
        c.execute("""
            CREATE TABLE IF NOT EXISTS global_config (
                key   TEXT PRIMARY KEY,
                value TEXT NOT NULL DEFAULT ''
            )
        """)
        c.commit()


# ── Global config ────────────────────────────────────────────────────────────
def get_global(key: str, default: str = "") -> str:
    with _lock, _conn() as c:
        row = c.execute("SELECT value FROM global_config WHERE key=?", (key,)).fetchone()
        return row["value"] if row else default

def set_global(key: str, value: str) -> None:
    with _lock, _conn() as c:
        c.execute("""
            INSERT INTO global_config (key, value) VALUES (?, ?)
            ON CONFLICT(key) DO UPDATE SET value=excluded.value
        """, (key, value))
        c.commit()

def get_all_global() -> dict:
    with _lock, _conn() as c:
        rows = c.execute("SELECT key, value FROM global_config").fetchall()
        return {r["key"]: r["value"] for r in rows}

def get_anthropic_key() -> str:
    """Return AI key: global config first, then env var fallback."""
    key = get_global("anthropic_key")
    return key or os.getenv("ANTHROPIC_API_KEY", "")

def get_config(stack_id: str) -> dict:
    with _lock, _conn() as c:
        row = c.execute("SELECT * FROM stack_config WHERE stack_id=?", (stack_id,)).fetchone()
        if row:
            return {"id": stack_id, "fields": json.loads(row["fields"]),
                    "status": row["status"], "message": row["message"]}
        return {"id": stack_id, "fields": {}, "status": "disconnected", "message": ""}

def save_config(stack_id: str, fields: dict) -> None:
    with _lock, _conn() as c:
        c.execute("""
            INSERT INTO stack_config (stack_id, fields) VALUES (?, ?)
            ON CONFLICT(stack_id) DO UPDATE SET fields=excluded.fields
        """, (stack_id, json.dumps(fields)))
        c.commit()

def set_status(stack_id: str, status: str, message: str = "") -> None:
    with _lock, _conn() as c:
        c.execute("""
            INSERT INTO stack_config (stack_id, fields, status, message) VALUES (?, '{}', ?, ?)
            ON CONFLICT(stack_id) DO UPDATE SET status=excluded.status, message=excluded.message
        """, (stack_id, status, message))
        c.commit()

def get_field(stack_id: str, key: str, default: str = "") -> str:
    cfg = get_config(stack_id)
    return cfg["fields"].get(key, default)
