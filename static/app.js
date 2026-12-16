'use strict';
const $ = s => document.querySelector(s);
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const norm = v => v.replace(/\D/g, '');
const clean = s => [...s].filter(c => !'\\/:*?"<>|'.includes(c) && c >= ' ').join('').replace(/\s+/g, ' ').trim().replace(/^\.+|\.+$/g, '').slice(0, 80);
const fmt = b => b >= 1048576 ? (b / 1048576).toFixed(1) + ' MB' : Math.max(1, Math.round(b / 1024)) + ' KB';
const fdate = d => new Date(d + 'T00:00:00').toLocaleDateString('th-TH', {day: 'numeric', month: 'short', year: 'numeric'});
const sleep = ms => new Promise(r => setTimeout(r, ms));
const wideMQ = window.matchMedia('(min-width: 1024px)');   // คอมพิวเตอร์: แสดงอัปโหลดและรูปของ Site พร้อมกัน
const isWide = () => wideMQ.matches;

let ME = null;                       // ข้อมูลผู้ใช้ + csrf + ค่าตั้ง
let siteNo = '', site = null, lookup = 'idle';   // idle | loading | found | missing | error
let picks = [], uid = 0, busy = false, sel = new Set(), tab = 'up', foldTouched = false, lookupSeq = 0;
let nameFromSite = false;            // ชื่อในช่องมาจาก Site ที่ค้นเจอ (ไม่ใช่ผู้ใช้พิมพ์เอง)
let savingDir = false;               // กำลังบันทึกลงโฟลเดอร์อยู่
let pat = null;                      // PAT Document ที่เปิดอยู่ (null = ไม่ได้เปิด)

// ---------- เรียก API ----------
async function api(path, opts = {}) {
  const headers = {...(opts.headers || {})};
  if (opts.method && opts.method !== 'GET') headers['X-CSRF-Token'] = ME?.csrf || '';
  const r = await fetch(path, {...opts, headers, credentials: 'same-origin'});
  if (r.status === 401) { location.replace('/login'); throw new Error('auth'); }
  return r;
}

// ---------- สถานะของเลข ----------
const nmLen = () => ME?.non_mobile_length || 0;
const noOk = n => n && (nmLen() === 0 ? n.length <= 20 : n.length === nmLen());

async function doLookup() {
  const n = norm($('#num').value);
  const seq = ++lookupSeq;
  siteNo = n; site = null; sel.clear(); foldTouched = false;
  if (!noOk(n)) { lookup = 'idle'; return renderAll(); }
  lookup = 'loading'; renderAll();
  try {
    const r = await api('/api/sites/' + encodeURIComponent(n));
    if (seq !== lookupSeq) return;
    if (r.status === 404) { lookup = 'missing'; site = null; }
    else if (r.ok) { lookup = 'found'; site = await r.json(); }
    else { lookup = 'error'; }
  } catch (_) { if (seq === lookupSeq) lookup = 'error'; }
  if (seq !== lookupSeq) return;
  // เติมชื่อเมื่อพบ Site เท่านั้น ถ้าเป็นเลขใหม่ ไม่ลบชื่อที่ผู้ใช้กำลังพิมพ์
  if (site) { $('#sname').value = site.name; nameFromSite = true; }
  renderAll();
}
async function refreshSite() {
  if (!noOk(siteNo)) return;
  const r = await api('/api/sites/' + encodeURIComponent(siteNo));
  if (r.ok) { site = await r.json(); lookup = 'found'; }
  renderAll();
}

const photoCount = s => s.visits.reduce((a, v) => a + v.photos.length, 0);

function renderStatus() {
  const n = norm($('#num').value), el = $('#status');
  let c = '', h = '';
  if (!$('#num').value) h = 'พิมพ์เลข Non-Mobile ระบบจะหา Site ให้ทันที';
  else if (!noOk(n)) { c = 'bd'; h = nmLen() ? `เลขต้องมี ${nmLen()} หลัก ตอนนี้มี ${n.length} หลัก` : 'เลขไม่ถูกต้อง'; }
  else if (lookup === 'loading' || lookup === 'idle') h = 'กำลังค้นหา…';
  else if (lookup === 'error') { c = 'bd'; h = 'ค้นหาไม่สำเร็จ ตรวจอินเทอร์เน็ตแล้วลองพิมพ์ใหม่'; }
  else if (site) {
    c = 'ok';
    h = `<span>พบ Site นี้แล้ว${site.name ? ` ชื่อ <b>${esc(site.name)}</b>` : ''} มี ${photoCount(site)} รูปจาก ${site.visits.length} ครั้งที่ไป</span>${isWide() ? '' : '<button class="lnk" id="see">ดูรูปของ Site</button>'}`;
  } else { c = 'nw'; h = 'ยังไม่มี Site นี้ อัปโหลดรูปแรกเพื่อสร้าง Site ใหม่'; }
  el.className = c; el.innerHTML = h;
  const b = $('#see'); if (b) b.onclick = showPhotos;
  $('#savename').hidden = !(site && $('#sname').value.trim() !== (site.name || ''));
}

