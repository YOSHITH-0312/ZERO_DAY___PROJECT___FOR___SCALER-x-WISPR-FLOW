"""Tiny SQLite store for visit records. Every record belongs to one anonymous browser id."""
import json
import os
import sqlite3
from datetime import datetime, timedelta, timezone

DB_PATH = os.getenv("DB_PATH", "data/records.db")


def _conn():
    os.makedirs(os.path.dirname(DB_PATH) or ".", exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init():
    with _conn() as c:
        c.execute("""CREATE TABLE IF NOT EXISTS records (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            client_id TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            transcript TEXT NOT NULL,
            language TEXT,
            source TEXT,
            risk_level TEXT,
            data TEXT NOT NULL)""")
        try:  # older databases made before client_id existed
            c.execute("ALTER TABLE records ADD COLUMN client_id TEXT NOT NULL DEFAULT ''")
        except sqlite3.OperationalError:
            pass


def save(client_id, transcript, language, source, record):
    with _conn() as c:
        cur = c.execute(
            "INSERT INTO records (client_id, created_at, transcript, language, source, risk_level, data)"
            " VALUES (?,?,?,?,?,?,?)",
            (client_id, datetime.now(timezone.utc).isoformat(timespec="seconds"), transcript, language,
             source, record["risk_level"], json.dumps(record, ensure_ascii=False)))
        return cur.lastrowid


def _row(r):
    return {"id": r["id"], "created_at": r["created_at"], "transcript": r["transcript"],
            "language": r["language"], "source": r["source"], "risk_level": r["risk_level"],
            "record": json.loads(r["data"])}


def list_records(client_id, limit=20):
    with _conn() as c:
        rows = c.execute("SELECT * FROM records WHERE client_id = ? ORDER BY id DESC LIMIT ?",
                         (client_id, limit)).fetchall()
    return [_row(r) for r in rows]


def get(client_id, record_id):
    with _conn() as c:
        r = c.execute("SELECT * FROM records WHERE id = ? AND client_id = ?", (record_id, client_id)).fetchone()
    return _row(r) if r else None


def delete(client_id, record_id):
    with _conn() as c:
        return c.execute("DELETE FROM records WHERE id = ? AND client_id = ?", (record_id, client_id)).rowcount > 0


def purge_old(days):
    """Retention: remove records older than `days` days."""
    cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat(timespec="seconds")
    with _conn() as c:
        return c.execute("DELETE FROM records WHERE created_at < ?", (cutoff,)).rowcount
