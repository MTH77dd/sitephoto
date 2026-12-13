"""รหัสผ่าน, session, CSRF และการจำกัดการเดารหัสผ่าน"""
import base64
import hashlib
import hmac
import secrets
import threading
import time
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone

from . import config

# ---------- รหัสผ่าน (scrypt จากไลบรารีมาตรฐานของ Python) ----------
_N, _R, _P = 2**15, 8, 1
_MAXMEM = 64 * 1024 * 1024


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    dk = hashlib.scrypt(password.encode(), salt=salt, n=_N, r=_R, p=_P, maxmem=_MAXMEM)
    b64 = lambda b: base64.b64encode(b).decode()
    return f"scrypt${_N}${_R}${_P}${b64(salt)}${b64(dk)}"


def verify_password(password: str, stored: str) -> bool:
    try:
        algo, n, r, p, salt_b64, dk_b64 = stored.split("$")
        if algo != "scrypt":
            return False
        salt, expected = base64.b64decode(salt_b64), base64.b64decode(dk_b64)
        dk = hashlib.scrypt(password.encode(), salt=salt, n=int(n), r=int(r), p=int(p), maxmem=_MAXMEM)
        return hmac.compare_digest(dk, expected)
    except Exception:
        return False


# ใช้ตรวจเทียบเมื่อไม่พบชื่อผู้ใช้ ให้เวลาตอบใกล้เคียงกัน (ไม่บอกใบ้ว่าชื่อนี้มีหรือไม่)
_DUMMY_HASH = hash_password(secrets.token_urlsafe(16))


def dummy_verify() -> None:
    verify_password("x", _DUMMY_HASH)


# ---------- Session ----------
def new_token() -> str:
    return secrets.token_urlsafe(32)


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def session_expiry() -> str:
    exp = datetime.now(timezone.utc) + timedelta(hours=config.SESSION_HOURS)
    return exp.strftime("%Y-%m-%d %H:%M:%S")


def cookie_name(secure: bool) -> str:
    # __Host- บังคับให้ cookie ใช้ได้เฉพาะ https โดเมนนี้ และ path=/
    return "__Host-sid" if secure else "sid"


def is_secure_request(request) -> bool:
    if config.COOKIE_SECURE == "true":
        return True
    if config.COOKIE_SECURE == "false":
        return False
    return request.url.scheme == "https"


def csrf_ok(sent: str | None, expected: str) -> bool:
    return bool(sent) and hmac.compare_digest(sent, expected)


# ---------- จำกัดการเดารหัสผ่าน ----------
class LoginLimiter:
    """เก็บเวลาที่ล็อกอินผิดต่อ IP และต่อชื่อผู้ใช้ เกินกำหนดให้รอ"""

    def __init__(self):
        self._fails = defaultdict(deque)
        self._lock = threading.Lock()

    def _prune(self, q: deque, now: float) -> None:
        window = config.LOGIN_WINDOW_MIN * 60
        while q and now - q[0] > window:
            q.popleft()

    @staticmethod
    def _limit(key: str) -> int:
        # ต่อชื่อผู้ใช้ = LOGIN_MAX_FAILS ครั้ง
        # ต่อ IP ให้มากกว่า เพราะช่างหลายคนในออฟฟิศเดียวกันอาจออกเน็ตด้วย IP เดียวกัน
        return config.LOGIN_MAX_FAILS * (6 if key.startswith("ip:") else 1)

    def blocked(self, *keys: str) -> int:
        """คืนจำนวนวินาทีที่ต้องรอ (0 = ล็อกอินได้)"""
        now = time.monotonic()
        wait = 0
        with self._lock:
            for k in keys:
                q = self._fails[k]
                self._prune(q, now)
                if len(q) >= self._limit(k):
                    wait = max(wait, int(config.LOGIN_WINDOW_MIN * 60 - (now - q[0])) + 1)
        return wait

    def fail(self, *keys: str) -> None:
        now = time.monotonic()
        with self._lock:
            for k in keys:
                self._fails[k].append(now)

    def reset(self, *keys: str) -> None:
        with self._lock:
            for k in keys:
                self._fails.pop(k, None)


limiter = LoginLimiter()
