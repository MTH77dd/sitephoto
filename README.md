# ระบบจัดการและตรวจสอบรูปรายงานหน้างานติดตั้ง (เฟส 1–2)

- เฟส 1: อัปโหลดรูปหน้างานตามเลข Non-Mobile แยกตามประเภทการไปหน้างานและวันที่ ค้นหาด้วยเลขแล้วดาวน์โหลดเป็น ZIP (ไฟล์ต้นฉบับขนาดเดิม ตั้งชื่อโฟลเดอร์ได้) หรือบันทึกลงโฟลเดอร์ (Chrome/Edge บนคอม)
- เฟส 2: เตรียม PAT Document — ที่ครั้งที่ไป On Service 5G/4G จับคู่รูปของ Site (จากทุกครั้งที่ไป) กับ 36 ช่องของฟอร์ม AIS ตรวจว่าทุกช่องมีรูปหรือทำเครื่องหมาย "ไม่ใช้กับงานนี้" ดาวน์โหลดรูปตั้งชื่อตามช่อง (เช่น `9.3_Test_Ping_01.jpg`) และบันทึกสถานะ กำลังเตรียม / พร้อมกรอก / กรอก AIS แล้ว
  (ระบบไม่กรอก Web AIS ให้อัตโนมัติ ผู้ใช้ยังอัปโหลดเข้า Web AIS เอง)

## โครงสร้าง

```
sitephoto/
├── docker-compose.yml   ระบบ 2 ส่วน: app (เว็บ) + caddy (HTTPS)
├── Dockerfile           วิธีสร้างคอนเทนเนอร์ของเว็บ
├── Caddyfile            ตั้งค่า HTTPS / reverse proxy
├── .env.example         ตัวอย่างค่าตั้ง คัดลอกเป็น .env
├── requirements.txt     ไลบรารี Python
├── app/                 โค้ดฝั่งเซิร์ฟเวอร์
│   ├── main.py          API ทั้งหมด
│   ├── db.py            ฐานข้อมูล (SQLite)
│   ├── pat_form.py      รายการ 36 ช่องของฟอร์ม PAT Document
│   ├── security.py      รหัสผ่าน, session, CSRF, จำกัดการเดารหัส
│   ├── images.py        ตรวจไฟล์รูป + สร้างรูปย่อ
│   ├── storage.py       ที่เก็บไฟล์ (เปลี่ยนเป็น Object Storage ได้ภายหลัง)
│   └── cli.py           คำสั่งดูแลระบบ (สร้างผู้ใช้, สำรองข้อมูล, ดู log)
├── static/              หน้าเว็บ (HTML/CSS/JS)
├── scripts/backup.sh    สำรองข้อมูลออกมาไว้นอกคอนเทนเนอร์
└── tests/               ชุดทดสอบอัตโนมัติ (ข้อมูลจำลอง): bash tests/run_tests.sh
```

ข้อมูลทั้งหมด (ฐานข้อมูล + รูป) อยู่ใน Docker volume ชื่อ `appdata` ที่เดียว สำรองและย้ายเครื่องง่าย

---

## 1. รันบน VM (Debian 13) เพื่อทดสอบในวง Wi-Fi

ต้องติดตั้ง Docker ก่อน (ดูขั้นตอนที่คุยกันไว้)

```bash
# 1) คัดลอกโฟลเดอร์ sitephoto ไปไว้บน VM แล้วเข้าไปในโฟลเดอร์
cd ~/sitephoto

# 2) สร้างไฟล์ค่าตั้ง (ค่าเริ่มต้นเหมาะกับ VM อยู่แล้ว: SITE_ADDRESS=:80)
cp .env.example .env

# 3) สร้างและเปิดระบบ
docker compose up -d --build

# 4) สร้างผู้ดูแลระบบคนแรก (ระบบจะถามรหัสผ่าน อย่างน้อย 10 ตัวอักษร)
docker compose exec app python -m app.cli create-user --username admin --name "ชื่อผู้ดูแล" --role admin

# 5) สร้างบัญชีช่าง
docker compose exec app python -m app.cli create-user --username somchai --name "สมชาย" --role engineer
```

เปิดจากมือถือ (Wi-Fi วงเดียวกัน): `http://IP-ของ-VM`

> โหมดนี้เป็น http ธรรมดา ใช้กับ **ข้อมูลจำลองเท่านั้น** ห้ามใช้รูปลูกค้าจริงจนกว่าจะขึ้นแบบ HTTPS

คำสั่งที่ใช้บ่อย

```bash
docker compose ps                    # ดูสถานะ
docker compose logs -f app           # ดู log
docker compose down                  # ปิดระบบ (ข้อมูลยังอยู่)
docker compose up -d --build         # อัปเดตหลังแก้โค้ด
```

