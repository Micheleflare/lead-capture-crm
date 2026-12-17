"""SQLite storage for leads and CRM sync attempts."""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta, timezone

from flask import current_app, g

SCHEMA = """
CREATE TABLE IF NOT EXISTS leads (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    first_name        TEXT NOT NULL,
    last_name         TEXT NOT NULL,
    email             TEXT NOT NULL,
    phone             TEXT NOT NULL,
    business_name     TEXT NOT NULL,
    monthly_revenue   INTEGER,
    amount_requested  INTEGER,
    years_in_business REAL,
    product_interest  TEXT NOT NULL,
    source            TEXT NOT NULL,
    notes             TEXT,
    score             INTEGER NOT NULL,
    crm_status        TEXT NOT NULL DEFAULT 'pending',  -- pending | synced | failed | skipped
    crm_id            TEXT,
    created_at        TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_leads_email ON leads(email);
CREATE INDEX IF NOT EXISTS idx_leads_phone ON leads(phone);

CREATE TABLE IF NOT EXISTS crm_attempts (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    lead_id    INTEGER NOT NULL REFERENCES leads(id),
    ok         INTEGER NOT NULL,
    detail     TEXT,
    created_at TEXT NOT NULL
);
"""

FIELDS = (
    "first_name", "last_name", "email", "phone", "business_name", "monthly_revenue",
    "amount_requested", "years_in_business", "product_interest", "source", "notes", "score",
)


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def get_db() -> sqlite3.Connection:
    if "db" not in g:
        g.db = sqlite3.connect(current_app.config["DATABASE"])
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


def close_db(_exc=None) -> None:
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db() -> None:
    get_db().executescript(SCHEMA)


def find_duplicate(email: str, phone: str, days: int = 30) -> sqlite3.Row | None:
    since = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat(timespec="seconds")
    return get_db().execute(
        "SELECT * FROM leads WHERE (email = ? OR phone = ?) AND created_at >= ? ORDER BY id DESC LIMIT 1",
        (email, phone, since),
    ).fetchone()


def insert_lead(data: dict) -> int:
    db = get_db()
    cur = db.execute(
        f"INSERT INTO leads ({', '.join(FIELDS)}, created_at) VALUES ({', '.join('?' * len(FIELDS))}, ?)",
        (*[data.get(f) for f in FIELDS], now()),
    )
    db.commit()
    return cur.lastrowid


def get_lead(lead_id: int) -> sqlite3.Row | None:
    return get_db().execute("SELECT * FROM leads WHERE id = ?", (lead_id,)).fetchone()


def list_leads(status: str | None = None, limit: int = 500) -> list[sqlite3.Row]:
    if status:
        return get_db().execute(
            "SELECT * FROM leads WHERE crm_status = ? ORDER BY id DESC LIMIT ?", (status, limit)
        ).fetchall()
    return get_db().execute("SELECT * FROM leads ORDER BY id DESC LIMIT ?", (limit,)).fetchall()


def record_sync(lead_id: int, ok: bool, status: str, detail: str, crm_id: str | None = None) -> None:
    db = get_db()
    db.execute(
        "INSERT INTO crm_attempts (lead_id, ok, detail, created_at) VALUES (?, ?, ?, ?)",
        (lead_id, int(ok), detail[:500], now()),
    )
    db.execute(
        "UPDATE leads SET crm_status = ?, crm_id = COALESCE(?, crm_id) WHERE id = ?",
        (status, crm_id, lead_id),
    )
    db.commit()


def stats() -> dict:
    row = get_db().execute(
        """SELECT COUNT(*) AS total,
                  SUM(crm_status = 'synced') AS synced,
                  SUM(crm_status = 'failed') AS failed,
                  ROUND(AVG(score)) AS avg_score
           FROM leads"""
    ).fetchone()
    return {k: (row[k] or 0) for k in row.keys()}
