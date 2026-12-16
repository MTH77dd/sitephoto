#!/bin/bash
# ชุดทดสอบอัตโนมัติ (ใช้ข้อมูลจำลองเท่านั้น): สร้างฐานข้อมูลชั่วคราว -> เปิดเซิร์ฟเวอร์ -> ทดสอบ API -> ทดสอบหน้าเว็บ
# วิธีใช้ (บนเครื่องพัฒนา ไม่ใช่ใน Docker):  bash tests/run_tests.sh      ต้องมี python3 + requirements.txt
# ถ้าติดตั้ง playwright ไว้ (pip install playwright && playwright install chromium) จะทดสอบหน้าเว็บด้วย
set -e
ROOT=$(cd "$(dirname "$0")/.." && pwd); T=$(mktemp -d); PORT=8769
trap 'kill $SRV 2>/dev/null; rm -rf "$T"' EXIT
mkdir -p "$T/data" "$T/pics"; cd "$ROOT"; export DATA_DIR="$T/data"
python3 - "$T/pics" <<'PY'
import sys; from PIL import Image
for i, c in enumerate([(60,110,122),(91,127,90),(122,106,79),(150,60,60),(40,80,160),(160,120,40)], 1):
    Image.new('RGB', (1600, 1200), c).save(f"{sys.argv[1]}/p{i}.jpg", quality=90)
PY
python3 -m app.cli create-user --username eng1 --name "ช่างทดสอบ" --role engineer --password 'EngPass12345' >/dev/null
python3 -m app.cli create-user --username admin1 --name "แอดมิน" --role admin --password 'AdminPass123!' >/dev/null
python3 -m uvicorn app.main:app --host 127.0.0.1 --port $PORT > "$T/server.log" 2>&1 & SRV=$!
for i in $(seq 1 40); do curl -s -o /dev/null http://127.0.0.1:$PORT/healthz && break; sleep 0.3; done
python3 tests/test_api.py http://127.0.0.1:$PORT "$T/pics"
if python3 -c "import playwright" 2>/dev/null; then python3 tests/test_ui.py "$T"; else echo "(ข้ามการทดสอบหน้าเว็บ: ไม่ได้ติดตั้ง playwright)"; fi
