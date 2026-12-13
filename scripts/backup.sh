#!/usr/bin/env bash
# สำรองฐานข้อมูล + รูปทั้งหมด แล้วคัดลอกออกมาไว้ที่โฟลเดอร์ backups/ บนเครื่อง
# ใช้งาน:  ./scripts/backup.sh        (รันจากโฟลเดอร์โปรเจกต์)
# ตั้งเวลาทุกคืนตี 2:  crontab -e  แล้วใส่
#   0 2 * * * cd /home/USER/sitephoto && ./scripts/backup.sh >> backups/backup.log 2>&1
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p backups

FILE=$(docker compose exec -T app python -m app.cli backup --keep 3 | tail -n 1 | tr -d '\r')
docker compose cp "app:${FILE}" ./backups/
echo "$(date '+%F %T') สำรองแล้ว: backups/$(basename "$FILE")"

# เก็บไว้บนเครื่องนี้ 14 ไฟล์ล่าสุด
ls -1t backups/backup-*.tar.gz 2>/dev/null | tail -n +15 | xargs -r rm --
echo "อย่าลืมคัดลอกไฟล์สำรองไปเก็บที่อื่นด้วย (ไม่ใช่เครื่องเดียวกับ Server)"
