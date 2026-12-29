let selectedId = null;
let allStudents = [];
let currentFilter = '';
let currentPage = 1;
let totalPages = 1;
let totalStudents = 0;
let selectedIds = new Set();
let outreachType = 'text';
let outreachTargetIds = [];
let activeCampaignId = null;
let searchQuery = '';
const PER_PAGE = 30;

async function api(path, opts) {
  const res = await fetch(path, opts);
  if (!res.ok) {
    const t = await res.text();
    throw new Error(t || res.statusText);
  }
  return res.status === 204 ? null : res.json();
}

function toast(msg, el) {
  const t = document.getElementById(el || 'toast');
  t.textContent = msg;
  setTimeout(() => { t.textContent = ''; }, 4000);
}

function fmtTime(iso) {
  if (!iso) return '—';
  const d = new Date(iso);
  return d.toLocaleString([], { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' });
}

const esc = s => (s ?? '').replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
const val = id => document.getElementById(id).value.trim();

// ========== WHATSAPP STATUS ==========
async function checkWAStatus() {
  try {
    const r = await api('/api/whatsapp-status');
    const el = document.getElementById('wa-status');
    if (r.connected) {
      el.className = 'wa-status online';
      el.querySelector('.wa-text').textContent = 'WhatsApp connected';
    } else {
      el.className = 'wa-status offline';
      el.querySelector('.wa-text').textContent = 'WhatsApp disconnected';
    }
  } catch { }
}

// ========== STATS ==========
async function loadStats() {
  const s = await api('/api/stats');
  document.getElementById('env-badges').innerHTML = `
    <span class="pill ${s.ai_enabled ? 'on' : ''}">${s.ai_enabled ? 'AI active' : 'AI off'}</span>
    <span class="pill ${s.channel_mode === 'live' ? 'on' : ''}">${s.channel_mode === 'live' ? 'Live' : 'Sim'}</span>`;

  const c = s.by_category;
  document.getElementById('stats').innerHTML = `
    ${stat(s.total_students, 'Students')}
    ${stat(s.contacted, 'Contacted')}
    ${stat(s.reply_rate + '%', 'Reply rate')}
    ${stat(c.hot || 0, 'Hot leads', 'hot')}
    ${stat(c.warm || 0, 'Warm leads', 'warm')}
    ${stat(c.cold || 0, 'Cold leads', 'cold')}`;

  // Warmup + queue status
  const w = s.warmup;
  if (w) {
    let warmupText = `Day ${w.days_active} | Limit: ${w.daily_limit}/day | Today: ${w.today_sent}/${w.daily_limit}`;
    if (w.in_cooldown) warmupText += ` | COOLDOWN till ${w.cooldown_until}`;
    document.getElementById('toast').textContent = warmupText;
  }
  if (s.send_queue && s.send_queue.length > 0) {
    const active = s.send_queue.find(j => ['sending','queued','paused_daily_limit','paused_night','paused_cooldown'].includes(j.status));
    if (active) {
      const pct = active.total > 0 ? Math.round(active.sent / active.total * 100) : 0;
      let statusText = `Sending: ${active.sent}/${active.total} (${pct}%)`;
      if (active.status === 'paused_daily_limit') statusText += ' — PAUSED: daily limit done, resumes tomorrow 9 AM';
      else if (active.status === 'paused_night') statusText += ' — PAUSED: night, resumes 9 AM';
      else if (active.status === 'paused_cooldown') statusText += ' — COOLDOWN: 3 days done, 14 day rest';
      document.getElementById('toast').textContent = statusText;
    }
  }
}

function stat(num, lbl, cls = '') {
  return `<div class="stat ${cls}"><div class="num">${num}</div><div class="lbl">${lbl}</div></div>`;
}

// ========== CAMPAIGNS ==========
async function loadCampaigns() {
  try {
    const camps = await api('/api/campaigns');
    const row = document.getElementById('campaigns-row');
    if (!camps.length) {
      row.innerHTML = '<p class="muted" style="padding:8px;font-size:13px">No campaigns yet.</p>';
      return;
    }
    row.innerHTML = camps.map(c => `
      <div class="camp-card ${c.id === activeCampaignId ? 'active' : ''}" onclick="selectCampaign(${c.id})">
        <div class="camp-name">${esc(c.name)}</div>
        <div class="camp-course">${esc(c.course || 'General')}</div>
        <div class="camp-stats">
          <span><strong>${c.total}</strong> total</span>
          <span><strong>${c.replied}</strong> replied</span>
          <span><strong>${c.hot}</strong> hot</span>
        </div>
        <span class="camp-status ${c.status}">${c.status}</span>
        ${c.status === 'draft' || c.status === 'sending' ? '' : ''}
        ${c.status === 'draft' ? `<div class="camp-actions"><button class="btn sm primary" onclick="event.stopPropagation();launchCampaign(${c.id})">Launch</button></div>` : ''}
        ${c.status === 'sending' ? `<div class="camp-actions"><span class="sending-badge">Sending...</span></div>` : ''}
        ${c.status === 'active' ? `<div class="camp-actions"><button class="btn sm outline" onclick="event.stopPropagation();relaunchCampaign(${c.id})">Re-launch</button></div>` : ''}
      </div>`).join('');
  } catch { }
}

function selectCampaign(id) {
  activeCampaignId = activeCampaignId === id ? null : id;
  currentPage = 1;
  loadCampaigns();
  loadStudents();
}

async function launchCampaign(id) {
  if (!confirm('Launch campaign? Messages will be sent in background (1 per 1.5 sec).')) return;
  try {
    const r = await api(`/api/campaigns/${id}/launch`, { method: 'POST' });
    toast(`Queued: ${r.total} students — sending in background`);
    _pollSendStatus(id);
    await refreshAll(selectedId);
  } catch (e) { toast('Error: ' + e.message); }
}

async function relaunchCampaign(id) {
  if (!confirm('Re-launch? Students who already replied will be skipped. Failed sends will be re-sent.')) return;
  try {
    const r = await api(`/api/campaigns/${id}/relaunch`, { method: 'POST' });
    toast(`Re-launching: ${r.resend_count} students (${r.skipped_replied} skipped)`);
    _pollSendStatus(id);
    await refreshAll(selectedId);
  } catch (e) { toast('Error: ' + e.message); }
}

function _pollSendStatus(campId) {
  const iv = setInterval(async () => {
    try {
      const r = await api(`/api/campaigns/${campId}/send-status`);
      if (r.status === 'sending' || r.status === 'queued') {
        const pct = r.total > 0 ? Math.round(r.sent / r.total * 100) : 0;
        toast(`Sending: ${r.sent}/${r.total} (${pct}%)`);
      } else {
        toast(`Done: ${r.sent}/${r.total} sent, ${r.failed} failed`);
        clearInterval(iv);
        refreshAll(selectedId);
      }
    } catch { clearInterval(iv); }
  }, 5000);
}

function showCampaignModal() { document.getElementById('modal-campaign').classList.remove('hidden'); }
function hideCampaignModal() { document.getElementById('modal-campaign').classList.add('hidden'); }

async function createCampaign() {
  const name = val('camp-name');
  const course = document.getElementById('camp-course').value;
  const intro = val('camp-message');
  const phones = val('camp-phones');
  if (!name) { toast('Campaign name required'); return; }
  if (!phones) { toast('Add phone numbers'); return; }

  const mediaType = document.getElementById('camp-media-type').value;
  const mediaUrl = val('camp-media-url');
  const mediaCaption = val('camp-media-caption');

  try {
    const payload = { name, course, intro_message: intro, phones };
    if (mediaType && mediaUrl) {
      payload.media_type = mediaType;
      payload.media_url = mediaUrl;
      payload.media_caption = mediaCaption;
    }
    const r = await api('/api/campaigns', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    toast(`Campaign created — ${r.students_added} students added`);
    ['camp-name', 'camp-message', 'camp-phones', 'camp-media-url', 'camp-media-caption'].forEach(id => document.getElementById(id).value = '');
    document.getElementById('camp-course').value = '';
    document.getElementById('camp-media-type').value = '';
    hideCampaignModal();
    await refreshAll(selectedId);
  } catch (e) { toast('Error: ' + e.message); }
}

// ========== STUDENTS (PAGINATED) ==========
async function loadStudents() {
  let url = `/api/students?page=${currentPage}&per_page=${PER_PAGE}`;
  if (currentFilter) url += `&category=${currentFilter}`;
  if (searchQuery) url += `&search=${encodeURIComponent(searchQuery)}`;
  if (activeCampaignId) url += `&campaign_id=${activeCampaignId}`;

  try {
    const data = await api(url);
    allStudents = data.students;
    totalStudents = data.total;
    totalPages = data.pages;
    currentPage = data.page;
  } catch {
    allStudents = [];
    totalStudents = 0;
    totalPages = 1;
  }
  renderStudents();
}

function renderStudents() {
  document.getElementById('count').textContent = `(${totalStudents})`;

  const bulkBar = document.getElementById('bulk-bar');
  bulkBar.style.display = allStudents.length > 0 ? 'flex' : 'none';

  let html = allStudents.map(s => `
    <div class="student ${s.id === selectedId ? 'active' : ''}" onclick="select(${s.id})">
      <div class="check" onclick="event.stopPropagation()">
        <input type="checkbox" ${selectedIds.has(s.id) ? 'checked' : ''}
          onchange="toggleCheck(${s.id}, this.checked)" />
      </div>
      <div class="info">
        <div class="who">${esc(s.name)}</div>
        <div class="meta">${esc(s.interests || '—')} · ${s.message_count} msgs${s.campaign_name ? ' · ' + esc(s.campaign_name) : ''}</div>
      </div>
      <div class="right">
        <span class="badge ${s.category}">${s.category}</span>
        <div class="score">score ${s.engagement_score}</div>
      </div>
    </div>`).join('') || '<p style="padding:20px;color:var(--muted)">No students found.</p>';

  if (totalPages > 1) {
    html += `<div class="pagination">
      <button class="btn sm outline" ${currentPage <= 1 ? 'disabled' : ''} onclick="goPage(${currentPage - 1})">Prev</button>
      <span class="page-info">Page ${currentPage} of ${totalPages} (${totalStudents} total)</span>
      <button class="btn sm outline" ${currentPage >= totalPages ? 'disabled' : ''} onclick="goPage(${currentPage + 1})">Next</button>
    </div>`;
  }

  document.getElementById('students').innerHTML = html;
  updateSelectedCount();
}

function goPage(p) {
  if (p < 1 || p > totalPages) return;
  currentPage = p;
  loadStudents();
}

function filterStudents(cat, el) {
  currentFilter = cat === 'all' ? '' : cat;
  currentPage = 1;
  document.querySelectorAll('.chip').forEach(c => c.classList.remove('active'));
  el.classList.add('active');
  loadStudents();
}

let _searchTimer;
function onSearch(val) {
  clearTimeout(_searchTimer);
  _searchTimer = setTimeout(() => {
    searchQuery = val;
    currentPage = 1;
    loadStudents();
  }, 300);
}

// ========== BULK SELECT ==========
function toggleCheck(id, checked) {
  if (checked) selectedIds.add(id);
  else selectedIds.delete(id);
  updateSelectedCount();
}

function toggleSelectAll(checked) {
  if (checked) allStudents.forEach(s => selectedIds.add(s.id));
  else allStudents.forEach(s => selectedIds.delete(s.id));
  renderStudents();
  document.getElementById('select-all').checked = checked;
}

function updateSelectedCount() {
  document.getElementById('selected-count').textContent = `${selectedIds.size} selected`;
}

async function bulkOutreach() {
  if (selectedIds.size === 0) { toast('Select students first'); return; }
  outreachTargetIds = [...selectedIds];
  document.getElementById('outreach-send-btn').textContent = `Send to ${outreachTargetIds.length} students`;
  document.getElementById('modal-outreach').classList.remove('hidden');
}

// ========== OUTREACH MODAL ==========
function switchOutreachTab(type, el) {
  outreachType = type;
  document.querySelectorAll('.outreach-tabs .tab').forEach(t => t.classList.remove('active'));
  el.classList.add('active');
  document.getElementById('outreach-text').style.display = type === 'text' ? 'block' : 'none';
  document.getElementById('outreach-image').style.display = type === 'image' ? 'block' : 'none';
  document.getElementById('outreach-video').style.display = type === 'video' ? 'block' : 'none';
}

function hideOutreachModal() { document.getElementById('modal-outreach').classList.add('hidden'); }

async function sendOutreachModal() {
  if (outreachTargetIds.length === 0) return;
  const btn = document.getElementById('outreach-send-btn');
  btn.textContent = 'Sending...';
  btn.disabled = true;

  try {
    if (outreachType === 'text') {
      const r = await api('/api/bulk-outreach', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ student_ids: outreachTargetIds }),
      });
      toast(`Sent to ${r.sent}/${r.total} students`);
    } else {
      const urlId = outreachType === 'image' ? 'img-url' : 'vid-url';
      const capId = outreachType === 'image' ? 'img-caption' : 'vid-caption';
      const url = val(urlId);
      const caption = val(capId);
      if (!url) { toast('Enter URL'); btn.textContent = 'Send'; btn.disabled = false; return; }
      const r = await api('/api/bulk-media', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ student_ids: outreachTargetIds, media_url: url, caption, media_type: outreachType }),
      });
      toast(`${outreachType} sent to ${r.sent}/${r.total}`);
    }
    hideOutreachModal();
    selectedIds.clear();
    await refreshAll(selectedId);
  } catch (e) {
    toast('Error: ' + e.message);
  }
  btn.textContent = `Send to ${outreachTargetIds.length} students`;
  btn.disabled = false;
}