// ---------- อัปโหลด ----------
function renderUpload() {
  const n = norm($('#num').value), ok = noOk(n) && (lookup === 'found' || lookup === 'missing');
  $('#files').innerHTML = picks.map(p => `
    <li class="${p.state === 'ok' ? 'ok' : p.state === 'err' ? 'err' : ''}">
      <div class="pv" data-pv="${p.id}">${p.url ? `<img src="${p.url}" alt="" loading="lazy" decoding="async">` : esc(p.ext)}</div>
      <div><b>${esc(p.file.name)}</b><span>${esc(p.info || fmt(p.file.size))}</span></div>
      <button class="x" data-r="${p.id}" aria-label="เอารูปนี้ออก" ${busy ? 'disabled' : ''}>&times;</button>
    </li>`).join('');
  picks.filter(p => p.state === 'up').forEach(setProgress);   // CSP ไม่อนุญาต style ใน HTML จึงตั้งผ่าน JS
  // ตัวอย่างรูปที่เบราว์เซอร์แสดงไม่ได้ (เช่น HEIC) ให้แสดงนามสกุลแทน
  $('#files').querySelectorAll('[data-pv] img').forEach(img => img.addEventListener('error', () => {
    const p = picks.find(x => x.id === +img.parentElement.dataset.pv); if (p) { p.url = ''; img.replaceWith(p.ext); }
  }, {once: true}));
  const waiting = picks.filter(p => p.state !== 'ok').length;
  const total = picks.reduce((a, p) => a + p.file.size, 0);
  $('#listhead').hidden = !picks.length;
  $('#listcount').textContent = `${picks.length} รูป รวม ${fmt(total)}`;
  $('#clearpicks').disabled = busy;
  $('#go').textContent = busy ? 'กำลังอัปโหลด…' : waiting ? `อัปโหลด ${waiting} รูป` : 'อัปโหลด';
  $('#go').disabled = !ok || !waiting || busy;
  $('#upnote').textContent = !noOk(n) ? 'กรอกเลข Non-Mobile ด้านบนก่อน'
    : site ? 'เลขนี้มี Site อยู่แล้ว รูปจะเข้า Site เดิม ไม่สร้างซ้ำ'
    : 'เลขนี้ยังไม่มี Site ระบบจะสร้างให้เมื่ออัปโหลด' + ($('#sname').value.trim() ? '' : ' ใส่ชื่อ Site ด้วยจะแยกงานได้ง่ายขึ้น');
}
// อัปเดตแถบความคืบหน้าโดยไม่วาดรายการใหม่ทั้งหมด
function setProgress(p) {
  const li = $(`#files [data-r="${p.id}"]`)?.closest('li'); if (!li) return;
  let bar = li.querySelector('.prog'); if (!bar) { bar = document.createElement('i'); bar.className = 'prog'; li.appendChild(bar); }
  bar.style.width = p.pct + '%';
}

function uploadOne(p, fields) {
  return new Promise(resolve => {
    const fd = new FormData();
    for (const [k, v] of Object.entries(fields)) fd.append(k, v);
    fd.append('file', p.file, p.file.name);
    const x = new XMLHttpRequest();
    x.open('POST', '/api/upload');
    x.setRequestHeader('X-CSRF-Token', ME.csrf);
    x.upload.onprogress = e => { if (e.lengthComputable) { p.pct = Math.round(e.loaded / e.total * 100); setProgress(p); } };
    x.onload = () => { let j = {}; try { j = JSON.parse(x.responseText); } catch (_) {} resolve({status: x.status, body: j}); };
    x.onerror = () => resolve({status: 0, body: {}});
    x.ontimeout = () => resolve({status: 0, body: {}});
    x.timeout = 10 * 60 * 1000;
    x.send(fd);
  });
}

async function startUpload() {
  const n = norm($('#num').value);
  if (!noOk(n) || busy) return;
  busy = true; $('#done').hidden = true; renderUpload();
  const fields = {non_mobile_no: n, site_name: $('#sname').value.trim(), type_id: $('#vtype').value, visit_date: $('#vdate').value || ME.today};
  let okCount = 0, failCount = 0, dupCount = 0, created = false;
  for (const p of picks) {
    if (p.state === 'ok') continue;
    if (p.file.size > ME.max_upload_mb * 1048576) { p.state = 'err'; p.info = `ไฟล์ใหญ่เกิน ${ME.max_upload_mb} MB`; failCount++; renderUpload(); continue; }
    let res = null;
    for (let attempt = 1; attempt <= 3; attempt++) {           // ลองใหม่เมื่อเน็ตหลุดหรือเซิร์ฟเวอร์ขัดข้อง
      p.state = 'up'; p.pct = 0; p.info = attempt > 1 ? `กำลังลองใหม่ครั้งที่ ${attempt - 1}…` : 'กำลังอัปโหลด…'; renderUpload();
      res = await uploadOne(p, fields);
      if (res.status === 401) { location.replace('/login'); return; }
      if (res.status !== 0 && res.status < 500) break;
      await sleep(1500 * attempt);
    }
    if (res.status === 200) {
      p.state = 'ok'; okCount++; created = created || res.body.site_created;
      if (res.body.duplicate) dupCount++;
      p.info = `อัปโหลดแล้ว ${fmt(res.body.size)}${res.body.duplicate ? ' (รูปนี้มีใน Site แล้ว)' : ''}`;
    } else {
      p.state = 'err'; failCount++;
      p.info = res.body.error || (res.status === 0 ? 'เชื่อมต่อไม่ได้ กดอัปโหลดอีกครั้งเพื่อส่งเฉพาะรูปที่ไม่สำเร็จ' : 'อัปโหลดไม่สำเร็จ');
    }
    renderUpload();
  }
  busy = false;
  picks = picks.filter(p => p.state !== 'ok');
  const d = $('#done');
  d.className = failCount ? 'msg bad' : 'msg';
  d.innerHTML = `${created ? 'สร้าง Site ใหม่และ' : ''}อัปโหลดสำเร็จ ${okCount} รูป${failCount ? ` ไม่สำเร็จ ${failCount} รูป (ยังอยู่ในรายการ)` : ''}${dupCount ? ` มีรูปซ้ำกับที่เคยอัป ${dupCount} รูป` : ''} <button class="lnk" id="see2">ดูรูปของ Site</button>`;
  d.hidden = false;
  $('#see2').onclick = showPhotos;
  await refreshSite();
}

