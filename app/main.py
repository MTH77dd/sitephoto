"""เว็บเซิร์ฟเวอร์หลัก (Starlette) : API สำหรับ Login, Site, อัปโหลด, ดาวน์โหลด ZIP"""
import mimetypes
import os
import re
import sqlite3
import tempfile
import unicodedata
import zipfile
from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import quote

from starlette.applications import Starlette
from starlette.background import BackgroundTask
from starlette.concurrency import run_in_threadpool
from starlette.middleware import Middleware
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, RedirectResponse, Response
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

from . import config, db, images, pat_form, security
from .storage import store

STATIC_DIR = Path(__file__).resolve().parent.parent / "static"
mimetypes.add_type("application/manifest+json", ".webmanifest")  # ไฟล์ข้อมูลแอปสำหรับ Add to Home Screen
BKK = timezone(timedelta(hours=7))


# ---------------- เครื่องมือช่วย ----------------
def err(status: int, message: str, **extra) -> JSONResponse:
    return JSONResponse({"error": message, **extra}, status_code=status)


def client_ip(request: Request) -> str:
    return request.client.host if request.client else ""


def normalize_no(raw: str) -> str:
    return re.sub(r"\D", "", raw or "")


def valid_no(no: str) -> bool:
    if not no or len(no) > 20:
        return False
    return config.NON_MOBILE_LENGTH == 0 or len(no) == config.NON_MOBILE_LENGTH


def clean_text(s: str, limit: int) -> str:
    """ตัดอักขระควบคุม/ซ่อน และช่องว่างซ้ำ"""
    s = "".join(c for c in (s or "") if unicodedata.category(c)[0] != "C")
    return re.sub(r"\s+", " ", s).strip()[:limit]


def clean_folder(s: str) -> str:
    s = clean_text(s, 80)
    s = "".join(c for c in s if c not in '\\/:*?"<>|')
    return s.strip(" .")


def no_store(resp: Response) -> Response:
    resp.headers["Cache-Control"] = "no-store"
    return resp


# ---------------- Session / สิทธิ์ ----------------
def load_user(request: Request):
    token = request.cookies.get("__Host-sid") or request.cookies.get("sid")
    if not token:
        return None
    with db.tx() as conn:
        row = conn.execute(
            """SELECT u.id, u.username, u.name, u.role, s.csrf, s.token_hash
               FROM sessions s JOIN users u ON u.id = s.user_id
               WHERE s.token_hash = ? AND s.expires_at > datetime('now') AND u.active = 1""",
            (security.token_hash(token),),
        ).fetchone()
    return dict(row) if row else None


def guard(request: Request, *, write: bool = False, admin: bool = False):
    """คืน (user, None) ถ้าผ่าน หรือ (None, response แจ้งข้อผิดพลาด)"""
    user = load_user(request)
    if not user:
        return None, err(401, "กรุณาเข้าสู่ระบบ")
    if write and not security.csrf_ok(request.headers.get("x-csrf-token"), user["csrf"]):
        return None, err(403, "คำขอไม่ถูกต้อง กรุณารีโหลดหน้า")
    if admin and user["role"] != "admin":
        return None, err(403, "เฉพาะผู้ดูแลระบบ")
    return user, None


# ---------------- หน้าเว็บ ----------------
async def page_index(request: Request):
    if not load_user(request):
        return RedirectResponse("/login", status_code=303)
    return no_store(FileResponse(STATIC_DIR / "index.html"))


async def page_login(request: Request):
    return no_store(FileResponse(STATIC_DIR / "login.html"))


async def healthz(request: Request):
    return JSONResponse({"ok": True})


