"""ที่เก็บไฟล์รูป แยกเป็นชั้นของตัวเอง (Storage Abstraction)

ตอนนี้เก็บลงดิสก์ในโฟลเดอร์ /data/photos ถ้าภายหลังย้ายไป Object Storage (เช่น S3)
ให้เขียนคลาสใหม่ที่มีเมธอดเดียวกัน แล้วเปลี่ยนตัวแปร `store` ด้านล่าง โค้ดส่วนอื่นไม่ต้องแก้
"""
import os
import re
import secrets
from pathlib import Path

from . import config

_KEY_RE = re.compile(r"^[0-9a-f]{2}/[0-9a-f]{32}(_t)?\.[a-z]{3,4}$")


class LocalStorage:
    def __init__(self, root: Path):
        self.root = root

    def new_key(self, ext: str) -> str:
        h = secrets.token_hex(16)  # ชื่อไฟล์สุ่ม ไม่มีเลข Site หรือชื่อลูกค้าในชื่อไฟล์
        return f"{h[:2]}/{h}.{ext}"

    def thumb_key(self, key: str) -> str:
        stem = key.rsplit(".", 1)[0]
        return f"{stem}_t.jpg"

    def path(self, key: str) -> Path:
        if not _KEY_RE.match(key):  # กันการส่ง path แปลกๆ เช่น ../../etc/passwd
            raise ValueError("invalid storage key")
        return self.root / key

    def save(self, key: str, data: bytes) -> None:
        p = self.path(key)
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(p.suffix + ".part")
        with open(tmp, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, p)  # เขียนเสร็จค่อยเปลี่ยนชื่อ กันไฟล์ครึ่งๆ กลางๆ

    def delete(self, key: str) -> None:
        try:
            self.path(key).unlink()
        except FileNotFoundError:
            pass


store = LocalStorage(config.PHOTO_DIR)