// ---------- ดูรูปของ Site ----------
function renderView() {
  const box = $('#vbody');
  if (!site) { box.innerHTML = `<div class="empty"><p>${noOk(norm($('#num').value)) ? 'ยังไม่มีรูปของเลขนี้' : 'พิมพ์เลข Non-Mobile ด้านบนเพื่อดูรูป'}</p></div>`; return; }
  if (!site.visits.length) { box.innerHTML = '<div class="empty"><p>Site นี้ยังไม่มีรูป</p></div>'; return; }
  box.innerHTML = site.visits.map(v => {
    const all = v.photos.length && v.photos.every(p => sel.has(p.id));
    return `<section class="visit"><div class="vh"><h3>${esc(v.type_name)}</h3><span>${fdate(v.visit_date)} มี ${v.photos.length} รูป</span>
      <button class="lnk" data-v="${v.id}">${all ? 'ยกเลิกทั้งครั้งนี้' : 'เลือกทั้งครั้งนี้'}</button></div>
      ${isPatVisit(v) ? `<div class="patrow">${v.pat ? `<span class="chip ${v.pat.status}">${esc(chipText(v.pat))}</span>` : '<span class="patnote">ใช้รูปชุดนี้กรอก Task PAT Document</span>'}
        <button class="btn small" data-pat="${v.id}">${v.pat ? 'เปิด PAT Document' : 'เตรียม PAT Document'}</button></div>` : ''}
      <div class="grid">${v.photos.map((p, i) => `<div class="cell">
        <button class="ph" data-p="${p.id}" aria-pressed="${sel.has(p.id)}" aria-label="รูปที่ ${i + 1} ของ ${esc(v.type_name)}" title="${esc(p.original_name)} · ${fmt(p.size_bytes)} · อัปโดย ${esc(p.uploaded_by)}">
          ${p.has_thumb ? `<img src="/api/photos/${p.id}/thumb" alt="" loading="lazy">` : esc(p.ext.toUpperCase())}<span class="ck"></span></button>
        <a class="open" href="/api/photos/${p.id}/original" target="_blank" rel="noopener">เปิด</a></div>`).join('')}</div></section>`;
  }).join('');
}

function renderBar() {
  const on = !pat && (isWide() || tab === 'view') && sel.size > 0;
  $('#bar').hidden = !on; $('#main').classList.toggle('withbar', on);
  if (!foldTouched) $('#fold').value = site ? clean(site.non_mobile_no + (site.name ? ' ' + site.name : '')) : '';
  $('#selc').textContent = `เลือกแล้ว ${sel.size} รูป`;
  $('#del').hidden = ME?.user.role !== 'admin';
  $('#savedir').disabled = $('#zip').disabled = savingDir;
}
function renderAll() { renderStatus(); renderUpload(); renderView(); renderBar(); }

function setTab(t) {
  tab = t;
  for (const k of ['up', 'view']) {
    $('#t-' + k).setAttribute('aria-selected', k === t);
    $('#p-' + k).hidden = isWide() ? false : k !== t;      // จอกว้างแสดงทั้งสองส่วนเสมอ
  }
  renderBar();
}
function showPhotos() {
  if (isWide()) $('#colr').scrollIntoView({behavior: 'smooth', block: 'start'});
  else { setTab('view'); window.scrollTo({top: 0}); }
}
wideMQ.addEventListener('change', () => { setTab(tab); renderStatus(); });

// ---------- เหตุการณ์ ----------
let timer = 0;
$('#num').addEventListener('input', () => {
  clearTimeout(timer); timer = setTimeout(doLookup, 300);
  if (nameFromSite) { $('#sname').value = ''; nameFromSite = false; }   // เปลี่ยนเลข = ล้างชื่อของ Site เดิม
  site = null; lookup = 'idle'; renderAll();
});
$('#num').addEventListener('keydown', e => {             // กด Enter เพื่อค้นหาทันที
  if (e.key === 'Enter') { e.preventDefault(); clearTimeout(timer); doLookup(); }
});
$('#sname').addEventListener('input', () => { if (!site) nameFromSite = false; renderStatus(); renderUpload(); });
$('#savename').addEventListener('click', async () => {
  const r = await api('/api/sites/' + encodeURIComponent(siteNo), {method: 'PATCH', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({name: $('#sname').value})});
  const j = await r.json().catch(() => ({}));
  if (r.ok) { site.name = j.name; $('#sname').value = j.name; foldTouched = false; renderAll(); }
  else alert(j.error || 'บันทึกชื่อไม่สำเร็จ');
});
$('#t-up').onclick = () => setTab('up');
$('#t-view').onclick = () => setTab('view');
// ---------- เพิ่มรูปเข้ารายการ (เลือกรูป / เลือกโฟลเดอร์ / ลากวาง) ----------
const IMG_EXT = /\.(jpe?g|png|webp|heic|heif)$/i;
const isImage = f => !f.name.startsWith('.') && (IMG_EXT.test(f.name) || f.type.startsWith('image/'));
const sig = f => `${f.name}|${f.size}|${f.lastModified}`;