# ---------------- Login / Logout ----------------
async def api_login(request: Request):
    try:
        body = await request.json()
    except Exception:
        return err(400, "ข้อมูลไม่ถูกต้อง")
    username = clean_text(str(body.get("username", "")), 64).lower()
    password = str(body.get("password", ""))[:256]
    ip = client_ip(request)
    keys = (f"ip:{ip}", f"user:{username}")

    wait = security.limiter.blocked(*keys)
    if wait:
        return err(429, f"ล็อกอินผิดหลายครั้ง กรุณารอ {wait // 60 + 1} นาที")

    def check():
        with db.tx() as conn:
            row = conn.execute(
                "SELECT id, password_hash, active FROM users WHERE username = ?", (username,)
            ).fetchone()
            if not row:
                security.dummy_verify()
                ok = False
            else:
                ok = bool(row["active"]) and security.verify_password(password, row["password_hash"])
            if not ok:
                db.audit(conn, row["id"] if row else None, "login_fail", username, ip=ip)
                return None
            token, csrf = security.new_token(), security.new_token()
            conn.execute(
                "INSERT INTO sessions(token_hash, user_id, csrf, expires_at) VALUES (?,?,?,?)",
                (security.token_hash(token), row["id"], csrf, security.session_expiry()),
            )
            db.audit(conn, row["id"], "login_ok", username, ip=ip)
            return token

    token = await run_in_threadpool(check)
    if not token:
        security.limiter.fail(*keys)
        return err(401, "ชื่อผู้ใช้หรือรหัสผ่านไม่ถูกต้อง")
    security.limiter.reset(f"user:{username}")

    secure = security.is_secure_request(request)
    resp = JSONResponse({"ok": True})
    resp.set_cookie(security.cookie_name(secure), token, max_age=config.SESSION_HOURS * 3600,
                    httponly=True, secure=secure, samesite="lax", path="/")
    return no_store(resp)


def api_logout(request: Request):
    user, bad = guard(request, write=True)
    if bad:
        return bad
    with db.tx() as conn:
        conn.execute("DELETE FROM sessions WHERE token_hash = ?", (user["token_hash"],))
        db.audit(conn, user["id"], "logout", ip=client_ip(request))
    resp = JSONResponse({"ok": True})
    for name in ("__Host-sid", "sid"):
        resp.delete_cookie(name, path="/")
    return resp


def api_me(request: Request):
    user, bad = guard(request)
    if bad:
        return bad
    with db.tx() as conn:
        types = [dict(r) for r in conn.execute(
            "SELECT id, code, name FROM visit_types WHERE active = 1 ORDER BY sort, id")]
    return no_store(JSONResponse({
        "user": {"name": user["name"], "username": user["username"], "role": user["role"]},
        "csrf": user["csrf"],
        "visit_types": types,
        "non_mobile_length": config.NON_MOBILE_LENGTH,
        "max_upload_mb": config.MAX_UPLOAD_MB,
        "today": datetime.now(BKK).date().isoformat(),
        "pat_types": list(pat_form.PAT_VISIT_TYPES),
    }))


# ---------------- Site ----------------
def site_payload(conn, site) -> dict:
    visits = conn.execute(
        """SELECT v.id, v.visit_date, v.note, t.name AS type_name, t.code AS type_code
           FROM visits v JOIN visit_types t ON t.id = v.type_id
           WHERE v.site_id = ? ORDER BY v.visit_date DESC, v.id DESC""",
        (site["id"],),
    ).fetchall()
    out = []
    for v in visits:
        photos = conn.execute(
            """SELECT p.id, p.ext, p.size_bytes, p.width, p.height, p.original_name,
                      p.thumb_key IS NOT NULL AS has_thumb, p.uploaded_at, u.name AS uploaded_by
               FROM photos p LEFT JOIN users u ON u.id = p.uploaded_by
               WHERE p.visit_id = ? ORDER BY p.id""",
            (v["id"],),
        ).fetchall()
        out.append({**dict(v), "photos": [dict(p) for p in photos], "pat": pat_summary(conn, v["id"])})
    creator = conn.execute("SELECT name FROM users WHERE id = ?", (site["created_by"],)).fetchone()
    return {
        "non_mobile_no": site["non_mobile_no"], "name": site["name"],
        "created_at": site["created_at"], "created_by": creator["name"] if creator else "",
        "visits": out,
    }


def api_site_get(request: Request):
    user, bad = guard(request)
    if bad:
        return bad
    no = normalize_no(request.path_params["no"])
    if not valid_no(no):
        return err(400, "เลข Non-Mobile ไม่ถูกต้อง")
    with db.tx() as conn:
        site = conn.execute("SELECT * FROM sites WHERE non_mobile_no = ?", (no,)).fetchone()
        if not site:
            return no_store(err(404, "ยังไม่มี Site นี้", non_mobile_no=no))
        return no_store(JSONResponse(site_payload(conn, site)))


