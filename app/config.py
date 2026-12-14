"""ค่าตั้งค่าทั้งหมดอ่านจาก environment (ไฟล์ .env) เพื่อให้ย้ายเครื่องได้โดยไม่แก้โค้ด"""
import os
from pathlib import Path


def _int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, default))
    except ValueError:
        return default


DATA_DIR = Path(os.environ.get("DATA_DIR", "/data"))
DB_PATH = DATA_DIR / "app.db"
PHOTO_DIR = DATA_DIR / "photos"
TMP_DIR = DATA_DIR / "tmp"
BACKUP_DIR = DATA_DIR / "backups"

# ความยาวเลข Non-Mobile (0 = ไม่ตรวจความยาว)
NON_MOBILE_LENGTH = _int("NON_MOBILE_LENGTH", 10)
MAX_UPLOAD_MB = _int("MAX_UPLOAD_MB", 30)
MAX_UPLOAD_BYTES = MAX_UPLOAD_MB * 1024 * 1024
MAX_ZIP_PHOTOS = _int("MAX_ZIP_PHOTOS", 500)
SESSION_HOURS = _int("SESSION_HOURS", 12)

# จำกัดการเดารหัสผ่าน: ผิดได้กี่ครั้งภายในกี่นาที
LOGIN_MAX_FAILS = _int("LOGIN_MAX_FAILS", 5)
LOGIN_WINDOW_MIN = _int("LOGIN_WINDOW_MIN", 15)

# auto = ใช้ Secure cookie เมื่อเข้าผ่าน https เท่านั้น / true / false
COOKIE_SECURE = os.environ.get("COOKIE_SECURE", "auto").strip().lower()

THUMB_SIZE = 480

# ประเภทการไปหน้างานที่เลือกได้ตอนอัปโหลด
# ประเภทที่เอาออกจากรายการนี้จะถูกปิด (ไม่ให้อัปโหลดใหม่) แต่รูปเก่าที่เคยอัปไว้ยังดูและดาวน์โหลดได้
VISIT_TYPES = [
    ("SURVEY", "Survey"),
    ("ONSVC5G", "On Service 5G"),
    ("ONSVC4G", "On Service 4G"),
    ("FIBER", "ภาพสายหัวต่อ Fiber"),
]


def ensure_dirs() -> None:
    for d in (DATA_DIR, PHOTO_DIR, TMP_DIR, BACKUP_DIR):
        d.mkdir(parents=True, exist_ok=True)