function addFiles(files, folderName) {
  const have = new Set(picks.map(p => sig(p.file)));
  let added = 0, skipped = 0, dup = 0;
  const list = [...files].sort((a, b) =>
    (a.webkitRelativePath || a.name).localeCompare(b.webkitRelativePath || b.name, 'th', {numeric: true}));
  for (const f of list) {
    if (!isImage(f)) { skipped++; continue; }          // ข้ามไฟล์ที่ไม่ใช่รูป เช่น desktop.ini
    if (have.has(sig(f))) { dup++; continue; }          // เลือกไฟล์เดิมซ้ำ ไม่เพิ่มอีก
    have.add(sig(f));
    const ext = (f.name.split('.').pop() || '').toUpperCase().slice(0, 4);
    picks.push({id: ++uid, file: f, url: URL.createObjectURL(f), ext, state: 'wait', pct: 0, info: ''});
    added++;
  }
  let msg = '';
  if (folderName) {
    msg = `เพิ่ม ${added} รูปจากโฟลเดอร์ "${folderName}"`;
    // ช่วยกรอกเลขและชื่อ Site จากชื่อโฟลเดอร์ เฉพาะเมื่อช่องยังว่าง
    const m = folderName.match(/^\s*(\d[\d\s-]{6,}\d)\s*(.*)$/);
    if (m && !$('#num').value.trim()) {
      $('#num').value = norm(m[1]);
      if (m[2] && !$('#sname').value.trim()) { $('#sname').value = m[2].trim(); nameFromSite = false; }
      msg += ' และกรอกเลข/ชื่อ Site จากชื่อโฟลเดอร์ให้ ตรวจให้ถูกก่อนอัปโหลด';
      clearTimeout(timer); doLookup();
    }
  } else if (added) msg = `เพิ่ม ${added} รูป`;
  if (skipped) msg += ` (ข้าม ${skipped} ไฟล์ที่ไม่ใช่รูป)`;
  if (dup) msg += ` (มีในรายการแล้ว ${dup} รูป)`;
  if (!added && dup) msg = `รูปที่เลือกอยู่ในรายการแล้วทั้งหมด (${dup} รูป)`;
  else if (!added && !skipped && !dup) msg = 'ไม่พบไฟล์';
  else if (!added && skipped && !dup) msg = folderName ? `โฟลเดอร์ "${folderName}" ไม่มีไฟล์รูป` : 'ไฟล์ที่เลือกไม่ใช่รูป';
  $('#picknote').textContent = msg;
  $('#done').hidden = true; renderUpload();
}

$('#file').addEventListener('change', e => { addFiles(e.target.files); e.target.value = ''; });
$('#dir').addEventListener('change', e => {
  const fs = [...e.target.files];
  const folder = fs[0]?.webkitRelativePath?.split('/')[0] || '';
  addFiles(fs, folder); e.target.value = '';
});
// ซ่อนปุ่มเลือกโฟลเดอร์บนเบราว์เซอร์ที่ไม่รองรับ (มือถือส่วนใหญ่)
if (!('webkitdirectory' in document.createElement('input')) || /Android|iPhone|iPad/i.test(navigator.userAgent)) {
  $('#pickdir').hidden = true; $('#drophint').hidden = true;
}

// ลากวางรูปหรือโฟลเดอร์ (อ่านโฟลเดอร์ย่อยทั้งหมด)
function readEntry(entry, out) {
  return new Promise(resolve => {
    if (entry.isFile) { entry.file(f => { out.push(f); resolve(); }, () => resolve()); return; }
    if (!entry.isDirectory) return resolve();
    const reader = entry.createReader(), all = [];
    const next = () => reader.readEntries(async batch => {     // อ่านทีละชุดจนหมด (ชุดละไม่เกิน 100)
      if (!batch.length) { for (const e of all) await readEntry(e, out); resolve(); }
      else { all.push(...batch); next(); }
    }, () => resolve());
    next();
  });
}
const drop = $('#drop');
['dragenter', 'dragover'].forEach(t => drop.addEventListener(t, e => { e.preventDefault(); if (!busy) drop.classList.add('over'); }));
['dragleave', 'drop'].forEach(t => drop.addEventListener(t, e => { e.preventDefault(); if (t === 'dragleave' && drop.contains(e.relatedTarget)) return; drop.classList.remove('over'); }));
drop.addEventListener('drop', async e => {
  if (busy) return;
  const items = [...(e.dataTransfer.items || [])].map(i => i.webkitGetAsEntry?.()).filter(Boolean);
  if (!items.length) return addFiles(e.dataTransfer.files);
  const out = [];
  $('#picknote').textContent = 'กำลังอ่านไฟล์…';
  for (const en of items) await readEntry(en, out);
  const folder = items.length === 1 && items[0].isDirectory ? items[0].name : '';
  addFiles(out, folder);
});
// กันเบราว์เซอร์เปิดรูปแทนหน้าเว็บเมื่อวางพลาดนอกกรอบ
['dragover', 'drop'].forEach(t => window.addEventListener(t, e => { if (!drop.contains(e.target)) e.preventDefault(); }));

