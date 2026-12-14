"""ฐานข้อมูล SQLite (ไฟล์เดียว สำรองง่าย) เปิดโหมด WAL ให้หลายคนใช้พร้อมกันได้"""
import sqlite3
from contextlib import contextmanager

from . import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id            INTEGER PRIMARY KEY,
    username      TEXT NOT NULL UNIQUE COLLATE NOCASE,
    name          TEXT NOT NULL,
    role          TEXT NOT NULL CHECK (role IN ('admin','engineer')),
    password_hash TEXT NOT NULL,
    active        INTEGER NOT NULL DEFAULT 1,
    created_at    TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS sessions (
    token_hash TEXT PRIMARY KEY,           -- เก็บแค่ค่า hash ของ token ไม่เก็บ token จริง
    user_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    csrf       TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS sites (
    id            INTEGER PRIMARY KEY,
    non_mobile_no TEXT NOT NULL UNIQUE,     -- กันเลขซ้ำที่ระดับฐานข้อมูล
    name          TEXT NOT NULL DEFAULT '',
    created_by    INTEGER REFERENCES users(id),
    created_at    TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS visit_types (
    id     INTEGER PRIMARY KEY,
    code   TEXT NOT NULL UNIQUE,
    name   TEXT NOT NULL,
    active INTEGER NOT NULL DEFAULT 1,
    sort   INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS visits (
    id         INTEGER PRIMARY KEY,
    site_id    INTEGER NOT NULL REFERENCES sites(id) ON DELETE CASCADE,
    type_id    INTEGER NOT NULL REFERENCES visit_types(id),
    visit_date TEXT NOT NULL,
    note       TEXT NOT NULL DEFAULT '',
    created_by INTEGER REFERENCES users(id),
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE (site_id, type_id, visit_date)
);

CREATE TABLE IF NOT EXISTS photos (
    id            INTEGER PRIMARY KEY,
    visit_id      INTEGER NOT NULL REFERENCES visits(id) ON DELETE CASCADE,
    storage_key   TEXT NOT NULL UNIQUE,
    thumb_key     TEXT,
    original_name TEXT NOT NULL DEFAULT '',
    ext           TEXT NOT NULL,
    mime          TEXT NOT NULL,
    size_bytes    INTEGER NOT NULL,
    sha256        TEXT NOT NULL,
    width         INTEGER,
    height        INTEGER,
    uploaded_by   INTEGER REFERENCES users(id),
    uploaded_at   TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_photos_visit ON photos(visit_id);

CREATE TABLE IF NOT EXISTS audit_log (
    id         INTEGER PRIMARY KEY,
    user_id    INTEGER REFERENCES users(id),
    action     TEXT NOT NULL,
    target     TEXT NOT NULL DEFAULT '',
    detail     TEXT NOT NULL DEFAULT '',
    ip         TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
"""


def connect() -> sqlite3.Connection:
    conn = sqlite3.connect(config.DB_PATH, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 10000")
    return conn


@contextmanager
def tx():
    """เปิดการเชื่อมต่อ ทำงาน แล้ว commit หรือ rollback ให้อัตโนมัติ"""
    conn = connect()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init() -> None:
    config.ensure_dirs()
    conn = connect()
    try:
        conn.execute("PRAGMA journal_mode = WAL")
        conn.executescript(SCHEMA)
        for i, (code, name) in enumerate(config.VISIT_TYPES):
            conn.execute(
                "INSERT OR IGNORE INTO visit_types(code, name, sort) VALUES (?,?,?)",
                (code, name, i),
            )
            conn.execute("UPDATE visit_types SET name = ?, sort = ?, active = 1 WHERE code = ?", (name, i, code))
        # ปิดประเภทที่ไม่อยู่ในรายการแล้ว (ไม่ลบ เพื่อให้รูปเก่าที่อ้างถึงยังแสดงได้)
        active_codes = [code for code, _ in config.VISIT_TYPES]
        conn.execute(
            f"UPDATE visit_types SET active = 0 WHERE code NOT IN ({','.join('?' * len(active_codes))})",
            active_codes,
        )
        conn.execute("DELETE FROM sessions WHERE expires_at < datetime('now')")
        conn.commit()
    finally:
        conn.close()


def audit(conn, user_id, action: str, target: str = "", detail: str = "", ip: str = "") -> None:
    conn.execute(
        "INSERT INTO audit_log(user_id, action, target, detail, ip) VALUES (?,?,?,?,?)",
        (user_id, action, target[:200], detail[:500], ip[:64]),
    )