// ========== STUDENT DETAIL ==========
async function select(id) {
  selectedId = id;
  renderStudents();
  const [s, msgs] = await Promise.all([
    api(`/api/students/${id}`),
    api(`/api/students/${id}/messages`),
  ]);
  renderDetail(s, msgs);
}

function renderDetail(s, msgs) {
  const thread = msgs.map(m => {
    const cls = m.direction === 'outbound' ? 'out' : 'in';
    const tag = `${m.channel}${m.kind ? ' · ' + m.kind : ''}`;
    return `<div class="bubble ${cls}"><span class="tag">${tag} · ${fmtTime(m.created_at)}</span>${esc(m.body)}</div>`;
  }).join('') || '<p style="padding:20px;color:var(--muted)">No messages yet.</p>';

  const el = document.getElementById('detail');
  el.className = 'detail';
  el.innerHTML = `
    <div class="detail-header">
      <h3>${esc(s.name)} <span class="badge ${s.category}">${s.category}</span></h3>
      <div class="sub">
        <strong>Phone:</strong> ${esc(s.phone || 'not set')} ·
        <strong>Course:</strong> ${esc(s.interests || '—')} ·
        <strong>Goals:</strong> ${esc(s.goals || 'not captured yet')}${s.campaign_name ? ' · <strong>Campaign:</strong> ' + esc(s.campaign_name) : ''}<br/>
        <strong>Engagement:</strong> ${s.engagement_score} pts ·
        <strong>Last active:</strong> ${fmtTime(s.last_activity_at)}
      </div>
    </div>
    <div class="detail-actions">
      <button class="btn sm primary" onclick="outreachOne(${s.id})">Send intro</button>
      <button class="btn sm outline" onclick="sendSingleMedia(${s.id}, 'image')">Send image</button>
      <button class="btn sm outline" onclick="sendSingleMedia(${s.id}, 'video')">Send video</button>
      <button class="btn sm ${s.category === 'hot' ? 'danger' : 'outline'}" onclick="forwardToCounselor(${s.id})">Forward to counselor</button>
    </div>
    <div class="thread" id="thread">${thread}</div>
    <div class="composer">
      <input id="reply-box" placeholder="Type a reply..."
        onkeydown="if(event.key==='Enter')sendReply(${s.id})" />
      <button class="btn primary" onclick="sendReply(${s.id})">Send</button>
    </div>`;
  const t = document.getElementById('thread');
  if (t) t.scrollTop = t.scrollHeight;
}