---

## 2. ขึ้น Cloud (เมื่อบริษัทอนุมัติเรื่องที่เก็บข้อมูลแล้ว)

### สิ่งที่ต้องมี
- Cloud Server (VPS) Debian 13 หรือ Ubuntu, 2 vCPU / 2 GB RAM ขึ้นไป, Region ใกล้ไทย
- **ชื่อโดเมน** ที่ตั้ง DNS (A record) ชี้มาที่ IP ของ Server เช่น `photos.example.com`
  ใบรับรอง HTTPS จะออกให้อัตโนมัติโดย Caddy (Let's Encrypt) ต้องมีโดเมนจึงจะออกใบรับรองได้

### ขั้นตอน
```bash
# บน Server ใหม่
sudo apt update && sudo apt full-upgrade -y
# ติดตั้ง Docker ตามขั้นตอนเดียวกับบน VM

# ไฟร์วอลล์: เปิดเฉพาะ SSH, HTTP, HTTPS
sudo apt install -y ufw
sudo ufw allow OpenSSH
sudo ufw allow 80,443/tcp
sudo ufw allow 443/udp
sudo ufw enable

# วางโปรเจกต์ แล้วตั้งค่า
cd ~/sitephoto
cp .env.example .env
nano .env        # แก้ SITE_ADDRESS=photos.example.com

docker compose up -d --build
docker compose exec app python -m app.cli create-user --username admin --name "ผู้ดูแล" --role admin
```

เปิด `https://photos.example.com` ได้เลย (ครั้งแรกอาจรอใบรับรอง 1-2 นาที)

> หมายเหตุ: พอร์ตที่ Docker เปิดจะข้ามกฎของ ufw ได้ ระบบนี้ตั้งใจเปิดเฉพาะ 80/443 ผ่าน Caddy
> ส่วนเว็บแอปและฐานข้อมูลไม่ได้เปิดพอร์ตออกนอกเครื่อง จึงไม่มีพอร์ตอื่นหลุดออกไป

### ความปลอดภัยของ Server (ทำครั้งเดียว)
- ใช้ SSH key แทนรหัสผ่าน แล้วปิดการล็อกอิน SSH ด้วยรหัสผ่าน (`PasswordAuthentication no` ใน `/etc/ssh/sshd_config`)
- เปิดอัปเดตความปลอดภัยอัตโนมัติ: `sudo apt install -y unattended-upgrades`
- ไม่ใช้บัญชี root ทำงานประจำวัน

---

## 3. สำรองข้อมูล

```bash
chmod +x scripts/backup.sh
./scripts/backup.sh          # ได้ไฟล์ backups/backup-YYYYMMDD-HHMMSS.tar.gz
```

ตั้งเวลาให้สำรองทุกคืน: `crontab -e` แล้วเพิ่ม

```
0 2 * * * cd /home/USER/sitephoto && ./scripts/backup.sh >> backups/backup.log 2>&1
```

**ต้องคัดลอกไฟล์สำรองไปเก็บที่อื่นด้วย** (ไม่ใช่เครื่องเดียวกับ Server) เช่น `scp` ลงเครื่องของบริษัท

กู้คืน: แตกไฟล์ `.tar.gz` จะได้ `app.db` และโฟลเดอร์ `photos/` แล้วคัดลอกกลับเข้า volume `appdata`

---

## 4. คำสั่งดูแลระบบ

```bash
docker compose exec app python -m app.cli list-users
docker compose exec app python -m app.cli set-password --username somchai    # รีเซ็ตรหัส + ออกจากระบบทุกเครื่อง
docker compose exec app python -m app.cli disable-user --username somchai    # ปิดบัญชีคนที่ลาออก
docker compose exec app python -m app.cli audit --limit 50                   # ดูว่าใครทำอะไร เมื่อไร
```

ไม่มีหน้าเว็บสำหรับสร้างผู้ใช้ (ตั้งใจ เพื่อลดช่องทางโจมตี)

---

## 5. มาตรการความปลอดภัยที่มีในระบบ

| เรื่อง | ทำอย่างไร |
|---|---|
| เข้ารหัสการส่งข้อมูล | HTTPS อัตโนมัติด้วย Caddy + HSTS |
| รหัสผ่าน | เก็บแบบ hash (scrypt + salt) ไม่เก็บรหัสจริง ขั้นต่ำ 10 ตัวอักษร |
| Session | cookie แบบ HttpOnly, SameSite, Secure (เมื่อ https) เก็บเฉพาะ hash ของ token ในฐานข้อมูล หมดอายุ 12 ชม. |
| CSRF | ทุกคำสั่งที่แก้ไขข้อมูลต้องมี token ประจำ session |
| เดารหัสผ่าน | ผิด 5 ครั้งต่อชื่อผู้ใช้ใน 15 นาที → พัก, ต่อ IP 30 ครั้ง (ไม่ล็อกทั้งออฟฟิศเพราะคนเดียวพิมพ์ผิด) |
| สิทธิ์ | ต้องล็อกอินทุกคำขอ ลบรูปได้เฉพาะ Admin |
| ไฟล์อัปโหลด | ตรวจชนิดจากเนื้อไฟล์จริง (ไม่เชื่อนามสกุล) รับเฉพาะ JPEG/PNG/WEBP/HEIC จำกัดขนาด กันไฟล์รูประเบิด |
| ที่เก็บไฟล์ | ตั้งชื่อไฟล์สุ่ม ไม่มีเลข Site หรือชื่อลูกค้า ไม่มีลิงก์สาธารณะ ดูรูปต้องผ่านการตรวจสิทธิ์ |
| ไฟล์ต้นฉบับ | เก็บไม่แตะต้อง (ขนาดเดิมทุกไบต์) รูปย่อสร้างแยกและไม่มี EXIF/GPS |
| เลขซ้ำ | UNIQUE ที่ฐานข้อมูล ทดสอบ 8 คนสร้างพร้อมกัน ได้ Site เดียว |
| หน้าเว็บ | Content-Security-Policy เข้มงวด ไม่โหลดสคริปต์/ฟอนต์จากเว็บอื่น กันการฝังในเว็บอื่น |
| คอนเทนเนอร์ | รันด้วยผู้ใช้ธรรมดา ระบบไฟล์อ่านอย่างเดียว ตัดสิทธิ์พิเศษทั้งหมด ฐานข้อมูลไม่เปิดพอร์ต |
| ตรวจย้อนหลัง | Audit log: ล็อกอิน, สร้าง Site, อัปโหลด, ดูต้นฉบับ, ดาวน์โหลด ZIP, ลบ |

### สิ่งที่ยังไม่มี (ต้องทำต่อหรือให้บริษัทตัดสินใจ)
- นโยบายลบข้อมูลอัตโนมัติเมื่อพ้นระยะเวลา (รอบริษัทกำหนดระยะเวลา)
- เข้ารหัสดิสก์ของ Server (ขึ้นกับผู้ให้บริการ Cloud)
- รูปย่อของไฟล์ HEIC (ต้องติดตั้ง `pillow-heif` เพิ่ม ตอนนี้เก็บต้นฉบับได้แต่ไม่มีรูปย่อ)
- ไฟล์ HEIC ตรวจได้แค่ส่วนหัวไฟล์ ไม่ได้เปิดรูปเพื่อตรวจทั้งไฟล์

---

## 6. ข้อมูลเชิงเทคนิค (สำหรับบทที่ 3)

- ภาษา/เฟรมเวิร์ก: Python 3.13, Starlette (ASGI) + Uvicorn
- ฐานข้อมูล: SQLite โหมด WAL (เหมาะกับผู้ใช้หลักสิบ สำรองง่าย ย้ายไป PostgreSQL ได้ภายหลัง)
- Reverse proxy / HTTPS: Caddy 2
- รูปภาพ: Pillow (ตรวจไฟล์, หมุนตาม EXIF, สร้างรูปย่อ 480 px)
- การอัปโหลด: ทีละ 1 รูปต่อคำขอ มีแถบความคืบหน้า ลองใหม่อัตโนมัติ 2 ครั้งเมื่อเน็ตหลุด
- ZIP: ไม่บีบอัดซ้ำ (STORED) ชื่อไฟล์ `เลข_ประเภท_วันที่_ลำดับ.นามสกุล`
- PAT Document: ตาราง `form_slots` (36 ช่อง), `pat_docs` (1 ต่อครั้งที่ไป On Service), `pat_items` (รูปในแต่ละช่อง เรียงลำดับได้ รูปเดียวใส่ได้หลายช่อง), `pat_na` (ช่องที่ไม่ใช้) — ลบรูปแล้วหลุดจากช่องอัตโนมัติ (FK CASCADE); รูปที่ใส่ต้องเป็นของ Site เดียวกันเท่านั้น; ทุกการแก้ไขบันทึก audit log (pat_create, pat_slot, pat_reported, pat_zip)
- ทดสอบ: `tests/test_api.py` 38 กรณี (สิทธิ์, CSRF, รูปข้าม Site, ชื่อไฟล์, สถานะ, ลบรูป) + `tests/test_ui.py` (จอคอม/มือถือ)
