"""คำสั่งดูแลระบบ (รันในคอนเทนเนอร์) — ไม่มีหน้าเว็บสำหรับสร้างผู้ใช้ เพื่อลดช่องทางโจมตี

ตัวอย่าง:
  docker compose exec app python -m app.cli create-user --username somchai --name "สมชาย" --role engineer
  docker compose exec app python -m app.cli set-password --username somchai
  docker compose exec app python -m app.cli disable-user --username somchai
  docker compose exec app python -m app.cli list-users
  docker compose exec app python -m app.cli backup
  docker compose exec app python -m app.cli audit --limit 30
"""
import argparse
import getpass
import sqlite3
import sys
import tarfile
from datetime import datetime
from pathlib import Path

from . import config, db, security

MIN_PASSWORD = 10


def ask_password() -> str:
    for _ in range(3):
        p1 = getpass.getpass("รหัสผ่าน (อย่างน้อย 10 ตัวอักษร): ")
        if len(p1) < MIN_PASSWORD:
            print("สั้นเกินไป")
            continue
        if p1 != getpass.getpass("พิมพ์รหัสผ่านอีกครั้ง: "):
            print("รหัสผ่านไม่ตรงกัน")
            continue
        return p1
    sys.exit("ยกเลิก")


def create_user(a):
    pw = a.password or ask_password()
    if len(pw) < MIN_PASSWORD:
        sys.exit("รหัสผ่านสั้นเกินไป")
    with db.tx() as conn:
        try:
            conn.execute("INSERT INTO users(username, name, role, password_hash) VALUES (?,?,?,?)",
                         (a.username.lower(), a.name, a.role, security.hash_password(pw)))
        except sqlite3.IntegrityError:
            sys.exit("มีชื่อผู้ใช้นี้แล้ว")
        db.audit(conn, None, "user_create", a.username, a.role, "cli")
    print(f"สร้างผู้ใช้ {a.username} ({a.role}) แล้ว")


def set_password(a):
    pw = a.password or ask_password()
    with db.tx() as conn:
        cur = conn.execute("UPDATE users SET password_hash = ?, active = 1 WHERE username = ?",
                           (security.hash_password(pw), a.username.lower()))
        if not cur.rowcount:
            sys.exit("ไม่พบผู้ใช้")
        conn.execute("DELETE FROM sessions WHERE user_id = (SELECT id FROM users WHERE username = ?)",
                     (a.username.lower(),))
        db.audit(conn, None, "user_set_password", a.username, ip="cli")
    print("เปลี่ยนรหัสผ่านแล้ว และออกจากระบบทุกอุปกรณ์ของผู้ใช้นี้")


def disable_user(a):
    with db.tx() as conn:
        cur = conn.execute("UPDATE users SET active = 0 WHERE username = ?", (a.username.lower(),))
        if not cur.rowcount:
            sys.exit("ไม่พบผู้ใช้")
        conn.execute("DELETE FROM sessions WHERE user_id = (SELECT id FROM users WHERE username = ?)",
                     (a.username.lower(),))
        db.audit(conn, None, "user_disable", a.username, ip="cli")
    print("ปิดบัญชีแล้ว")


def list_users(a):
    with db.tx() as conn:
        for r in conn.execute("SELECT username, name, role, active, created_at FROM users ORDER BY id"):
            print(f"{r['username']:<16} {r['role']:<9} {'ใช้งาน' if r['active'] else 'ปิด':<6} {r['name']}")


def audit(a):
    with db.tx() as conn:
        rows = conn.execute(
            """SELECT datetime(a.created_at, '+7 hours') AS created_at, COALESCE(u.username,'-') AS who, a.action, a.target, a.detail, a.ip
               FROM audit_log a LEFT JOIN users u ON u.id = a.user_id ORDER BY a.id DESC LIMIT ?""",
            (a.limit,)).fetchall()
    for r in rows:
        print(f"{r['created_at']}  {r['who']:<12} {r['action']:<18} {r['target']:<12} {r['detail']}  {r['ip']}")


def backup(a):
    """สำรองฐานข้อมูล (แบบ consistent ระหว่างระบบทำงาน) + รูปทั้งหมด เป็นไฟล์ .tar.gz"""
    config.ensure_dirs()
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    db_copy = config.TMP_DIR / f"app-{stamp}.db"
    src = db.connect()
    dst = sqlite3.connect(db_copy)
    with dst:
        src.backup(dst)
    src.close()
    dst.close()
    out = config.BACKUP_DIR / f"backup-{stamp}.tar.gz"
    with tarfile.open(out, "w:gz") as tar:
        tar.add(db_copy, arcname="app.db")
        tar.add(config.PHOTO_DIR, arcname="photos")
    db_copy.unlink()
    backups = sorted(config.BACKUP_DIR.glob("backup-*.tar.gz"))
    for old in backups[:-a.keep]:
        old.unlink()
    print(out)


def main():
    db.init()
    p = argparse.ArgumentParser(prog="python -m app.cli")
    sub = p.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("create-user")
    c.add_argument("--username", required=True)
    c.add_argument("--name", required=True)
    c.add_argument("--role", choices=["admin", "engineer"], default="engineer")
    c.add_argument("--password", help=argparse.SUPPRESS)  # ใช้ในการทดสอบอัตโนมัติเท่านั้น
    c.set_defaults(fn=create_user)
    s = sub.add_parser("set-password")
    s.add_argument("--username", required=True)
    s.add_argument("--password", help=argparse.SUPPRESS)
    s.set_defaults(fn=set_password)
    d = sub.add_parser("disable-user")
    d.add_argument("--username", required=True)
    d.set_defaults(fn=disable_user)
    sub.add_parser("list-users").set_defaults(fn=list_users)
    au = sub.add_parser("audit")
    au.add_argument("--limit", type=int, default=30)
    au.set_defaults(fn=audit)
    b = sub.add_parser("backup")
    b.add_argument("--keep", type=int, default=7, help="เก็บไฟล์สำรองล่าสุดกี่ไฟล์")
    b.set_defaults(fn=backup)
    a = p.parse_args()
    a.fn(a)


if __name__ == "__main__":
    main()
