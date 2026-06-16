let selectedId = null;

async function api(path, opts) {
  const res = await fetch(path, opts);
  if (!res.ok) {
    const t = await res.text();
    throw new Error(t || res.statusText);
  }
  return res.status === 204 ? null : res.json();
}

function toast(msg) {
  const el = document.getElementById("toast");
  el.textContent = msg;
  setTimeout(() => { el.textContent = ""; }, 2600);
}

function fmtTime(iso) {
  if (!iso) return "—";
  const d = new Date(iso);
  return d.toLocaleString([], { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" });
}

async function loadStats() {
  const s = await api("/api/stats");
  document.getElementById("subtitle").textContent =
    `${s.institute_name} · AI student outreach & lead conversion`;

  document.getElementById("env-badges").innerHTML = `
    <span class="pill ${s.ai_enabled ? "on" : "sim"}">${s.ai_enabled ? "Claude AI ✓" : "AI: fallback"}</span>
    <span class="pill ${s.channel_mode === "live" ? "on" : "sim"}">Channels: ${s.channel_mode}</span>`;

  const c = s.by_category;
  document.getElementById("stats").innerHTML = `
    ${stat(s.total_students, "Students")}
    ${stat(s.contacted, "Contacted")}
    ${stat(s.reply_rate + "%", "Reply rate")}
    ${stat(c.hot || 0, "🔥 Hot leads", "hot")}
    ${stat(c.warm || 0, "🟡 Warm leads", "warm")}
    ${stat(c.cold || 0, "❄️ Cold leads", "cold")}`;
}

function stat(num, lbl, cls = "") {
  return `<div class="stat ${cls}"><div class="num">${num}</div><div class="lbl">${lbl}</div></div>`;
}

async function loadStudents() {
  const list = await api("/api/students");
  document.getElementById("count").textContent = `(${list.length})`;
  document.getElementById("students").innerHTML = list.map(s => `
    <div class="student ${s.id === selectedId ? "active" : ""}" onclick="select(${s.id})">
      <div>
        <div class="who">${esc(s.name)}</div>
        <div class="meta">${esc(s.interests || "—")} · ${s.message_count} msgs</div>
      </div>
      <div class="right">
        <span class="badge ${s.category}">${s.category}</span>
        <div class="score">score ${s.engagement_score}</div>
      </div>
    </div>`).join("") || `<p class="muted">No students yet. Click "Seed sample students".</p>`;
}

async function select(id) {
  selectedId = id;
  await loadStudents();
  const s = await api(`/api/students/${id}`);
  const msgs = await api(`/api/students/${id}/messages`);
  renderDetail(s, msgs);
}

function renderDetail(s, msgs) {
  const thread = msgs.map(m => {
    const cls = m.direction === "outbound" ? `out ${m.channel === "sms" ? "sms" : m.channel === "email" ? "email" : ""}` : "in";
    const tag = `${m.channel}${m.kind ? " · " + m.kind : ""}`;
    return `<div class="bubble ${cls}"><span class="tag">${tag} · ${fmtTime(m.created_at)}</span>${esc(m.body)}</div>`;
  }).join("") || `<p class="muted">No messages yet — start with an outreach.</p>`;

  document.getElementById("detail").className = "detail";
  document.getElementById("detail").innerHTML = `
    <h3>${esc(s.name)} <span class="badge ${s.category}">${s.category}</span></h3>
    <div class="sub">${esc(s.phone || "no phone")} · ${esc(s.email || "no email")} · ${esc(s.interests || "—")}<br/>
      Goals: ${esc(s.goals || "not captured yet")} · engagement ${s.engagement_score}</div>
    <div class="actions">
      <button class="sm" onclick="outreach(${s.id})">WhatsApp outreach</button>
      <button class="sm" onclick="sendEmail(${s.id}, 'roadmap')">Email roadmap</button>
      <button class="sm" onclick="sendEmail(${s.id}, 'course_details')">Email course details</button>
    </div>
    <div class="thread" id="thread">${thread}</div>
    <div class="composer">
      <input id="reply-box" placeholder="Type a reply as the student…"
        onkeydown="if(event.key==='Enter')sendReply(${s.id})" />
      <button onclick="sendReply(${s.id})">Send</button>
    </div>`;
  const t = document.getElementById("thread");
  if (t) t.scrollTop = t.scrollHeight;
}

async function outreach(id) {
  await api(`/api/students/${id}/outreach`, { method: "POST" });
  toast("Intro sent via WhatsApp");
  await refreshAll(id);
}

async function sendEmail(id, template) {
  await api(`/api/students/${id}/email`, {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ template }),
  });
  toast(`Email sent: ${template}`);
  await refreshAll(id);
}

async function sendReply(id) {
  const box = document.getElementById("reply-box");
  const body = box.value.trim();
  if (!body) return;
  box.value = "";
  await api(`/api/students/${id}/reply`, {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ body }),
  });
  await refreshAll(id);
}

async function runInactivity() {
  const r = await api("/api/monitor/inactivity", { method: "POST" });
  toast(`Nudged ${r.nudged_count}, re-engaged ${r.reengaged_count}`);
  await refreshAll(selectedId);
}

async function recategorize() {
  await api("/api/recategorize", { method: "POST" });
  toast("Leads re-categorized");
  await refreshAll(selectedId);
}

async function seed() {
  const r = await api("/api/seed", { method: "POST" });
  toast(`Seeded ${r.added} students`);
  await refreshAll(selectedId);
}

function showCreate() { document.getElementById("modal").classList.remove("hidden"); }
function hideCreate() { document.getElementById("modal").classList.add("hidden"); }

async function createStudent() {
  const payload = {
    name: val("m-name"), phone: val("m-phone"),
    email: val("m-email"), interests: val("m-interests"),
  };
  if (!payload.name) { toast("Name required"); return; }
  const s = await api("/api/students", {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  ["m-name", "m-phone", "m-email", "m-interests"].forEach(id => document.getElementById(id).value = "");
  hideCreate();
  toast("Student added");
  await refreshAll(s.id);
}

async function refreshAll(selectId) {
  await loadStats();
  if (selectId) { await select(selectId); }
  else { await loadStudents(); }
}

const val = id => document.getElementById(id).value.trim();
const esc = s => (s ?? "").replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));

refreshAll();
