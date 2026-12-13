const f = document.getElementById('f'), e = document.getElementById('e'), go = document.getElementById('go');
f.addEventListener('submit', async ev => {
  ev.preventDefault();
  e.hidden = true; go.disabled = true;
  try {
    const r = await fetch('/api/login', {
      method: 'POST', headers: {'Content-Type': 'application/json'}, credentials: 'same-origin',
      body: JSON.stringify({username: document.getElementById('u').value.trim(), password: document.getElementById('p').value})
    });
    if (r.ok) { location.replace('/'); return; }
    const j = await r.json().catch(() => ({}));
    e.textContent = j.error || 'เข้าสู่ระบบไม่สำเร็จ'; e.hidden = false;
  } catch (_) {
    e.textContent = 'เชื่อมต่อเซิร์ฟเวอร์ไม่ได้ ตรวจอินเทอร์เน็ตแล้วลองอีกครั้ง'; e.hidden = false;
  } finally { go.disabled = false; document.getElementById('p').value = ''; }
});
