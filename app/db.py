"""ฐานข้อมูล SQLite (ไฟล์เดียว สำรองง่าย) เปิดโหมด WAL ให้หลายคนใช้พร้อมกันได้"""
import sqlite3
from contextlib import contextmanager

from . import config, pat_form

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

-- ---------- เฟส 2: เตรียม PAT Document ----------
CREATE TABLE IF NOT EXISTS form_slots (
    id           INTEGER PRIMARY KEY,
    code         TEXT NOT NULL UNIQUE,      -- รหัสช่องตามฟอร์ม เช่น 9.3
    section      TEXT NOT NULL,
    section_name TEXT NOT NULL,
    name         TEXT NOT NULL,
    label        TEXT NOT NULL,             -- ชื่อสั้นสำหรับตั้งชื่อไฟล์ เช่น Test_Ping
    sort         INTEGER NOT NULL,
    active       INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS pat_docs (
    id          INTEGER PRIMARY KEY,
    visit_id    INTEGER NOT NULL UNIQUE REFERENCES visits(id) ON DELETE CASCADE,  -- 1 ครั้งที่ไป On Service = 1 PAT
    created_by  INTEGER REFERENCES users(id),
    created_at  TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at  TEXT NOT NULL DEFAULT (datetime('now')),
    reported_by INTEGER REFERENCES users(id),
    reported_at TEXT                       -- กรอก Web AIS แล้วเมื่อไร (NULL = ยังไม่กรอก)
);

CREATE TABLE IF NOT EXISTS pat_items (     -- รูปในแต่ละช่อง (รูปเดียวอยู่ได้หลายช่อง)
    pat_id   INTEGER NOT NULL REFERENCES pat_docs(id) ON DELETE CASCADE,
    slot_id  INTEGER NOT NULL REFERENCES form_slots(id),
    photo_id INTEGER NOT NULL REFERENCES photos(id) ON DELETE CASCADE,
    position INTEGER NOT NULL,
    PRIMARY KEY (pat_id, slot_id, photo_id)
);

CREATE TABLE IF NOT EXISTS pat_na (        -- ช่องที่ทำเครื่องหมายว่า "ไม่ใช้กับงานนี้"
    pat_id  INTEGER NOT NULL REFERENCES pat_docs(id) ON DELETE CASCADE,
    slot_id INTEGER NOT NULL REFERENCES form_slots(id),
    PRIMARY KEY (pat_id, slot_id)
);
CREATE INDEX IF NOT EXISTS idx_pat_items_photo ON pat_items(photo_id);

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
        # ช่องของฟอร์ม PAT Document: เพิ่มช่องใหม่และอัปเดตชื่อ/ลำดับให้ตรงกับ pat_form.SLOTS
        for i, (code, section, section_name, name, label) in enumerate(pat_form.SLOTS):
            conn.execute(
                """INSERT INTO form_slots(code, section, section_name, name, label, sort, active)
                   VALUES (?,?,?,?,?,?,1)
                   ON CONFLICT(code) DO UPDATE SET section=excluded.section, section_name=excluded.section_name,
                   name=excluded.name, label=excluded.label, sort=excluded.sort, active=1""",
                (code, section, section_name, name, label, i),
            )
        codes = [c[0] for c in pat_form.SLOTS]
        conn.execute(f"UPDATE form_slots SET active = 0 WHERE code NOT IN ({','.join('?' * len(codes))})", codes)
        conn.execute("DELETE FROM sessions WHERE expires_at < datetime('now')")
        conn.commit()
    finally:
        conn.close()


def audit(conn, user_id, action: str, target: str = "", detail: str = "", ip: str = "") -> None:
    conn.execute(
        "INSERT INTO audit_log(user_id, action, target, detail, ip) VALUES (?,?,?,?,?)",
        (user_id, action, target[:200], detail[:500], ip[:64]),
    )