async def api_site_rename(request: Request):
    user, bad = guard(request, write=True)
    if bad:
        return bad
    no = normalize_no(request.path_params["no"])
    try:
        body = await request.json()
    except Exception:
        return err(400, "ข้อมูลไม่ถูกต้อง")
    name = clean_text(str(body.get("name", "")), 120)
    with db.tx() as conn:
        site = conn.execute("SELECT id, name FROM sites WHERE non_mobile_no = ?", (no,)).fetchone()
        if not site:
            return err(404, "ยังไม่มี Site นี้")
        conn.execute("UPDATE sites SET name = ? WHERE id = ?", (name, site["id"]))
        db.audit(conn, user["id"], "site_rename", no, f"{site['name']} -> {name}", client_ip(request))
    return JSONResponse({"ok": True, "name": name})


def get_or_create_site(conn, no: str, name: str, user_id: int):
    """สร้าง Site ถ้ายังไม่มี ถ้ามีคนสร้างเลขเดียวกันพร้อมกัน UNIQUE จะกันไว้ แล้วใช้ของเดิม"""
    row = conn.execute("SELECT * FROM sites WHERE non_mobile_no = ?", (no,)).fetchone()
    if row:
        return row, False
    try:
        conn.execute("INSERT INTO sites(non_mobile_no, name, created_by) VALUES (?,?,?)", (no, name, user_id))
        created = True
    except sqlite3.IntegrityError:
        created = False
    return conn.execute("SELECT * FROM sites WHERE non_mobile_no = ?", (no,)).fetchone(), created