$('#clearpicks').addEventListener('click', () => {
  if (busy) return;
  picks.forEach(p => p.url && URL.revokeObjectURL(p.url));
  picks = []; $('#picknote').textContent = ''; renderUpload();
});
$('#files').addEventListener('click', e => {
  const b = e.target.closest('[data-r]'); if (!b || busy) return;
  const p = picks.find(x => x.id === +b.dataset.r); if (p?.url) URL.revokeObjectURL(p.url);
  picks = picks.filter(x => x.id !== +b.dataset.r); renderUpload();
});
$('#go').addEventListener('click', startUpload);
$('#vbody').addEventListener('click', e => {
  const pt = e.target.closest('[data-pat]');
  if (pt) return openPat(+pt.dataset.pat);
  const p = e.target.closest('[data-p]'), v = e.target.closest('[data-v]');
  if (p) { const id = +p.dataset.p; sel.has(id) ? sel.delete(id) : sel.add(id); }
  else if (v) {
    const vis = site.visits.find(x => x.id === +v.dataset.v);
    const all = vis.photos.every(q => sel.has(q.id));
    vis.photos.forEach(q => all ? sel.delete(q.id) : sel.add(q.id));
  } else return;
  renderView(); renderBar();
});
$('#clr').onclick = () => { sel.clear(); renderView(); renderBar(); };
$('#fold').addEventListener('input', e => { foldTouched = e.target.value.trim() !== ''; });
$('#zip').addEventListener('click', () => {
  if (!site || !sel.size) return;
  const q = new URLSearchParams({site: site.non_mobile_no, ids: [...sel].join(','), folder: clean($('#fold').value)});
  $('#toast').textContent = `กำลังเตรียม ZIP ${sel.size} รูป เบราว์เซอร์จะเริ่มดาวน์โหลดเอง`;
  location.href = '/api/zip?' + q.toString();     // ให้เบราว์เซอร์ดาวน์โหลดเอง ไม่ต้องเก็บไฟล์ใหญ่ไว้ในหน่วยความจำ
});
// ---------- บันทึกลงโฟลเดอร์ในเครื่องโดยตรง (Chrome/Edge บนคอมพิวเตอร์, ต้องเป็น https หรือ localhost) ----------
const canSaveDir = 'showDirectoryPicker' in window && window.isSecureContext && !/Android|iPhone|iPad/i.test(navigator.userAgent);
if (canSaveDir) {
  $('#savedir').hidden = false;
  $('#zip').classList.add('ghost');                 // ให้ปุ่มบันทึกลงโฟลเดอร์เป็นปุ่มหลัก
  $('#foldhint').textContent = 'ระบบจะสร้างโฟลเดอร์ชื่อนี้ในตำแหน่งที่คุณเลือก แล้วบันทึกรูปต้นฉบับขนาดเดิมลงไป (หรือดาวน์โหลดเป็น ZIP ชื่อเดียวกัน)';
}

// รายการไฟล์ที่เลือก ตั้งชื่อแบบเดียวกับใน ZIP: เลข_ประเภท_วันที่_ลำดับ
function selectedFiles() {
  const out = [], visits = [...site.visits].sort((a, b) => a.visit_date.localeCompare(b.visit_date) || a.id - b.id);
  for (const v of visits) {
    let n = 0;
    for (const p of [...v.photos].sort((a, b) => a.id - b.id)) {
      if (!sel.has(p.id)) continue;
      n++;
      out.push({id: p.id, size: p.size_bytes,
        name: `${site.non_mobile_no}_${v.type_code}_${v.visit_date.replace(/-/g, '')}_${String(n).padStart(2, '0')}.${p.ext}`});
    }
  }
  return out;
}

// บันทึกรายการไฟล์ [{id, name}] ลงโฟลเดอร์ชื่อ folder ในตำแหน่งที่ผู้ใช้เลือก
async function saveFilesToDir(files, folder, t) {
  if (savingDir) return;
  let root;
  try {
    root = await window.showDirectoryPicker({id: 'sitephoto', mode: 'readwrite', startIn: 'downloads'});
  } catch (e) {
    if (e?.name !== 'AbortError') t.textContent = 'เลือกโฟลเดอร์นี้ไม่ได้ ลองเลือกโฟลเดอร์อื่น เช่น Downloads หรือ Documents';
    return;                                          // กดยกเลิก ไม่ต้องแจ้งอะไร
  }
  savingDir = true; renderBar(); renderPatBar();
  let ok = 0, fail = 0;
  try {
    const dir = await root.getDirectoryHandle(folder, {create: true});
    for (const f of files) {
      t.textContent = `กำลังบันทึก ${ok + fail + 1}/${files.length} ลงโฟลเดอร์ "${folder}"…`;
      try {
        const r = await fetch(`/api/photos/${f.id}/original`, {credentials: 'same-origin'});
        if (r.status === 401) { location.replace('/login'); return; }
        if (!r.ok) throw new Error('http ' + r.status);
        const w = await (await dir.getFileHandle(f.name, {create: true})).createWritable();
        await r.body.pipeTo(w);                       // เขียนลงไฟล์ทีละส่วน ไม่ต้องโหลดทั้งไฟล์ไว้ในหน่วยความจำ
        ok++;
      } catch (_) { fail++; }
    }
    t.textContent = fail
      ? `บันทึกสำเร็จ ${ok} รูป ไม่สำเร็จ ${fail} รูป ลองกดบันทึกอีกครั้ง (ไฟล์ชื่อเดิมจะถูกเขียนทับ)`
      : `บันทึก ${ok} รูปลงโฟลเดอร์ "${folder}" แล้ว`;
  } catch (_) {
    t.textContent = 'สร้างโฟลเดอร์ไม่สำเร็จ ลองเลือกตำแหน่งอื่น หรือใช้ดาวน์โหลด ZIP แทน';
  } finally { savingDir = false; renderBar(); renderPatBar(); }
}
$('#savedir').addEventListener('click', () => {
  if (!site || !sel.size) return;
  saveFilesToDir(selectedFiles(), clean($('#fold').value) || site.non_mobile_no, $('#toast'));
});