async function outreachOne(id) {
  await api(`/api/students/${id}/outreach`, { method: 'POST' });
  toast('Intro sent');
  await refreshAll(id);
}

async function forwardToCounselor(id) {
  try {
    const r = await api(`/api/students/${id}/forward-to-counselor`, { method: 'POST' });
    toast(r.sent ? 'Forwarded to counselor!' : 'Failed: ' + r.detail);
  } catch (e) { toast('Error: ' + e.message); }
}

async function sendSingleMedia(id, type) {
  outreachTargetIds = [id];
  outreachType = type;
  document.getElementById('outreach-send-btn').textContent = 'Send to 1 student';
  document.getElementById('modal-outreach').classList.remove('hidden');
  switchOutreachTab(type, document.querySelector(`.outreach-tabs .tab:nth-child(${type === 'image' ? 2 : 3})`));
}

async function sendReply(id) {
  const box = document.getElementById('reply-box');
  const body = box.value.trim();
  if (!body) return;
  box.value = '';
  await api(`/api/students/${id}/reply`, {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ body }),
  });
  await refreshAll(id);
}

// ========== ADD STUDENT ==========
function showCreate() { document.getElementById('modal-add').classList.remove('hidden'); }
function hideCreate() { document.getElementById('modal-add').classList.add('hidden'); }