# ---------------- อัปโหลด (1 คำขอ = 1 รูป) ----------------
async def api_upload(request: Request):
    user, bad = guard(request, write=True)
    if bad:
        return bad
    try:
        form = await request.form(max_files=1, max_fields=10)
    except Exception:
        return err(400, "ข้อมูลอัปโหลดไม่ถูกต้อง")
    try:
        no = normalize_no(str(form.get("non_mobile_no", "")))
        if not valid_no(no):
            return err(400, "เลข Non-Mobile ไม่ถูกต้อง")
        site_name = clean_text(str(form.get("site_name", "")), 120)
        try:
            type_id = int(form.get("type_id", 0))
            visit_date = date.fromisoformat(str(form.get("visit_date", "")))
        except ValueError:
            return err(400, "ประเภทงานหรือวันที่ไม่ถูกต้อง")
        today = datetime.now(BKK).date()
        if not (date(2020, 1, 1) <= visit_date <= today + timedelta(days=1)):
            return err(400, "วันที่ไปหน้างานไม่อยู่ในช่วงที่รับได้")

        upload = form.get("file")
        if upload is None or not hasattr(upload, "read"):
            return err(400, "ไม่พบไฟล์")
        data = await upload.read(config.MAX_UPLOAD_BYTES + 1)
        if len(data) > config.MAX_UPLOAD_BYTES:
            return err(413, f"ไฟล์ใหญ่เกิน {config.MAX_UPLOAD_MB} MB")
        if not data:
            return err(400, "ไฟล์ว่าง")
        original_name = clean_text(upload.filename or "", 150)
    finally:
        await form.close()

    try:
        info = await run_in_threadpool(images.inspect, data)
    except images.BadImage as e:
        with db.tx() as conn:
            db.audit(conn, user["id"], "upload_rejected", no, f"{original_name}: {e}", client_ip(request))
        return err(415, str(e))

    def save():
        key = store.new_key(info["ext"])
        thumb = store.thumb_key(key) if info["thumb"] else None
        store.save(key, data)
        if thumb:
            store.save(thumb, info["thumb"])
        try:
            with db.tx() as conn:
                if not conn.execute("SELECT 1 FROM visit_types WHERE id = ? AND active = 1", (type_id,)).fetchone():
                    raise LookupError("type")
                site, created = get_or_create_site(conn, no, site_name, user["id"])
                if not created and site_name and not site["name"]:
                    conn.execute("UPDATE sites SET name = ? WHERE id = ?", (site_name, site["id"]))
                conn.execute(
                    "INSERT OR IGNORE INTO visits(site_id, type_id, visit_date, created_by) VALUES (?,?,?,?)",
                    (site["id"], type_id, visit_date.isoformat(), user["id"]),
                )
                visit = conn.execute(
                    "SELECT id FROM visits WHERE site_id = ? AND type_id = ? AND visit_date = ?",
                    (site["id"], type_id, visit_date.isoformat()),
                ).fetchone()
                cur = conn.execute(
                    """INSERT INTO photos(visit_id, storage_key, thumb_key, original_name, ext, mime,
                       size_bytes, sha256, width, height, uploaded_by) VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                    (visit["id"], key, thumb, original_name, info["ext"], info["mime"], info["size"],
                     info["sha256"], info["width"], info["height"], user["id"]),
                )
                dup = conn.execute(
                    """SELECT COUNT(*) FROM photos p JOIN visits v ON v.id = p.visit_id
                       WHERE v.site_id = ? AND p.sha256 = ? AND p.id <> ?""",
                    (site["id"], info["sha256"], cur.lastrowid),
                ).fetchone()[0]
                if created:
                    db.audit(conn, user["id"], "site_create", no, site_name, client_ip(request))
                db.audit(conn, user["id"], "photo_upload", no, f"photo={cur.lastrowid} {original_name}", client_ip(request))
                return {"photo_id": cur.lastrowid, "site_created": created, "duplicate": dup > 0,
                        "size": info["size"], "has_thumb": bool(thumb)}
        except Exception:
            store.delete(key)  # บันทึกฐานข้อมูลไม่สำเร็จ ลบไฟล์ทิ้ง ไม่ให้มีไฟล์ค้าง
            if thumb:
                store.delete(thumb)
            raise

    try:
        result = await run_in_threadpool(save)
    except LookupError:
        return err(400, "ประเภทงานไม่ถูกต้อง")
    return JSONResponse(result)


# ---------------- รูป ----------------
def _photo_row(conn, photo_id: int):
    return conn.execute(
        """SELECT p.*, s.non_mobile_no FROM photos p
           JOIN visits v ON v.id = p.visit_id JOIN sites s ON s.id = v.site_id
           WHERE p.id = ?""", (photo_id,)).fetchone()


def api_photo_file(request: Request):
    user, bad = guard(request)
    if bad:
        return bad
    kind = request.path_params["kind"]
    if kind not in ("thumb", "original"):
        return err(404, "ไม่พบ")
    with db.tx() as conn:
        row = _photo_row(conn, request.path_params["id"])
        if not row:
            return err(404, "ไม่พบรูป")
        if kind == "original":
            db.audit(conn, user["id"], "photo_view_original", row["non_mobile_no"], f"photo={row['id']}",
                     client_ip(request))
    if kind == "thumb":
        if not row["thumb_key"]:
            return err(404, "ไม่มีรูปย่อ")
        resp = FileResponse(store.path(row["thumb_key"]), media_type="image/jpeg")
        resp.headers["Cache-Control"] = "private, max-age=600"
        return resp
    resp = FileResponse(store.path(row["storage_key"]), media_type=row["mime"])
    resp.headers["Cache-Control"] = "private, no-store"
    return resp


def api_photo_delete(request: Request):
    user, bad = guard(request, write=True, admin=True)
    if bad:
        return bad
    with db.tx() as conn:
        row = _photo_row(conn, request.path_params["id"])
        if not row:
            return err(404, "ไม่พบรูป")
        conn.execute("DELETE FROM photos WHERE id = ?", (row["id"],))
        conn.execute("DELETE FROM visits WHERE id = ? AND NOT EXISTS (SELECT 1 FROM photos WHERE visit_id = ?)",
                     (row["visit_id"], row["visit_id"]))
        db.audit(conn, user["id"], "photo_delete", row["non_mobile_no"],
                 f"photo={row['id']} {row['original_name']}", client_ip(request))
    store.delete(row["storage_key"])
    if row["thumb_key"]:
        store.delete(row["thumb_key"])
    return JSONResponse({"ok": True})


# ---------------- ดาวน์โหลด ZIP (ไฟล์ต้นฉบับ) ----------------
def api_zip(request: Request):
    user, bad = guard(request)
    if bad:
        return bad
    no = normalize_no(request.query_params.get("site", ""))
    try:
        ids = {int(x) for x in request.query_params.get("ids", "").split(",") if x.strip()}
    except ValueError:
        return err(400, "รายการรูปไม่ถูกต้อง")
    if not valid_no(no) or not ids:
        return err(400, "ต้องระบุ Site และรูปที่ต้องการ")
    if len(ids) > config.MAX_ZIP_PHOTOS:
        return err(400, f"ดาวน์โหลดได้ครั้งละไม่เกิน {config.MAX_ZIP_PHOTOS} รูป")

    with db.tx() as conn:
        site = conn.execute("SELECT id, name FROM sites WHERE non_mobile_no = ?", (no,)).fetchone()
        if not site:
            return err(404, "ยังไม่มี Site นี้")
        rows = conn.execute(
            f"""SELECT p.id, p.storage_key, p.ext, v.visit_date, t.code
                FROM photos p JOIN visits v ON v.id = p.visit_id JOIN visit_types t ON t.id = v.type_id
                WHERE v.site_id = ? AND p.id IN ({",".join("?" * len(ids))})
                ORDER BY v.visit_date, t.sort, p.id""",
            (site["id"], *ids),
        ).fetchall()
        if not rows:
            return err(404, "ไม่พบรูปที่เลือกใน Site นี้")
        folder = clean_folder(request.query_params.get("folder", "")) or clean_folder(f"{no} {site['name']}") or no
        db.audit(conn, user["id"], "zip_download", no, f"{len(rows)} photos, folder={folder}", client_ip(request))

    fd, tmp_path = tempfile.mkstemp(suffix=".zip", dir=config.TMP_DIR)
    os.close(fd)
    counter: dict[tuple, int] = {}
    with zipfile.ZipFile(tmp_path, "w", compression=zipfile.ZIP_STORED) as zf:  # ไม่บีบอัดซ้ำ ไฟล์เท่าต้นฉบับ
        for r in rows:
            k = (r["visit_date"], r["code"])
            counter[k] = counter.get(k, 0) + 1
            name = f"{folder}/{no}_{r['code']}_{r['visit_date'].replace('-', '')}_{counter[k]:02d}.{r['ext']}"
            zf.write(store.path(r["storage_key"]), name)

    ascii_name = re.sub(r"[^A-Za-z0-9._-]", "_", folder) or "photos"
    resp = FileResponse(tmp_path, media_type="application/zip",
                        background=BackgroundTask(os.unlink, tmp_path))
    resp.headers["Content-Disposition"] = (
        f'attachment; filename="{ascii_name}.zip"; filename*=UTF-8\'\'{quote(folder + ".zip")}')
    resp.headers["Cache-Control"] = "no-store"
    return resp


# ---------------- เฟส 2: เตรียม PAT Document ----------------
def _pat_types_sql() -> tuple[str, tuple]:
    return ",".join("?" * len(pat_form.PAT_VISIT_TYPES)), tuple(pat_form.PAT_VISIT_TYPES)


def pat_file_name(code: str, label: str, index: int, total: int, ext: str) -> str:
    """ชื่อไฟล์ตามช่อง: 9.3_Test_Ping.png หรือ 9.3_Test_Ping_02.png เมื่อช่องมีหลายรูป"""
    return f"{code}_{label}" + (f"_{index:02d}" if total > 1 else "") + f".{ext}"


def pat_state(conn, pat_id: int) -> dict | None:
    pat = conn.execute(
        """SELECT d.*, v.visit_date, v.site_id, t.name AS type_name, t.code AS type_code,
                  s.non_mobile_no, s.name AS site_name, ur.name AS reported_by_name
           FROM pat_docs d JOIN visits v ON v.id = d.visit_id JOIN visit_types t ON t.id = v.type_id
           JOIN sites s ON s.id = v.site_id LEFT JOIN users ur ON ur.id = d.reported_by
           WHERE d.id = ?""", (pat_id,)).fetchone()
    if not pat:
        return None
    items: dict[int, list] = {}
    for r in conn.execute(
            """SELECT i.slot_id, p.id, p.ext, p.thumb_key IS NOT NULL AS has_thumb
               FROM pat_items i JOIN photos p ON p.id = i.photo_id
               WHERE i.pat_id = ? ORDER BY i.slot_id, i.position""", (pat_id,)):
        items.setdefault(r["slot_id"], []).append(r)
    na = {r[0] for r in conn.execute("SELECT slot_id FROM pat_na WHERE pat_id = ?", (pat_id,))}
    slots, missing, filled, na_count = [], [], 0, 0
    for s in conn.execute("SELECT * FROM form_slots WHERE active = 1 ORDER BY sort"):
        ph = items.get(s["id"], [])
        is_na = s["id"] in na and not ph
        if ph:
            filled += 1
        elif is_na:
            na_count += 1
        else:
            missing.append(s["code"])
        slots.append({
            "id": s["id"], "code": s["code"], "section": s["section"], "section_name": s["section_name"],
            "name": s["name"], "na": is_na,
            "photos": [{"id": p["id"], "has_thumb": bool(p["has_thumb"]), "ext": p["ext"],
                        "file": pat_file_name(s["code"], s["label"], i + 1, len(ph), p["ext"])}
                       for i, p in enumerate(ph)],
        })
    status = "reported" if pat["reported_at"] else ("ready" if not missing else "draft")
    return {
        "id": pat["id"], "visit_id": pat["visit_id"], "visit_date": pat["visit_date"],
        "type_name": pat["type_name"], "non_mobile_no": pat["non_mobile_no"], "site_name": pat["site_name"],
        "status": status, "reported_at": pat["reported_at"], "reported_by": pat["reported_by_name"] or "",
        "updated_at": pat["updated_at"],
        "summary": {"total": len(slots), "filled": filled, "na": na_count, "missing": missing},
        "slots": slots,
    }


def pat_summary(conn, visit_id: int) -> dict | None:
    row = conn.execute("SELECT id FROM pat_docs WHERE visit_id = ?", (visit_id,)).fetchone()
    if not row:
        return None
    st = pat_state(conn, row["id"])
    return {"id": st["id"], "status": st["status"], "missing": len(st["summary"]["missing"]),
            "filled": st["summary"]["filled"], "total": st["summary"]["total"]}


def api_pat_open(request: Request):
    """เปิด (หรือสร้างถ้ายังไม่มี) PAT Document ของครั้งที่ไป On Service"""
    user, bad = guard(request, write=True)
    if bad:
        return bad
    vid = request.path_params["vid"]
    ph, types = _pat_types_sql()
    with db.tx() as conn:
        visit = conn.execute(
            f"""SELECT v.id, v.type_id, s.non_mobile_no FROM visits v JOIN visit_types t ON t.id = v.type_id
                JOIN sites s ON s.id = v.site_id WHERE v.id = ? AND t.code IN ({ph})""", (vid, *types)).fetchone()
        if not visit:
            return err(404, "เตรียม PAT Document ได้เฉพาะครั้งที่ไป On Service")
        row = conn.execute("SELECT id FROM pat_docs WHERE visit_id = ?", (vid,)).fetchone()
        if row:
            return no_store(JSONResponse(pat_state(conn, row["id"])))
        try:
            pid = conn.execute("INSERT INTO pat_docs(visit_id, created_by) VALUES (?,?)", (vid, user["id"])).lastrowid
        except sqlite3.IntegrityError:          # อีกคนสร้างพร้อมกัน ใช้ของเดิม
            pid = conn.execute("SELECT id FROM pat_docs WHERE visit_id = ?", (vid,)).fetchone()["id"]
            return no_store(JSONResponse(pat_state(conn, pid)))
        # ใช้ช่องที่ "ไม่ใช้กับงานนี้" จาก PAT ล่าสุดเป็นค่าเริ่มต้น (งานประเภทเดียวกันมักใช้ช่องชุดเดิม)
        last = conn.execute(
            f"""SELECT d.id FROM pat_docs d JOIN visits v ON v.id = d.visit_id JOIN visit_types t ON t.id = v.type_id
                WHERE d.id <> ? AND t.code IN ({ph}) ORDER BY d.id DESC LIMIT 1""", (pid, *types)).fetchone()
        if last:
            conn.execute("INSERT INTO pat_na(pat_id, slot_id) SELECT ?, slot_id FROM pat_na WHERE pat_id = ?",
                         (pid, last["id"]))
        db.audit(conn, user["id"], "pat_create", visit["non_mobile_no"], f"pat={pid} visit={vid}", client_ip(request))
        return no_store(JSONResponse(pat_state(conn, pid)))


def api_pat_get(request: Request):
    user, bad = guard(request)
    if bad:
        return bad
    with db.tx() as conn:
        st = pat_state(conn, request.path_params["pid"])
    return no_store(JSONResponse(st)) if st else err(404, "ไม่พบ PAT Document")


async def api_pat_slot(request: Request):
    """กำหนดรูปของช่องทั้งชุด (ลำดับตาม photo_ids) หรือทำเครื่องหมายว่าไม่ใช้กับงานนี้"""
    user, bad = guard(request, write=True)
    if bad:
        return bad
    try:
        body = await request.json()
        ids = [int(x) for x in body.get("photo_ids", [])]
        na = bool(body.get("na", False))
    except Exception:
        return err(400, "ข้อมูลไม่ถูกต้อง")
    if len(ids) != len(set(ids)) or len(ids) > 50:
        return err(400, "รายการรูปไม่ถูกต้อง")
    if na and ids:
        return err(400, "ช่องที่มีรูปทำเครื่องหมายว่าไม่ใช้ไม่ได้ ให้เอารูปออกก่อน")
    pid, sid = request.path_params["pid"], request.path_params["sid"]
    with db.tx() as conn:
        pat = conn.execute(
            """SELECT d.id, v.site_id, s.non_mobile_no FROM pat_docs d JOIN visits v ON v.id = d.visit_id
               JOIN sites s ON s.id = v.site_id WHERE d.id = ?""", (pid,)).fetchone()
        slot = conn.execute("SELECT id, code FROM form_slots WHERE id = ? AND active = 1", (sid,)).fetchone()
        if not pat or not slot:
            return err(404, "ไม่พบ PAT Document หรือช่องนี้")
        if ids:   # รูปต้องเป็นของ Site เดียวกันเท่านั้น
            ok = conn.execute(
                f"""SELECT COUNT(*) FROM photos p JOIN visits v ON v.id = p.visit_id
                    WHERE v.site_id = ? AND p.id IN ({",".join("?" * len(ids))})""",
                (pat["site_id"], *ids)).fetchone()[0]
            if ok != len(ids):
                return err(400, "มีรูปที่ไม่ใช่ของ Site นี้")
        conn.execute("DELETE FROM pat_items WHERE pat_id = ? AND slot_id = ?", (pid, sid))
        conn.executemany("INSERT INTO pat_items(pat_id, slot_id, photo_id, position) VALUES (?,?,?,?)",
                         [(pid, sid, p, i) for i, p in enumerate(ids)])
        conn.execute("DELETE FROM pat_na WHERE pat_id = ? AND slot_id = ?", (pid, sid))
        if na:
            conn.execute("INSERT INTO pat_na(pat_id, slot_id) VALUES (?,?)", (pid, sid))
        conn.execute("UPDATE pat_docs SET updated_at = datetime('now') WHERE id = ?", (pid,))
        db.audit(conn, user["id"], "pat_slot", pat["non_mobile_no"],
                 f"pat={pid} {slot['code']}: " + ("ไม่ใช้" if na else f"{len(ids)} รูป {ids}"), client_ip(request))
        return JSONResponse(pat_state(conn, pid))


async def api_pat_reported(request: Request):
    """ทำเครื่องหมายว่ากรอก Web AIS แล้ว หรือยกเลิก"""
    user, bad = guard(request, write=True)
    if bad:
        return bad
    try:
        reported = bool((await request.json()).get("reported"))
    except Exception:
        return err(400, "ข้อมูลไม่ถูกต้อง")
    pid = request.path_params["pid"]
    with db.tx() as conn:
        st = pat_state(conn, pid)
        if not st:
            return err(404, "ไม่พบ PAT Document")
        if reported:
            conn.execute("UPDATE pat_docs SET reported_by = ?, reported_at = datetime('now') WHERE id = ?",
                         (user["id"], pid))
        else:
            conn.execute("UPDATE pat_docs SET reported_by = NULL, reported_at = NULL WHERE id = ?", (pid,))
        db.audit(conn, user["id"], "pat_reported" if reported else "pat_unreported", st["non_mobile_no"],
                 f"pat={pid} missing={len(st['summary']['missing'])}", client_ip(request))
        return JSONResponse(pat_state(conn, pid))


def api_pat_zip(request: Request):
    """ดาวน์โหลดรูปตามช่องฟอร์ม เป็น ZIP ชื่อไฟล์ขึ้นต้นด้วยรหัสช่อง (ไฟล์ต้นฉบับ)"""
    user, bad = guard(request)
    if bad:
        return bad
    pid = request.path_params["pid"]
    with db.tx() as conn:
        st = pat_state(conn, pid)
        if not st:
            return err(404, "ไม่พบ PAT Document")
        files = [(p["file"], p["id"]) for s in st["slots"] for p in s["photos"]]
        if not files:
            return err(400, "ยังไม่มีรูปในช่องใด")
        keys = {r["id"]: r["storage_key"] for r in conn.execute(
            f"SELECT id, storage_key FROM photos WHERE id IN ({','.join('?' * len(files))})", [f[1] for f in files])}
        no = st["non_mobile_no"]
        folder = (clean_folder(request.query_params.get("folder", ""))
                  or clean_folder(f"{no} {st['site_name']} PAT") or no)
        db.audit(conn, user["id"], "pat_zip", no, f"pat={pid} {len(files)} files, folder={folder}", client_ip(request))

    fd, tmp_path = tempfile.mkstemp(suffix=".zip", dir=config.TMP_DIR)
    os.close(fd)
    with zipfile.ZipFile(tmp_path, "w", compression=zipfile.ZIP_STORED) as zf:
        for name, photo_id in files:
            zf.write(store.path(keys[photo_id]), f"{folder}/{name}")
    ascii_name = re.sub(r"[^A-Za-z0-9._-]", "_", folder) or "pat"
    resp = FileResponse(tmp_path, media_type="application/zip", background=BackgroundTask(os.unlink, tmp_path))
    resp.headers["Content-Disposition"] = (
        f'attachment; filename="{ascii_name}.zip"; filename*=UTF-8\'\'{quote(folder + ".zip")}')
    resp.headers["Cache-Control"] = "no-store"
    return resp


# ---------------- Security headers ----------------
class SecurityHeaders(BaseHTTPMiddleware):
    async def dispatch(self, request, call_next):
        resp = await call_next(request)
        h = resp.headers
        h["Content-Security-Policy"] = (
            "default-src 'self'; img-src 'self' blob: data:; style-src 'self'; script-src 'self'; "
            "connect-src 'self'; font-src 'self'; object-src 'none'; base-uri 'none'; "
            "form-action 'self'; frame-ancestors 'none'")
        h["X-Content-Type-Options"] = "nosniff"
        h["X-Frame-Options"] = "DENY"
        h["Referrer-Policy"] = "no-referrer"
        h["Permissions-Policy"] = "geolocation=(), microphone=(), camera=(), payment=()"
        h["Cross-Origin-Opener-Policy"] = "same-origin"
        if request.url.scheme == "https":
            h["Strict-Transport-Security"] = "max-age=31536000"
        return resp


routes = [
    Route("/", page_index),
    Route("/login", page_login),
    Route("/healthz", healthz),
    Route("/api/login", api_login, methods=["POST"]),
    Route("/api/logout", api_logout, methods=["POST"]),
    Route("/api/me", api_me),
    Route("/api/sites/{no}", api_site_get),
    Route("/api/sites/{no}", api_site_rename, methods=["PATCH"]),
    Route("/api/upload", api_upload, methods=["POST"]),
    Route("/api/photos/{id:int}/{kind:str}", api_photo_file),
    Route("/api/photos/{id:int}", api_photo_delete, methods=["DELETE"]),
    Route("/api/zip", api_zip),
    Route("/api/visits/{vid:int}/pat", api_pat_open, methods=["POST"]),
    Route("/api/pat/{pid:int}", api_pat_get),
    Route("/api/pat/{pid:int}/slots/{sid:int}", api_pat_slot, methods=["PUT"]),
    Route("/api/pat/{pid:int}/reported", api_pat_reported, methods=["POST"]),
    Route("/api/pat/{pid:int}/zip", api_pat_zip),
    Mount("/static", StaticFiles(directory=STATIC_DIR), name="static"),
]


@asynccontextmanager
async def lifespan(app):
    db.init()
    yield


app = Starlette(routes=routes, middleware=[Middleware(SecurityHeaders)], lifespan=lifespan)