$('#del').addEventListener('click', async () => {
  if (!sel.size || !confirm(`ลบ ${sel.size} รูปที่เลือกถาวร? ลบแล้วกู้คืนไม่ได้`)) return;
  let fail = 0;
  for (const id of [...sel]) {
    const r = await api('/api/photos/' + id, {method: 'DELETE'});
    if (r.ok) sel.delete(id); else fail++;
  }
  $('#toast').textContent = fail ? `ลบไม่สำเร็จ ${fail} รูป` : 'ลบรูปที่เลือกแล้ว';
  await refreshSite();
});
$('#logout').addEventListener('click', async () => {
  try { await api('/api/logout', {method: 'POST'}); } catch (_) {}
  location.replace('/login');
});

// =====================================================================
// เฟส 2: เตรียม PAT Document — จับคู่รูปของ Site กับช่องของฟอร์ม AIS
// =====================================================================
let patSlot = null, patFilter = 'all', patFoldTouched = false, patQueue = Promise.resolve(), patPending = 0;
const isPatVisit = v => (ME?.pat_types || []).includes(v.type_code);
const chipText = p => p.status === 'reported' ? 'กรอก AIS แล้ว'
  : p.status === 'ready' ? 'พร้อมกรอก' : `กำลังเตรียม · ขาด ${p.missing} ช่อง`;
const thumbHtml = p => p.has_thumb ? `<img src="/api/photos/${p.id}/thumb" alt="" loading="lazy">`
  : `<span class="ext">${esc((p.ext || '').toUpperCase())}</span>`;
const patSlotById = id => pat.slots.find(s => s.id === id);

async function openPat(visitId, push = true) {
  const r = await api(`/api/visits/${visitId}/pat`, {method: 'POST'});
  const j = await r.json().catch(() => ({}));
  if (!r.ok) { $('#toast').textContent = j.error || 'เปิด PAT Document ไม่สำเร็จ'; return; }
  pat = j; patSlot = null; patFilter = 'all'; patFoldTouched = false;
  $('#layout').hidden = true; $('#patv').hidden = false;
  if (push) history.pushState({pat: visitId}, '');
  renderBar(); window.scrollTo({top: 0}); renderPat();
}
function closePat(fromPop = false) {
  if (!pat) return;
  pat = null; patSlot = null;
  document.body.classList.remove('picking');
  $('#patv').hidden = true; $('#layout').hidden = false;
  if (!fromPop && history.state?.pat) history.back();
  refreshSite();                                   // อัปเดตสถานะ PAT ในหน้ารูปของ Site
}
window.addEventListener('popstate', () => { if (pat) closePat(true); });   // ปุ่มย้อนกลับของมือถือ
$('#patback').addEventListener('click', () => closePat());

// รูปทั้งหมดของ Site จัดกลุ่มตามครั้งที่ไป ครั้งที่เปิด PAT อยู่แสดงก่อน
function patPhotoGroups() {
  if (!site) return [];
  return [...site.visits].sort((a, b) => (b.id === pat.visit_id) - (a.id === pat.visit_id)
    || b.visit_date.localeCompare(a.visit_date));
}
function slotsUsing(photoId) {
  return pat.slots.filter(s => s.photos.some(p => p.id === photoId)).map(s => s.code);
}