async function createStudent() {
  const payload = {
    name: val('m-name'), phone: val('m-phone'),
    email: val('m-email'), interests: val('m-interests'),
  };
  if (!payload.name) { toast('Name required'); return; }
  const s = await api('/api/students', {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
  ['m-name', 'm-phone', 'm-email', 'm-interests'].forEach(id => document.getElementById(id).value = '');
  hideCreate();
  toast('Student added');
  await refreshAll(s.id);
}

// ========== CSV IMPORT ==========
function showBulkImport() { document.getElementById('modal-csv').classList.remove('hidden'); }
function hideBulkImport() { document.getElementById('modal-csv').classList.add('hidden'); }

async function importCSV() {
  const raw = val('csv-input');
  if (!raw) { toast('Paste student data first', 'import-status'); return; }
  const lines = raw.split('\n').map(l => l.trim()).filter(Boolean);
  let added = 0, failed = 0;

  for (const line of lines) {
    const parts = line.split(',').map(p => p.trim());
    const name = parts[0] || '';
    const phone = parts[1] || '';
    const interests = parts[2] || '';
    if (!name) { failed++; continue; }
    try {
      await api('/api/students', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ name, phone, interests }),
      });
      added++;
    } catch { failed++; }
  }

  document.getElementById('csv-input').value = '';
  hideBulkImport();
  toast(`Imported ${added} students${failed ? `, ${failed} failed` : ''}`);
  await refreshAll(selectedId);
}

// ========== ACTIONS ==========
async function runInactivity() {
  const r = await api('/api/monitor/inactivity', { method: 'POST' });
  toast(`Nudged ${r.nudged_count}, re-engaged ${r.reengaged_count}`);
  await refreshAll(selectedId);
}

async function recategorize() {
  await api('/api/recategorize', { method: 'POST' });
  toast('Leads re-categorized');
  await refreshAll(selectedId);
}

// ========== REFRESH ==========
async function refreshAll(selectId) {
  await Promise.all([loadStats(), loadStudents(), loadCampaigns()]);
  if (selectId) await select(selectId);
}

// ========== INIT ==========
refreshAll();
checkWAStatus();
setInterval(() => { loadStats(); checkWAStatus(); }, 30000);
