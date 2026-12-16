"""ชุดทดสอบ API เฟส 1 (พื้นฐาน) + เฟส 2 (PAT Document)  —  python3 test_pat.py BASE PICS_DIR"""
import io, json, sys, zipfile, urllib.request, urllib.error, http.cookiejar, uuid, datetime
BASE, PICS = sys.argv[1], sys.argv[2]
ok = fail = 0
def check(name, cond, extra=""):
    global ok, fail
    if cond: ok += 1; print("PASS", name)
    else: fail += 1; print("FAIL", name, extra)

class C:
    def __init__(s):
        s.cj = http.cookiejar.CookieJar(); s.op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(s.cj)); s.csrf = ""
    def req(s, method, path, body=None, ctype=None, csrf=True, raw=False):
        h = {}
        if body is not None and ctype is None: body = json.dumps(body).encode(); h["Content-Type"] = "application/json"
        elif ctype: h["Content-Type"] = ctype
        if csrf and s.csrf: h["X-CSRF-Token"] = s.csrf
        r = urllib.request.Request(BASE + path, data=body, method=method, headers=h)
        try: resp = s.op.open(r); code, data, hd = resp.status, resp.read(), resp.headers
        except urllib.error.HTTPError as e: code, data, hd = e.code, e.read(), e.headers
        if raw: return code, data, hd
        try: return code, json.loads(data)
        except Exception: return code, data
    def login(s, u, p):
        c, j = s.req("POST", "/api/login", {"username": u, "password": p}, csrf=False)
        s.csrf = s.req("GET", "/api/me")[1].get("csrf", "") if c == 200 else ""; return c
    def upload(s, no, type_id, d, fname, name=""):
        b = uuid.uuid4().hex; parts = []
        for k, v in (("non_mobile_no", no), ("site_name", name), ("type_id", str(type_id)), ("visit_date", d)):
            parts.append(f'--{b}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode())
        parts.append(f'--{b}\r\nContent-Disposition: form-data; name="file"; filename="{fname}"\r\nContent-Type: image/jpeg\r\n\r\n'.encode()
                     + open(f"{PICS}/{fname}", "rb").read() + b"\r\n")
        parts.append(f"--{b}--\r\n".encode())
        return s.req("POST", "/api/upload", b"".join(parts), ctype=f"multipart/form-data; boundary={b}")

a = C(); e = C()
check("login admin", a.login("admin1", "AdminPass123!") == 200)
check("login eng", e.login("eng1", "EngPass12345") == 200)
me = e.req("GET", "/api/me")[1]
types = {t["code"]: t["id"] for t in me["visit_types"]}
check("me.pat_types", me.get("pat_types") == ["ONSVC5G", "ONSVC4G"], me.get("pat_types"))
check("4 active types, no BASESTATION", set(types) == {"SURVEY", "ONSVC5G", "ONSVC4G", "FIBER"}, types)
today = datetime.date.today()
d1, d2 = (today - datetime.timedelta(days=5)).isoformat(), today.isoformat()
SA, SB = "9020000101", "9020000202"
up = {}
for f, t, d in (("p1.jpg", "SURVEY", d1), ("p2.jpg", "SURVEY", d1), ("p3.jpg", "ONSVC5G", d2), ("p4.jpg", "ONSVC5G", d2), ("p5.jpg", "ONSVC5G", d2)):
    c, j = e.upload(SA, types[t], d, f, "ร้านทดสอบ A"); up[f] = j.get("photo_id") if c == 200 else None
check("upload 5 photos site A", all(up.values()), up)
c, j = e.upload(SB, types["ONSVC4G"], d2, "p6.jpg", "ทดสอบ B"); pB = j.get("photo_id")
check("upload site B", c == 200)
check("upload without csrf rejected", C.req(e, "POST", "/api/upload", b"x", ctype="multipart/form-data; boundary=z", csrf=False)[0] == 403)

site = e.req("GET", f"/api/sites/{SA}")[1]
vis = {v["type_code"]: v for v in site["visits"]}
vsv, von = vis["SURVEY"]["id"], vis["ONSVC5G"]["id"]
check("site payload has pat=None before create", vis["ONSVC5G"]["pat"] is None)

# --- PAT create
check("PAT on SURVEY -> 404", e.req("POST", f"/api/visits/{vsv}/pat")[0] == 404)
check("PAT create without csrf -> 403", e.req("POST", f"/api/visits/{von}/pat", csrf=False)[0] == 403)
c, P = e.req("POST", f"/api/visits/{von}/pat")
check("PAT create", c == 200 and P["status"] == "draft" and P["summary"]["total"] == 36, (c, P if c != 200 else P["summary"]))
pid = P["id"]
c, P2 = a.req("POST", f"/api/visits/{von}/pat")
check("PAT open twice -> same id", P2["id"] == pid)
slots = {s["code"]: s["id"] for s in P["slots"]}
check("36 slots incl 9.3/9.4", len(slots) == 36 and "9.3" in slots and "11.3" in slots)
check("no BASESTATION slot leak / sections ordered", [s["code"] for s in P["slots"]][:2] == ["1", "1.4"])

# --- slot assignment
c, S = e.req("PUT", f"/api/pat/{pid}/slots/{slots['1']}", {"photo_ids": [up["p3.jpg"]]})
check("set slot 1", c == 200 and S["summary"]["filled"] == 1)
c, S = e.req("PUT", f"/api/pat/{pid}/slots/{slots['9.3']}", {"photo_ids": [up["p4.jpg"], up["p5.jpg"]]})
s93 = [s for s in S["slots"] if s["code"] == "9.3"][0]
check("9.3 multiple photos named _01/_02", [p["file"] for p in s93["photos"]] == ["9.3_Test_Ping_01.jpg", "9.3_Test_Ping_02.jpg"], [p["file"] for p in s93["photos"]])
c, S = e.req("PUT", f"/api/pat/{pid}/slots/{slots['9.3']}", {"photo_ids": [up["p5.jpg"], up["p4.jpg"]]})
s93 = [s for s in S["slots"] if s["code"] == "9.3"][0]
check("reorder 9.3", [p["id"] for p in s93["photos"]] == [up["p5.jpg"], up["p4.jpg"]])
c, S = e.req("PUT", f"/api/pat/{pid}/slots/{slots['2.1']}", {"photo_ids": [up["p1.jpg"]]})
check("photo from another visit of same site ok", c == 200)
check("same photo in 2 slots ok", e.req("PUT", f"/api/pat/{pid}/slots/{slots['11.3']}", {"photo_ids": [up["p3.jpg"]]})[0] == 200)
check("cross-site photo rejected", e.req("PUT", f"/api/pat/{pid}/slots/{slots['1.4']}", {"photo_ids": [pB]})[0] == 400)
check("duplicate ids rejected", e.req("PUT", f"/api/pat/{pid}/slots/{slots['1.4']}", {"photo_ids": [up["p1.jpg"], up["p1.jpg"]]})[0] == 400)
check("na + photos rejected", e.req("PUT", f"/api/pat/{pid}/slots/{slots['1.4']}", {"photo_ids": [up["p1.jpg"]], "na": True})[0] == 400)
check("unknown slot 404", e.req("PUT", f"/api/pat/{pid}/slots/99999", {"photo_ids": []})[0] == 404)
check("bad json 400", e.req("PUT", f"/api/pat/{pid}/slots/{slots['1.4']}", b"{x", ctype="application/json")[0] == 400)
check("slot put without csrf 403", e.req("PUT", f"/api/pat/{pid}/slots/{slots['1.4']}", {"photo_ids": []}, csrf=False)[0] == 403)
check("anon get 401", C().req("GET", f"/api/pat/{pid}")[0] == 401)

# --- NA & ready status
filled = {"1", "2.1", "9.3", "11.3"}
for code, sid in slots.items():
    if code not in filled:
        c, S = e.req("PUT", f"/api/pat/{pid}/slots/{sid}", {"photo_ids": [], "na": True})
check("all filled or NA -> ready", S["status"] == "ready" and S["summary"]["missing"] == [] and S["summary"]["na"] == 32, S["summary"])
c, S = e.req("PUT", f"/api/pat/{pid}/slots/{slots['1.4']}", {"photo_ids": [], "na": False})
check("un-NA -> draft missing 1.4", S["status"] == "draft" and S["summary"]["missing"] == ["1.4"])
site = e.req("GET", f"/api/sites/{SA}")[1]
ps = [v for v in site["visits"] if v["id"] == von][0]["pat"]
check("site payload pat summary", ps and ps["status"] == "draft" and ps["missing"] == 1, ps)

# --- reported
c, S = e.req("POST", f"/api/pat/{pid}/reported", {"reported": True})
check("mark reported", c == 200 and S["status"] == "reported" and S["reported_by"])
c, S = e.req("POST", f"/api/pat/{pid}/reported", {"reported": False})
check("unmark reported", S["status"] == "draft")

# --- zip
c, data, hd = e.req("GET", f"/api/pat/{pid}/zip", raw=True)
names = zipfile.ZipFile(io.BytesIO(data)).namelist() if c == 200 else []
check("pat zip default folder & names", c == 200 and names[0].startswith(f"{SA} ร้านทดสอบ A PAT/1_Site_Photo") and len(names) == 5, names)
orig = e.req("GET", f"/api/photos/{up['p5.jpg']}/original", raw=True)[1]
zf = zipfile.ZipFile(io.BytesIO(data))
check("zip file identical to original", zf.read(f"{SA} ร้านทดสอบ A PAT/9.3_Test_Ping_01.jpg") == orig)
c, data, hd = e.req("GET", f"/api/pat/{pid}/zip?folder=" + urllib.request.quote("../../etc งานA"), raw=True)
n2 = zipfile.ZipFile(io.BytesIO(data)).namelist()
check("zip folder sanitized", all(not n.startswith(("/", "..")) and "/../" not in n for n in n2), n2[:2])

# --- NA default copied to next PAT
c, j = e.upload(SB, types["ONSVC4G"], d2, "p1.jpg")
vB = [v for v in e.req("GET", f"/api/sites/{SB}")[1]["visits"] if v["type_code"] == "ONSVC4G"][0]["id"]
c, PB = e.req("POST", f"/api/visits/{vB}/pat")
check("new PAT copies NA from latest", PB["summary"]["na"] == 31, PB["summary"])

# --- delete photo cascades out of slot
check("engineer cannot delete photo", e.req("DELETE", f"/api/photos/{up['p4.jpg']}")[0] == 403)
c, _ = a.req("DELETE", f"/api/photos/{up['p4.jpg']}")
S = e.req("GET", f"/api/pat/{pid}")[1]
s93 = [s for s in S["slots"] if s["code"] == "9.3"][0]
check("delete photo removes from slot", c == 200 and [p["id"] for p in s93["photos"]] == [up["p5.jpg"]] and s93["photos"][0]["file"] == "9.3_Test_Ping.jpg", (c, s93))
check("security headers", "script-src 'self'" in e.req("GET", "/", raw=True)[2].get("Content-Security-Policy", ""))
print(f"\n{ok} passed, {fail} failed"); sys.exit(1 if fail else 0)