function renderPat() {
  if (!pat) return;
  const sm = pat.summary;
  $('#patsub').textContent = `${pat.non_mobile_no}${pat.site_name ? ' ' + pat.site_name : ''} · ${pat.type_name} ${fdate(pat.visit_date)}`;
  const chip = $('#patchip'); chip.className = 'chip ' + pat.status;
  chip.textContent = chipText({status: pat.status, missing: sm.missing.length})
    + (pat.status === 'reported' && pat.reported_by ? ` โดย ${pat.reported_by}` : '');
  $('#patmeter').style.width = Math.round((sm.filled + sm.na) / sm.total * 100) + '%';
  const miss = sm.missing.length;
  $('#patcount').textContent = `มีรูป ${sm.filled} · ไม่ใช้ ${sm.na} · ยังขาด ${miss} จาก ${sm.total} ช่อง`
    + (miss ? ` (ขาด ${sm.missing.slice(0, 8).join(', ')}${miss > 8 ? ' …' : ''})` : ' ครบทุกช่องแล้ว');
  document.querySelectorAll('.fchip').forEach(b => b.setAttribute('aria-pressed', b.dataset.f === patFilter));

  // รายการช่อง แยกตาม Section
  const show = s => patFilter === 'all' || (patFilter === 'filled' && s.photos.length)
    || (patFilter === 'na' && s.na) || (patFilter === 'missing' && !s.photos.length && !s.na);
  let html = '', lastSec = null;
  for (const s of pat.slots) {
    if (!show(s)) continue;
    if (s.section !== lastSec) {
      html += `<h3 class="sec">${esc(s.section)}. ${esc(s.section_name)}</h3>`; lastSec = s.section;
    }
    const st = s.photos.length ? 'done' : s.na ? 'na' : 'miss';
    html += `<div class="slot ${st}${patSlot === s.id ? ' active' : ''}" data-slot="${s.id}">
      <div class="sh"><span class="code">${esc(s.code)}</span><span class="sn">${esc(s.name)}</span>
        <span class="st">${st === 'done' ? `✓ ${s.photos.length} รูป` : st === 'na' ? 'ไม่ใช้' : 'ยังขาด'}</span></div>
      <div class="sp">${s.photos.map((p, i) => `<div class="at">${thumbHtml(p)}
          <button class="rm" data-rm="${s.id}:${p.id}" aria-label="เอารูปออกจากช่อง ${esc(s.code)}">&times;</button>
          ${i > 0 ? `<button class="mv" data-mv="${s.id}:${p.id}" aria-label="เลื่อนรูปนี้ขึ้นก่อน">&lsaquo;</button>` : ''}</div>`).join('')}
        ${s.na ? '' : `<button class="add" data-add="${s.id}">${patSlot === s.id ? 'กำลังเลือกรูป…' : '+ เพิ่มรูป'}</button>`}</div>
      ${s.photos.length ? '' : `<label class="na"><input type="checkbox" data-na="${s.id}"${s.na ? ' checked' : ''}> ไม่ใช้กับงานนี้</label>`}
    </div>`;
  }
  $('#slots').innerHTML = html || '<div class="empty"><p>ไม่มีช่องตามตัวกรองนี้</p></div>';
  renderPicker(); renderPatBar();
}

function renderPicker() {
  const body = $('#pickbody');
  document.body.classList.toggle('picking', !!patSlot);
  if (!patSlot) {
    $('#pickttl').textContent = 'เลือกช่องก่อน';
    $('#pickhint').textContent = 'แตะ "+ เพิ่มรูป" ที่ช่องที่ต้องการ แล้วแตะรูปเพื่อใส่หรือเอาออก';
    body.innerHTML = ''; $('#pickdone').hidden = true; return;
  }
  const s = patSlotById(patSlot), inSlot = new Set(s.photos.map(p => p.id));
  $('#pickttl').textContent = `ช่อง ${s.code} ${s.name}`;
  $('#pickhint').textContent = `ในช่องนี้ ${s.photos.length} รูป · แตะรูปเพื่อใส่หรือเอาออก (ใส่ได้หลายรูป)`;
  $('#pickdone').hidden = false;
  const groups = patPhotoGroups().filter(v => v.photos.length);
  body.innerHTML = groups.length ? groups.map(v => `<h4>${esc(v.type_name)} ${fdate(v.visit_date)}${v.id === pat.visit_id ? ' · ครั้งนี้' : ''}</h4>
    <div class="pgrid">${v.photos.map(p => {
      const used = slotsUsing(p.id).filter(c => c !== s.code);
      return `<button class="pk" data-pick="${p.id}" aria-pressed="${inSlot.has(p.id)}" title="${esc(p.original_name)}">
        ${thumbHtml(p)}<span class="ck"></span>${used.length ? `<span class="used">${esc(used.join(', '))}</span>` : ''}</button>`;
    }).join('')}</div>`).join('') : '<div class="empty"><p>Site นี้ยังไม่มีรูป</p></div>';
}

function renderPatBar() {
  if (!pat) return;
  if (!patFoldTouched) $('#patfold').value = clean(`${pat.non_mobile_no} ${pat.site_name} PAT`);
  const n = pat.slots.reduce((a, s) => a + s.photos.length, 0);
  $('#patzip').disabled = savingDir || !n;
  $('#patsave').hidden = !canSaveDir; $('#patsave').disabled = savingDir || !n;
  $('#patrep').textContent = pat.status === 'reported' ? 'ยกเลิกสถานะกรอกแล้ว' : 'กรอก AIS แล้ว';
}

// บันทึกช่องหนึ่งช่อง: แสดงผลทันที แล้วส่งไปเซิร์ฟเวอร์ตามลำดับ (กันคำขอแซงกัน)
function putSlot(sid, ids, na = false) {
  const s = patSlotById(sid), lookup = new Map(site.visits.flatMap(v => v.photos).map(p => [p.id, p]));
  s.photos = ids.map(id => ({...(s.photos.find(p => p.id === id) || lookup.get(id)), id}));
  s.na = na;
  renderPat();
  const pid = pat.id;
  patPending++;
  patQueue = patQueue.then(async () => {
    $('#pattoast').textContent = 'กำลังบันทึก…';
    try {
      const r = await api(`/api/pat/${pid}/slots/${sid}`, {method: 'PUT',
        headers: {'Content-Type': 'application/json'}, body: JSON.stringify({photo_ids: ids, na})});
      const j = await r.json().catch(() => ({}));
      patPending--;
      if (!pat || pat.id !== pid) return;
      // ถ้ายังมีคำขอรอคิวอยู่ ให้คงภาพบนจอไว้ก่อน ไม่ทับด้วยผลของคำขอเก่า (กันภาพกระพริบเวลาแตะเร็ว ๆ)
      if (r.ok) { if (!patPending) pat = j; $('#pattoast').textContent = patPending ? 'กำลังบันทึก…' : 'บันทึกแล้ว'; }
      else { $('#pattoast').textContent = j.error || 'บันทึกไม่สำเร็จ'; await reloadPat(); }
    } catch (_) {
      patPending = Math.max(0, patPending - 1);
      $('#pattoast').textContent = 'บันทึกไม่สำเร็จ ตรวจอินเทอร์เน็ตแล้วลองใหม่';
      await reloadPat().catch(() => {});
    }
    renderPat();
  });
}
async function reloadPat() {
  if (!pat) return;
  const r = await api(`/api/pat/${pat.id}`);
  if (r.ok) pat = await r.json();
}

$('#slots').addEventListener('click', e => {
  const add = e.target.closest('[data-add]'), rm = e.target.closest('[data-rm]'), mv = e.target.closest('[data-mv]');
  if (add) {
    patSlot = patSlot === +add.dataset.add && isWide() ? null : +add.dataset.add;
    renderPat();
    if (!isWide()) $('#pickbody').scrollTop = 0;
  } else if (rm || mv) {
    const [sid, phid] = (rm || mv).dataset[rm ? 'rm' : 'mv'].split(':').map(Number);
    const ids = patSlotById(sid).photos.map(p => p.id), i = ids.indexOf(phid);
    if (rm) ids.splice(i, 1); else if (i > 0) [ids[i - 1], ids[i]] = [ids[i], ids[i - 1]];
    putSlot(sid, ids);
  }
});
$('#slots').addEventListener('change', e => {
  const cb = e.target.closest('[data-na]'); if (!cb) return;
  if (patSlot === +cb.dataset.na) patSlot = null;
  putSlot(+cb.dataset.na, [], cb.checked);
});
$('#pickbody').addEventListener('click', e => {
  const b = e.target.closest('[data-pick]'); if (!b || !patSlot) return;
  const id = +b.dataset.pick, ids = patSlotById(patSlot).photos.map(p => p.id);
  const i = ids.indexOf(id);
  if (i >= 0) ids.splice(i, 1); else ids.push(id);
  putSlot(patSlot, ids);
});
$('#pickdone').addEventListener('click', () => { patSlot = null; renderPat(); });
document.addEventListener('keydown', e => { if (e.key === 'Escape' && pat && patSlot) { patSlot = null; renderPat(); } });
document.querySelectorAll('.fchip').forEach(b => b.addEventListener('click', () => { patFilter = b.dataset.f; renderPat(); }));
$('#patfold').addEventListener('input', e => { patFoldTouched = e.target.value.trim() !== ''; });

$('#patzip').addEventListener('click', () => {
  if (!pat) return;
  const q = new URLSearchParams({folder: clean($('#patfold').value)});
  $('#pattoast').textContent = 'กำลังเตรียม ZIP ตามช่อง เบราว์เซอร์จะเริ่มดาวน์โหลดเอง';
  location.href = `/api/pat/${pat.id}/zip?` + q.toString();
});
$('#patsave').addEventListener('click', () => {
  if (!pat) return;
  const files = pat.slots.flatMap(s => s.photos.map(p => ({id: p.id, name: p.file})));
  saveFilesToDir(files, clean($('#patfold').value) || pat.non_mobile_no, $('#pattoast'));
});
$('#patrep').addEventListener('click', async () => {
  if (!pat) return;
  const reported = pat.status !== 'reported', miss = pat.summary.missing.length;
  if (reported && miss && !confirm(`ยังขาดรูป ${miss} ช่อง (${pat.summary.missing.slice(0, 6).join(', ')}) ยืนยันว่ากรอก AIS แล้ว?`)) return;
  if (!reported && !confirm('ยกเลิกสถานะ "กรอก AIS แล้ว"?')) return;
  await patQueue;
  const r = await api(`/api/pat/${pat.id}/reported`, {method: 'POST',
    headers: {'Content-Type': 'application/json'}, body: JSON.stringify({reported})});
  const j = await r.json().catch(() => ({}));
  if (r.ok) { pat = j; $('#pattoast').textContent = reported ? 'บันทึกว่ากรอก AIS แล้ว' : 'ยกเลิกสถานะแล้ว'; }
  else $('#pattoast').textContent = j.error || 'บันทึกสถานะไม่สำเร็จ';
  renderPat();
});

// ---------- เริ่มต้น ----------
(async () => {
  const r = await api('/api/me');
  ME = await r.json();
  $('#me').textContent = `${ME.user.name}${ME.user.role === 'admin' ? ' (ผู้ดูแล)' : ''}`;
  $('#vtype').innerHTML = ME.visit_types.map(t => `<option value="${t.id}">${esc(t.name)}</option>`).join('');
  $('#vdate').value = ME.today; $('#vdate').max = ME.today;
  if (ME.non_mobile_length) $('#numhint').textContent = `${ME.non_mobile_length} หลัก พิมพ์มีขีดหรือเว้นวรรคได้ ระบบตัดให้เอง`;
  setTab('up');
  renderAll();
})();
