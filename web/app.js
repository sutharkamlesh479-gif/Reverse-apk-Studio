/* ================= APK Agent Studio — frontend ================= */
"use strict";

const $ = (id) => document.getElementById(id);
const state = {
  project: null, info: null, view: "agent",
  history: [], busy: false, agentBusy: false,
  currentFile: null, fileData: null, dirty: false,
  settings: null, lastBuild: null, issueJump: null,
};

/* ---------------- utilities ---------------- */
function toast(msg, kind = "info", ms = 3800) {
  const t = document.createElement("div");
  t.className = `toast ${kind}`;
  t.textContent = msg;
  $("toasts").appendChild(t);
  setTimeout(() => { t.style.opacity = "0"; t.style.transition = "opacity .4s"; }, ms - 400);
  setTimeout(() => t.remove(), ms);
}
function busy(on, text = "working…") {
  state.busy = on;
  $("busyBar").classList.toggle("hidden", !on);
  $("busyText").textContent = text;
}
async function api(path, opts = {}) {
  const o = Object.assign({ headers: {} }, opts);
  if (o.body && typeof o.body === "object" && !(o.body instanceof FormData)) {
    o.headers["Content-Type"] = "application/json";
    o.body = JSON.stringify(o.body);
  }
  let res;
  try {
    res = await fetch(path, o);
  } catch (e) {
    throw new Error("Cannot reach the local server — is run.py still running?");
  }
  let data = {};
  try { data = await res.json(); } catch (_) { /* non-json */ }
  if (!res.ok || data.ok === false) {
    throw new Error(data.error || `Request failed (${res.status})`);
  }
  return data;
}
function esc(s) {
  return String(s ?? "").replace(/[&<>"']/g, c =>
    ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}
function fmtTime(ts) {
  const d = new Date(ts * 1000);
  return d.toTimeString().slice(0, 8);
}
function fmtSize(n) {
  if (n == null) return "";
  const u = ["B", "KB", "MB", "GB"]; let i = 0;
  while (n >= 1024 && i < u.length - 1) { n /= 1024; i++; }
  return `${n.toFixed(i ? 1 : 0)} ${u[i]}`;
}

/* ---------------- modals ---------------- */
function openModal(id) {
  $("overlay").classList.remove("hidden");
  document.querySelectorAll(".modal").forEach(m => m.classList.add("hidden"));
  $(id).classList.remove("hidden");
}
function closeModals() {
  $("overlay").classList.add("hidden");
  document.querySelectorAll(".modal").forEach(m => m.classList.add("hidden"));
}
document.addEventListener("click", (e) => {
  if (e.target.matches("[data-close]")) closeModals();
});
function confirmDialog(title, html) {
  return new Promise((resolve) => {
    $("confirmTitle").textContent = title;
    $("confirmBody").innerHTML = html;
    openModal("modalConfirm");
    const ok = $("btnConfirmOk");
    const clone = ok.cloneNode(true);
    ok.replaceWith(clone);
    clone.onclick = () => { closeModals(); resolve(true); };
    const ov = $("overlay");
    const h = (ev) => {
      if (ev.target === ov) { ov.removeEventListener("click", h); resolve(false); }
    };
    ov.addEventListener("click", h);
  });
}

/* ---------------- SSE live events ---------------- */
let es = null;
const seenEventIds = new Set();
function connectSSE() {
  es = new EventSource("/api/events");
  es.onmessage = (e) => {
    let ev;
    try { ev = JSON.parse(e.data); } catch (_) { return; }
    if (ev.id != null) {                      // dedupe across reconnects
      if (seenEventIds.has(ev.id)) return;
      seenEventIds.add(ev.id);
      if (seenEventIds.size > 5000) {
        const arr = [...seenEventIds];
        seenEventIds.clear();
        arr.slice(-2000).forEach(x => seenEventIds.add(x));
      }
    }
    handleEvent(ev);
  };
  es.onerror = () => { /* EventSource auto-reconnects */ };
}
function handleEvent(ev) {
  switch (ev.type) {
    case "activity":
      logActivity(ev);
      break;
    case "token":
      removeThink();
      appendAgentToken(ev.text);
      break;
    case "tool":
      if (ev.phase === "start") removeThink();
      onToolEvent(ev);
      break;
    case "step":
      showThinkPill();
      break;
    case "agent_start":
      state.agentBusy = true;
      setAgentPill("busy", "working");
      $("btnStop").classList.remove("hidden");
      $("btnSend").disabled = true;
      beginAssistantBubble();
      break;
    case "plan":
      renderPlan(ev.plan);
      break;
    case "plan_update":
      renderPlan(ev.plan);
      break;
    case "report":
      pendingReport = ev;
      break;
    case "final":
      finalizeAssistant(ev.text, ev.provider);
      if (pendingReport) { renderReportCard(pendingReport); pendingReport = null; }
      break;
    case "agent_done":
      state.agentBusy = false;
      setAgentPill("ok", "idle");
      $("btnStop").classList.add("hidden");
      $("btnSend").disabled = false;
      endAssistantBubble();
      refreshInfoIfOpen();
      break;
    case "agent_error":
      finalizeAssistant(`⚠️ ${ev.message}`, "");
      toast(ev.message, "err", 6000);
      break;
    case "issues":
      showIssues(ev.issues);
      break;
    case "build_result":
      state.lastBuild = ev;
      toast(`Build complete: ${ev.apk.split("/").pop()}${ev.signed ? " (signed)" : ""}`, "ok", 6000);
      break;
    case "step":
      break;
  }
}

/* ---------------- mission plan (live checklist) ---------------- */
let pendingReport = null;
function renderPlan(plan) {
  if (!plan) return;
  const sec = $("planSec");
  if (!sec) return;
  sec.classList.remove("hidden");
  $("planMeta").textContent = plan.title || "";
  const icons = { pending: "○", running: "◐", done: "✓", failed: "✕", skipped: "–" };
  let html = "";
  for (const s of plan.steps || []) {
    html += `<div class="plan-step ${esc(s.status)}" data-n="${s.n | 0}">
      <span class="ps-ico">${icons[s.status] || "○"}</span>
      <span class="ps-worker">${esc(s.emoji || "•")}</span>
      <span class="ps-title">${esc(s.title)}</span>
      <span class="ps-workername">${esc(s.worker_name || "")}</span>
    </div>`;
  }
  $("planList").innerHTML = html;
}

/* ---------------- delivery report (kaha save hua + kya changes hue) ------- */
function renderReportCard(rep) {
  if (!rep || !Array.isArray(rep.changes)) return;
  const box = document.createElement("div");
  box.className = "msg assistant report-msg";
  const items = rep.changes.slice(0, 40).map(c =>
    `<div class="rep-line"><span class="rep-act">${esc(c.action)}</span> ` +
    `<span class="rep-file">${esc(c.file)}</span>` +
    (c.detail ? `<span class="rep-detail">${esc(c.detail)}</span>` : "") +
    `</div>`).join("");
  const apkLine = rep.apk
    ? `<div class="rep-apk">💾 Saved: <b>${esc(rep.apk_dir || "")}${esc(rep.apk)}</b>` +
      `${rep.signed ? " · ✍️ signed (Reverse APK Studio)" : ""}</div>`
    : "";
  box.innerHTML = `<div class="avatar">📦</div><div class="bubble">
      <b>DELIVERY REPORT</b> — ${rep.change_count | 0} change(s)` +
      `${rep.project ? ` in <b>${esc(rep.project)}</b>` : ""}
      ${items}${apkLine}</div>`;
  $("chatLog").appendChild(box);
  scrollChat();
}

/* live "thinking…" indicator between steps */
function showThinkPill() {
  if (!curBubble) return;
  removeThink();
  const s = document.createElement("span");
  s.className = "think-pill";
  s.textContent = "thinking…";
  curBubble.appendChild(s);
  scrollChat();
}
function removeThink() {
  document.querySelectorAll(".think-pill").forEach(e => e.remove());
}

/* activity feed */
function logActivity(ev) {
  const box = $("activityLog");
  if (!box) return;
  const line = document.createElement("div");
  line.className = `aline ${ev.level || "info"}`;
  line.innerHTML = `<span class="at">${fmtTime(ev.t || Date.now() / 1000)}</span><span class="ax">${esc(ev.text)}</span>`;
  box.appendChild(line);
  while (box.children.length > 400) box.firstChild.remove();
  box.scrollTop = box.scrollHeight;
}

/* ---------------- agent chat ---------------- */
let curBubble = null, curText = "";
let thinkEl = null, thinkBody = null, thinkLive = false, thinkLines = 0;
let narrEl = null, answerEl = null, introEl = null, introBuf = "";
let introStart = 0, introFlushed = false, introTimer = null;
const THINK_MIN_MS = 4000;   /* minimum "thinking" animation time */

function setAgentPill(cls, text) {
  const p = $("agentLivePill");
  p.className = "live-pill " + cls;
  p.textContent = text;
}

function beginAssistantBubble() {
  const log = $("chatLog");
  const m = document.createElement("div");
  m.className = "msg assistant";
  m.innerHTML = `<div class="avatar">🤖</div><div class="bubble">` +
    `<span class="think-intro"><span class="ti-label">🧠 thinking</span>` +
    `<span class="ti-dots"><i></i><i></i><i></i></span></span></div>`;
  log.appendChild(m);
  curBubble = m.querySelector(".bubble");
  curText = "";
  thinkEl = null; thinkBody = null; thinkLive = false; thinkLines = 0;
  narrEl = null; answerEl = null;
  introEl = curBubble.querySelector(".think-intro");
  introBuf = ""; introFlushed = false;
  introStart = Date.now();
  if (introTimer) clearTimeout(introTimer);
  introTimer = setTimeout(() => flushIntro(), THINK_MIN_MS + 50);
  scrollChat();
}

/* keep the 🧠 thinking animation at least THINK_MIN_MS, then release
   whatever text arrived early into the live-thinking block */
function flushIntro() {
  if (introFlushed) return;
  if (Date.now() - introStart < THINK_MIN_MS) {
    setTimeout(() => flushIntro(), THINK_MIN_MS + 50 - (Date.now() - introStart));
    return;
  }
  introFlushed = true;
  if (introTimer) { clearTimeout(introTimer); introTimer = null; }
  if (introEl) { introEl.remove(); introEl = null; }
  if (introBuf) {
    const b = introBuf; introBuf = "";
    routeToken(b);
  }
}

function ensureThink() {
  if (thinkEl && thinkLive) return thinkEl;
  thinkEl = document.createElement("div");
  thinkEl.className = "think-live";
  thinkEl.innerHTML = `<div class="think-toggle">🧠 thinking · <span class="think-count">0</span> lines (tap to view)</div><div class="think-body"></div>`;
  thinkBody = thinkEl.querySelector(".think-body");
  thinkEl.querySelector(".think-toggle").onclick = (e) => {
    e.stopPropagation();
    thinkEl.classList.toggle("open");
  };
  curBubble.insertBefore(thinkEl, curBubble.firstChild);
  thinkLive = true;
  return thinkEl;
}

function routeToken(t) {
  if (!curBubble) beginAssistantBubble();
  const hasTools = !!curBubble.querySelector(".tool-chip");
  if (!hasTools) {
    /* live reasoning BEFORE the first tool -> the thinking block */
    ensureThink();
    thinkBody.textContent += t;
    thinkLines = thinkBody.textContent.split("\n").length;
    const c = thinkEl.querySelector(".think-count");
    if (c) c.textContent = thinkLines;
    thinkEl.classList.add("streaming");
  } else {
    /* narration between tools -> the running answer area */
    if (!narrEl) {
      narrEl = document.createElement("div");
      narrEl.className = "narr";
      curBubble.appendChild(narrEl);
    }
    narrEl.textContent += t;
  }
  scrollChat();
}

function collapseThink() {
  if (thinkEl && thinkLive && !thinkEl.classList.contains("collapsed")) {
    thinkEl.classList.add("collapsed");
    thinkEl.classList.remove("streaming");
  }
}

function appendAgentToken(t) {
  if (!curBubble) beginAssistantBubble();
  curText += t;
  if (!introFlushed && Date.now() - introStart < THINK_MIN_MS) {
    introBuf += t;         /* hold: the 4s thinking animation plays first */
    return;
  }
  flushIntro();
  routeToken(t);
}

function onToolEvent(ev) {
  if (!curBubble) beginAssistantBubble();
  flushIntro();
  if (ev.phase === "start") {
    collapseThink();       /* reasoning hides (unhide = tap the chip) */
    const chip = document.createElement("span");
    chip.className = "tool-chip run";
    chip.dataset.toolId = ev.name + Math.random();
    chip.textContent = `⚙ ${ev.name} ${ev.args || ""}`;
    curBubble.appendChild(chip);
    scrollChat();
  } else {
    const chips = curBubble.querySelectorAll(".tool-chip.run");
    const chip = chips[chips.length - 1];
    if (chip) {
      chip.classList.remove("run");
      chip.classList.add(ev.ok ? "ok" : "err");
      chip.textContent = `${ev.ok ? "✓" : "✗"} ${ev.name} ${ev.args || ""}`;
      if (ev.result) {
        const res = document.createElement("span");
        res.className = "tool-res";
        res.textContent = ev.result;
        chip.appendChild(res);
      }
    }
  }
  scrollChat();
}

function finalizeAssistant(text, provider) {
  if (!curBubble) beginAssistantBubble();
  removeThink();
  flushIntro();
  collapseThink();
  if (text) {
    curText += (curText ? "\n\n" : "") + text;
    if (!answerEl) {
      answerEl = document.createElement("div");
      answerEl.className = "answer";
      curBubble.appendChild(answerEl);
    }
    answerEl.textContent = text;
  }
  if (!curText) {
    const i = document.createElement("i");
    i.textContent = "(no output)";
    curBubble.appendChild(i);
  }
  if (provider) {
    const p = document.createElement("div");
    p.className = "via";
    p.textContent = `via ${provider}`;
    curBubble.appendChild(p);
  }
  state.history.push({ role: "assistant", content: curText });
  scrollChat();
}
function endAssistantBubble() {
  if (introTimer) { clearTimeout(introTimer); introTimer = null; }
  curBubble = null; curText = "";
  thinkEl = null; thinkBody = null; thinkLive = false;
  narrEl = null; answerEl = null; introEl = null;
}
function scrollChat() {
  const log = $("chatLog");
  log.scrollTop = log.scrollHeight;
}
async function sendMessage(text) {
  if (!state.project || state.agentBusy) return;
  text = (text || "").trim();
  if (!text) return;
  const log = $("chatLog");
  const welcome = $("welcomeMsg");
  if (welcome) welcome.remove();
  const m = document.createElement("div");
  m.className = "msg user";
  m.innerHTML = `<div class="avatar">🧑</div><div class="bubble"></div>`;
  m.querySelector(".bubble").textContent = text;
  log.appendChild(m);
  state.history.push({ role: "user", content: text });
  $("chatText").value = "";
  autoGrow();
  scrollChat();
  try {
    await api("/api/agent/message", {
      method: "POST",
      body: { name: state.project, message: text, history: state.history.slice(0, -1) },
    });
  } catch (e) {
    toast(e.message, "err", 6000);
    state.agentBusy = false;
    setAgentPill("", "idle");
    $("btnSend").disabled = false;
  }
}
function autoGrow() {
  const ta = $("chatText");
  ta.style.height = "auto";
  ta.style.height = Math.min(ta.scrollHeight, 160) + "px";
}

/* ---------------- app info panel ---------------- */
const RISKY = { package: true };
function renderInfo(info) {
  state.info = info;
  if (!info) return;
  $("ai_appName").textContent = info.appName || "—";
  $("ai_appName2").textContent = info.appName || "—";
  $("ai_package").textContent = info.package || "—";
  $("ai_package2").textContent = info.package || "—";
  $("ai_versionName").textContent = info.versionName || "—";
  $("ai_versionCode").textContent = info.versionCode || "—";
  $("ai_minSdk").textContent = info.minSdk || "—";
  $("ai_targetSdk").textContent = info.targetSdk || "—";
  $("ai_perms").textContent = info.permissionCount ?? "—";
  const c = info.components || {};
  $("ai_comp").textContent = `${c.activities ?? "?"}A ${c.services ?? "?"}S ${c.receivers ?? "?"}R ${c.providers ?? "?"}P`;
  $("ai_smali").textContent = info.smaliFiles ?? "—";
  $("ai_apk").textContent = info.apkName ? `${info.apkName}${info.apkSizeHuman ? " · " + info.apkSizeHuman : ""}` : "—";
  $("ai_size").textContent = info.projectSizeHuman || "—";

  const icon = $("appIcon"), fb = $("appIconFallback");
  if (info.icon && state.project) {
    icon.src = `/api/icon?name=${encodeURIComponent(state.project)}&path=${encodeURIComponent(info.icon)}&v=${Date.now()}`;
    icon.onload = () => { icon.classList.remove("hidden"); fb.classList.add("hidden"); };
    icon.onerror = () => { icon.classList.add("hidden"); fb.classList.remove("hidden"); };
  } else {
    icon.classList.add("hidden"); fb.classList.remove("hidden");
  }

  const permBox = $("permBox"), permList = $("permList");
  if (info.permissions && info.permissions.length) {
    permBox.classList.remove("hidden");
    const DANGER = /ADMIN|SMS|CALL_LOG|CONTACTS|LOCATION|CAMERA|RECORD|READ_PHONE|WRITE_SETTINGS|SYSTEM_ALERT|INSTALL_PACKAGES|DELETE_PACKAGES|QUERY_ALL/;
    permList.innerHTML = info.permissions.map(p =>
      `<span class="perm ${DANGER.test(p) ? "danger" : ""}" title="${esc(p)}">${esc(p.replace(/^android\.permission\./, ""))}</span>`).join("");
  } else permBox.classList.add("hidden");

  if ($("welcomeProject")) $("welcomeProject").textContent = state.project;
}
function bindInfoEditing() {
  $("infoRows").addEventListener("dblclick", async (e) => {
    const row = e.target.closest(".irow");
    if (!row || row.classList.contains("static") || row.classList.contains("editing")) return;
    const field = row.dataset.field;
    const vEl = row.querySelector(".v");
    if (!vEl || row.querySelector("input")) return;
    const old = vEl.textContent;
    row.classList.add("editing");
    const wrap = document.createElement("span");
    wrap.className = "edit-line";
    wrap.innerHTML = `<input value=""><button class="save">✓</button><button class="cancel">✕</button>`;
    row.innerHTML = "";
    row.appendChild(wrap);
    const input = wrap.querySelector("input");
    input.value = old;
    input.focus();
    input.select();
    const cancel = () => { renderInfo(state.info); };
    wrap.querySelector(".cancel").onclick = cancel;
    const save = async () => {
      const val = input.value.trim();
      if (!val || val === old) return cancel();
      if (RISKY[field] && !(await confirmDialog(
        "Rename package?",
        `Changing the package name rewrites the manifest, the smali tree and every reference.<br><br>
         <b>${esc(old)}</b> → <b>${esc(val)}</b><br><br>
         A backup of the original value is kept. Continue?`))) return cancel();
      busy(true, `applying ${field}…`);
      try {
        const r = await api("/api/appinfo/edit", {
          method: "POST", body: { name: state.project, field, value: val },
        });
        renderInfo(r.info);
        toast(`${field} updated`, "ok");
        refreshTreeIfOpen();
      } catch (err) {
        toast(err.message, "err", 6000);
        renderInfo(state.info);
      } finally { busy(false); }
    };
    wrap.querySelector(".save").onclick = save;
    input.onkeydown = (ev) => {
      if (ev.key === "Enter") save();
      if (ev.key === "Escape") cancel();
    };
  });
}
async function refreshInfoIfOpen() {
  if (!state.project) return;
  try {
    const r = await api(`/api/appinfo?name=${encodeURIComponent(state.project)}`);
    renderInfo(r.info);
  } catch (_) { /* keep old */ }
}

/* ---------------- file tree ---------------- */
async function loadTree(path = "", container = null, depth = 0) {
  const r = await api(`/api/tree?name=${encodeURIComponent(state.project)}&path=${encodeURIComponent(path)}`);
  if (!container) {
    container = $("fileTree");
    container.innerHTML = "";
    if (!r.items.length) container.innerHTML = '<div class="tree-empty">empty project</div>';
  }
  for (const it of r.items) {
    const node = document.createElement("div");
    node.className = "tnode";
    const row = document.createElement("div");
    row.className = `trow ${it.type}`;
    row.title = it.path + (it.size != null ? ` (${fmtSize(it.size)})` : "");
    const isDir = it.type === "dir";
    row.innerHTML = `<span class="twist">${isDir ? "▶" : ""}</span>
      <span class="ico">${isDir ? "📁" : fileIcon(it.name)}</span>
      <span class="tname">${esc(it.name)}</span>`;
    node.appendChild(row);
    if (isDir) {
      const kids = document.createElement("div");
      kids.className = "tkids";
      node.appendChild(kids);
      row.onclick = async () => {
        const open = node.classList.contains("open");
        if (!open && !kids.dataset.loaded) {
          kids.dataset.loaded = "1";
          try { await loadTree(it.path, kids, depth + 1); }
          catch (e) { toast(e.message, "err"); }
        }
        node.classList.toggle("open", !open);
        row.querySelector(".twist").textContent = node.classList.contains("open") ? "▼" : "▶";
      };
    } else {
      row.onclick = () => openFile(it.path, row);
    }
    container.appendChild(node);
  }
}
function fileIcon(name) {
  const e = name.split(".").pop().toLowerCase();
  if (["png", "jpg", "jpeg", "webp", "gif", "ico"].includes(e)) return "🖼️";
  if (e === "xml") return "🧩";
  if (e === "smali") return "🧬";
  if (e === "json") return "🔧";
  if (e === "yml" || e === "yaml") return "⚙️";
  if (e === "apk") return "📱";
  if (["txt", "md", "version", "properties"].includes(e)) return "📄";
  return "📃";
}
async function refreshTreeIfOpen() {
  if (state.view === "app" && state.project) {
    try { await loadTree(); markActiveRow(); } catch (_) {}
  }
}
function markActiveRow() {
  document.querySelectorAll(".trow.active").forEach(r => r.classList.remove("active"));
  if (state.currentFile) {
    document.querySelectorAll(".trow").forEach(r => {
      if (r.title && r.title.startsWith(state.currentFile + " ") || r.title === state.currentFile)
        r.classList.add("active");
    });
  }
}

/* ---------------- editor ---------------- */
async function openFile(path, rowEl) {
  if (state.dirty && !(await confirmDialog("Unsaved changes", "You have unsaved edits in <b>" +
    esc(state.currentFile) + "</b>. Discard them?"))) return;
  busy(true, `opening ${path}…`);
  try {
    const r = await api(`/api/file?name=${encodeURIComponent(state.project)}&path=${encodeURIComponent(path)}`);
    const f = r.file;
    state.currentFile = path;
    state.fileData = f;
    state.dirty = false;
    $("dirtyFlag").classList.add("hidden");
    $("editorPath").textContent = path;
    document.querySelectorAll(".trow.active").forEach(x => x.classList.remove("active"));
    if (rowEl) rowEl.classList.add("active");

    const ta = $("editor"), bin = $("binaryView"), gut = $("gutter");
    $("btnSaveFile").classList.toggle("hidden", f.binary);
    $("btnRevert").classList.toggle("hidden", f.binary);
    $("btnDlFile").classList.remove("hidden");
    if (f.binary) {
      ta.classList.add("hidden"); gut.classList.add("hidden");
      bin.classList.remove("hidden");
      if (f.is_image && f.b64) {
        bin.innerHTML = `<img src="data:${f.mime};base64,${f.b64}" alt="${esc(path)}">
          <p class="muted small" style="margin-top:10px">image · ${fmtSize(f.size)}${f.truncated ? " · preview truncated" : ""}</p>`;
      } else {
        bin.innerHTML = `<pre>${esc(f.hex || "binary file — cannot display")}</pre>
          <p class="muted small" style="margin-top:10px">${f.mime} · ${fmtSize(f.size)}</p>`;
      }
      $("editorStatus").innerHTML = `<span>BINARY</span><span>${f.mime}</span><span>${fmtSize(f.size)}</span>`;
    } else {
      bin.classList.add("hidden");
      ta.classList.remove("hidden"); gut.classList.remove("hidden");
      ta.value = f.content;
      updateGutter();
      const lines = f.content.split("\n").length;
      $("editorStatus").innerHTML =
        `<span>UTF-8</span><span>${lines} lines</span><span>${fmtSize(f.size)}</span><span>${f.truncated ? "showing partial" : "full file"}</span>`;
      ta.scrollTop = 0; gutterScroll();
    }
  } catch (e) {
    toast(e.message, "err", 5000);
  } finally { busy(false); }
}
function updateGutter() {
  const ta = $("editor");
  const lines = ta.value.split("\n").length;
  let s = "";
  for (let i = 1; i <= lines; i++) s += i + "\n";
  $("gutter").textContent = s;
  gutterScroll();
}
function gutterScroll() {
  $("gutter").scrollTop = $("editor").scrollTop;
}
async function saveFile() {
  if (!state.currentFile || state.fileData?.binary) return;
  busy(true, "saving…");
  try {
    await api("/api/file", {
      method: "POST",
      body: { name: state.project, path: state.currentFile, content: $("editor").value },
    });
    state.dirty = false;
    $("dirtyFlag").classList.add("hidden");
    toast(`Saved ${state.currentFile}`, "ok");
    $("btnCheck").classList.remove("hidden");
  } catch (e) { toast(e.message, "err", 6000); }
  finally { busy(false); }
}

/* ---------------- issues drawer ---------------- */
function showIssues(issues) {
  const d = $("issuesDrawer"), list = $("issuesList");
  d.classList.remove("hidden");
  if (!issues || !issues.length) {
    list.innerHTML = `<div class="issues-empty">✅ No issues found — project looks healthy</div>`;
    return;
  }
  const errs = issues.filter(i => i.severity === "error").length;
  list.innerHTML = `<div class="issues-empty" style="color:${errs ? "var(--err)" : "var(--warn)"}">
      ${errs ? `❌ ${errs} error(s)` : "✅ 0 errors"} · ${issues.length - errs} warning(s)</div>` +
    issues.map((i, idx) => `
      <div class="issue ${i.severity}" data-idx="${idx}">
        <span class="sev">${i.severity.toUpperCase()}</span>
        <span class="ifile">${esc(i.file)}${i.line ? ":" + i.line : ""}</span>
        <span class="imsg">${esc(i.message)}</span>
      </div>`).join("");
  list.querySelectorAll(".issue").forEach(el => {
    el.onclick = async () => {
      const it = issues[+el.dataset.idx];
      if (it && it.file && !it.file.endsWith("/")) {
        switchView("app");
        try {
          // expand path segments
          const parts = it.file.split("/");
          let acc = "";
          for (let i = 0; i < parts.length - 1; i++) {
            acc = acc ? acc + "/" + parts[i] : parts[i];
            await expandDir(acc);
          }
          const row = [...document.querySelectorAll(".trow")].find(r => r.title.startsWith(it.file));
          openFile(it.file, row || null);
          if (it.line) setTimeout(() => gotoLine(it.line), 300);
        } catch (e) { toast(e.message, "err"); }
      }
    };
  });
}
async function expandDir(path) {
  const nodes = [...document.querySelectorAll(".tnode")];
  for (const n of nodes) {
    const row = n.querySelector(":scope > .trow");
    if (row && row.title && row.title.split(" ")[0] === path && !n.classList.contains("open")) {
      row.click();
      await new Promise(r => setTimeout(r, 120));
      return;
    }
  }
}
function gotoLine(n) {
  const ta = $("editor");
  const lines = ta.value.split("\n");
  let pos = 0;
  for (let i = 0; i < Math.min(n - 1, lines.length); i++) pos += lines[i].length + 1;
  ta.focus();
  ta.setSelectionRange(pos, pos + (lines[n - 1] || "").length);
  ta.scrollTop = Math.max(0, (n - 8) * 19);
  gutterScroll();
}

/* ---------------- check / build ---------------- */
async function runCheck() {
  if (!state.project) return;
  busy(true, "checking app for errors…");
  try {
    const r = await api("/api/check", { method: "POST", body: { name: state.project } });
    showIssues(r.issues);
    const errs = r.issues.filter(i => i.severity === "error").length;
    toast(r.passed ? "Check passed — no errors" : `Check found ${errs} error(s)`,
      r.passed ? "ok" : "err", 5000);
  } catch (e) { toast(e.message, "err", 6000); }
  finally { busy(false); }
}
async function runBuild() {
  if (!state.project) return;
  const go = await confirmDialog("Build APK",
    `Rebuild <b>${esc(state.project)}</b> with apktool and sign it (debug key)?<br><br>
     Output goes to <code>data/logs/build/</code>.`);
  if (!go) return;
  busy(true, "building APK…");
  $("btnBuild").disabled = true;
  try {
    const r = await api("/api/build", { method: "POST", body: { name: state.project, sign: true } });
    const name = r.apk.split(/[\\/]/).pop();
    toast(`Build ${r.signed ? "& signed" : ""}: ${name}`, "ok", 6000);
    if (r.signed || true) {
      const dl = await confirmDialog("Download APK",
        `Built: <code>${esc(name)}</code><br><br>Download it now?`);
      if (dl) window.location.href = `/api/download?kind=apk&path=${encodeURIComponent(r.apk)}`;
    }
  } catch (e) { toast(e.message, "err", 8000); }
  finally { busy(false); $("btnBuild").disabled = false; }
}

/* ---------------- project load flow ---------------- */
async function decompileAndOpen(apkPath, displayName) {
  busy(true, "decompiling with apktool…");
  try {
    const r = await api("/api/decompile", { method: "POST", body: { apk_path: apkPath } });
    await openProject(r.project);
    toast(`Decompiled: ${r.project}`, "ok");
  } catch (e) {
    toast(e.message, "err", 9000);
    logActivity({ level: "err", text: e.message, t: Date.now() / 1000 });
  } finally { busy(false); }
}
async function handleUpload(file) {
  if (!file) return;
  if (!file.name.toLowerCase().endsWith(".apk")) { toast("Please choose an .apk file", "err"); return; }
  busy(true, "uploading APK…");
  try {
    const fd = new FormData();
    fd.append("file", file);
    const r = await api("/api/upload", { method: "POST", body: fd });
    await decompileAndOpen(r.path, r.name);
  } catch (e) { toast(e.message, "err", 7000); }
  finally { busy(false); }
}
/* ---------------- phone (adb) pull ---------------- */
async function openPhoneModal() {
  openModal("modalPhone");
  $("phoneStatus").textContent = "checking adb & device…";
  try {
    const st = await api("/api/phone/status");
    if (st.error) { $("phoneStatus").textContent = st.error; return; }
    const d = (st.devices || []).find(x => x.state === "device");
    $("phoneStatus").textContent = d
      ? `✅ Phone connected: ${d.serial}` : st.error || "No device";
    if (d) await listPhonePackages();
  } catch (e) { $("phoneStatus").textContent = e.message; }
}
async function listPhonePackages() {
  const q = ($("phoneFilter").value || "").trim();
  $("phoneStatus").textContent = "reading installed apps from phone…";
  try {
    const r = await api(`/api/phone/packages?q=${encodeURIComponent(q)}`);
    if (r.error) { $("phoneStatus").textContent = r.error; return; }
    const sel = $("phonePackages");
    sel.innerHTML = "";
    (r.packages || []).forEach(p => {
      const o = document.createElement("option");
      o.value = p; o.textContent = p;
      sel.appendChild(o);
    });
    $("phoneStatus").textContent =
      `✅ ${(r.packages || []).length} apps found — select one below`;
  } catch (e) { $("phoneStatus").textContent = e.message; }
}
async function pullPhoneApk() {
  const pkg = $("phonePackages").value;
  if (!pkg) { toast("Select an app from the list first", "err"); return; }
  busy(true, `pulling ${pkg} from phone…`);
  try {
    const r = await api("/api/phone/pull", {
      method: "POST", body: { package: pkg },
    });
    closeModals();
    toast(`Pulled ${pkg} (${Math.round((r.bytes || 0) / 1048576)} MB) — decompiling…`, "ok");
    await decompileAndOpen(r.apk_path, pkg);
  } catch (e) {
    toast(e.message, "err", 9000);
    logActivity({ level: "err", text: e.message, t: Date.now() / 1000 });
  } finally { busy(false); }
}

async function openProject(name) {
  state.project = name;
  state.history = [];
  state.currentFile = null;
  state.dirty = false;
  const r = await api(`/api/project?name=${encodeURIComponent(name)}`);
  renderInfo(r.info);
  state.lastBuild = r.last_build;
  // reset file browser + editor for the new project
  $("fileTree").dataset.loaded = "";
  $("fileTree").innerHTML = '<div class="tree-empty">loading…</div>';
  $("editor").value = "";
  $("gutter").textContent = "";
  $("editorPath").textContent = "Select a file";
  $("editorStatus").textContent = "ready";
  $("dirtyFlag").classList.add("hidden");
  $("issuesDrawer").classList.add("hidden");
  $("btnSaveFile").classList.add("hidden");
  $("btnRevert").classList.add("hidden");
  $("btnDlFile").classList.add("hidden");
  $("projectChip").classList.remove("hidden");
  $("projectChipName").textContent = name;
  $("btnCheck").classList.remove("hidden");
  $("btnBuild").classList.remove("hidden");
  $("viewHome").classList.add("hidden");
  $("sidebar").classList.remove("hidden");
  logActivity({ level: "ok", text: `Opened project: ${name}`, t: Date.now() / 1000 });
  switchView("agent");
  // reset chat
  $("chatLog").innerHTML = `
    <div class="msg assistant" id="welcomeMsg">
      <div class="avatar">🤖</div>
      <div class="bubble">
        <b>Agent online.</b> I have full access to <span id="welcomeProject">${esc(name)}</span> —
        manifest, smali, resources, everything. Tell me what to change:
        <div class="suggestions" id="suggestions">
          <button class="sugg">Show app info &amp; permissions</button>
          <button class="sugg">Scan for errors</button>
          <button class="sugg">Rebrand: change app name to "MyApp"</button>
          <button class="sugg">Bump version to 9.9.9</button>
          <button class="sugg">What does this app do? Summarize it.</button>
          <button class="sugg">Clean junk files &amp; rebuild the APK</button>
        </div>
      </div>
    </div>`;
  bindSuggestions();
  setAgentPill("", "idle");
}
function closeProject() {
  state.project = null;
  state.info = null;
  state.history = [];
  $("projectChip").classList.add("hidden");
  $("btnCheck").classList.add("hidden");
  $("btnBuild").classList.add("hidden");
  $("sidebar").classList.add("hidden");
  $("viewAgent").classList.add("hidden");
  $("viewApp").classList.add("hidden");
  $("viewHome").classList.remove("hidden");
  loadRecent();
}

/* ---------------- views / tabs ---------------- */
function switchView(v) {
  state.view = v;
  $("tabAgent").classList.toggle("active", v === "agent");
  $("tabApp").classList.toggle("active", v === "app");
  $("viewAgent").classList.toggle("hidden", v !== "agent" || !state.project);
  $("viewApp").classList.toggle("hidden", v !== "app" || !state.project);
  $("viewHome").classList.toggle("hidden", !!state.project);
  if (v === "app" && state.project) {
    if (!$("fileTree").dataset.loaded) {
      $("fileTree").dataset.loaded = "1";
      loadTree().catch(e => toast(e.message, "err"));
    }
    if (state.currentFile) markActiveRow();
  }
  if (v === "agent") scrollChat();
}

/* ---------------- preflight / system check ---------------- */
function renderChecks(checks) {
  const counts = checks.counts || {};
  let html = `<div class="check-summary">
      <span class="pass">✅ ${counts.pass || 0} pass</span>
      <span class="warn">⚠️ ${counts.warn || 0} warn</span>
      <span class="fail">❌ ${counts.fail || 0} fail</span>
      <span style="margin-left:auto;color:var(--muted)">overall: ${esc(checks.overall)}</span>
    </div>`;
  for (const g of checks.groups || []) {
    html += `<div class="check-group"><h4>${esc(g.title)}</h4>`;
    for (const it of g.items || []) {
      const st = it.status === "pass" ? "✓" : it.status === "warn" ? "!" : "✕";
      html += `<div class="check-item ${it.status}">
        <span class="st">${st}</span>
        <span class="cn">${esc(it.name)}</span>
        <span class="cd">${esc(it.detail || "")}</span>
        ${it.fix ? `<span class="cfix">💡 ${esc(it.fix)}</span>` : ""}
      </div>`;
    }
    html += `</div>`;
  }
  $("sysBody").innerHTML = html;
}
async function runPreflight(show = true) {
  if (show) {
    openModal("modalSys");
    $("sysBody").innerHTML = `<div style="display:flex;gap:10px;align-items:center"><div class="spinner"></div> Scanning disks, tools, network…</div>`;
  }
  try {
    const r = await api("/api/preflight");
    if (show) renderChecks(r.checks);
    const fails = (r.checks.counts || {}).fail || 0;
    const warns = (r.checks.counts || {}).warn || 0;
    $("statusLine").textContent = fails ? `${fails} issue(s) need attention` :
      warns ? `ready · ${warns} warning(s)` : "all systems green";
    $("statusLine").className = "brand-sub " + (fails ? "err" : "ok");
    return r.checks;
  } catch (e) {
    if (show) $("sysBody").innerHTML = `<div style="color:var(--err)">${esc(e.message)}</div>`;
    $("statusLine").textContent = "check failed";
    $("statusLine").className = "brand-sub err";
    return null;
  }
}

/* ---------------- settings ---------------- */
function providerCard(p, idx) {
  const isGoogle = p.type === "google";
  const isMain = p.id === (state.settings && state.settings.active_provider);
  return `
  <div class="provider-card ${p.enabled ? "enabled" : ""} ${isMain ? "main" : ""}" data-id="${esc(p.id)}" data-idx="${idx}">
    <div class="pc-head">
      <span class="pc-dot"></span>
      <span class="pc-name">${esc(p.label || p.id)}</span>
      <span class="pc-type">${isMain ? "★ MAIN · " : ""}${esc(p.type)} · ${esc(p.model || "no model")}</span>
      <span class="pc-acts">
        <button class="mini-btn pc-star" title="Set as MAIN provider (tried first)" onclick="event.stopPropagation()">${isMain ? "★ main" : "☆ main"}</button>
        <label class="switch" title="Enable" onclick="event.stopPropagation()">
          <input type="checkbox" class="pc-enabled" ${p.enabled ? "checked" : ""}><span></span>
        </label>
        <button class="mini-btn pc-up" title="Raise priority" onclick="event.stopPropagation()">▲</button>
        <button class="mini-btn pc-down" title="Lower priority" onclick="event.stopPropagation()">▼</button>
        <button class="mini-btn pc-test" onclick="event.stopPropagation()">⚡ test</button>
        <button class="mini-btn pc-del" title="Remove provider" onclick="event.stopPropagation()">🗑</button>
      </span>
    </div>
    <div class="pc-body">
      <div class="field full"><label>Base URL</label><input class="f-base" value="${esc(p.base_url || "")}" placeholder="${isGoogle ? "https://generativelanguage.googleapis.com/v1beta" : "https://api.openai.com/v1"}"></div>
      <div class="field full"><label>API key ${p.api_key_set ? `<span style="color:var(--ok)">(${esc(p.api_key_masked || "saved")} — leave blank to keep)</span>` : ""}</label>
        <input class="f-key" type="password" value="" placeholder="${p.api_key_set ? "•••••••• (unchanged)" : "sk-... / nvapi-..."}" autocomplete="off"></div>
      <div class="field"><label>Model</label><input class="f-model" value="${esc(p.model || "")}" placeholder="model id"></div>
      <div class="field"><label>Max tokens</label><input class="f-tokens" type="number" value="${p.max_tokens ?? 4096}"></div>
      <div class="field"><label>Temperature</label><input class="f-temp" type="number" step="0.05" min="0" max="2" value="${p.temperature ?? 0.7}"></div>
      <div class="field"><label>Top-p</label><input class="f-topp" type="number" step="0.01" min="0" max="1" value="${p.top_p ?? 0.95}"></div>
      <div class="field"><label>Seed (blank = random)</label><input class="f-seed" type="number" value="${p.seed ?? ""}"></div>
      <div class="field"><label>Type</label>
        <select class="f-type">
          <option value="openai" ${p.type === "openai" ? "selected" : ""}>OpenAI-compatible</option>
          <option value="google" ${p.type === "google" ? "selected" : ""}>Google Gemini</option>
        </select>
      </div>
    </div>
  </div>`;
}
function renderSettings() {
  const s = state.settings;
  $("setFallback").checked = !!s.fallback_enabled;
  const list = $("providerList");
  list.innerHTML = s.providers.map((p, i) => providerCard(p, i)).join("");
  list.querySelectorAll(".provider-card").forEach(card => {
    card.querySelector(".pc-head").onclick = () => card.classList.toggle("enabled");
    card.querySelector(".pc-up").onclick = () => moveProvider(card.dataset.idx, -1);
    card.querySelector(".pc-down").onclick = () => moveProvider(card.dataset.idx, 1);
    card.querySelector(".pc-star").onclick = () => {
      state.settings.active_provider = card.dataset.id;
      const en = card.querySelector(".pc-enabled");
      if (en) en.checked = true;
      renderSettings();
      toast(`Main provider: ${card.dataset.id}`, "ok", 2200);
    };
    card.querySelector(".pc-del").onclick = () => {
      const cards = list.querySelectorAll(".provider-card");
      if (cards.length <= 1) { toast("Keep at least one provider", "warn"); return; }
      const wasMain = state.settings.active_provider === card.dataset.id;
      card.remove();
      if (wasMain) {
        const first = list.querySelector(".provider-card");
        if (first) state.settings.active_provider = first.dataset.id;
      }
      renderSettings();
    };
    card.querySelector(".pc-test").onclick = async () => {
      const cfg = readProviderCard(card);
      const btn = card.querySelector(".pc-test");
      btn.textContent = "…"; btn.disabled = true;
      try {
        const r = await api("/api/settings/test", { method: "POST", body: { provider: cfg } });
        toast(r.success ? `✅ ${cfg.label}: ${r.message}` : `❌ ${r.message}`,
          r.success ? "ok" : "err", 7000);
      } catch (e) { toast(e.message, "err"); }
      finally { btn.textContent = "⚡ test"; btn.disabled = false; }
    };
  });
}
function readProviderCard(card) {
  const seedV = card.querySelector(".f-seed").value;
  return {
    id: card.dataset.id,
    label: card.querySelector(".pc-name").textContent,
    type: card.querySelector(".f-type").value,
    enabled: card.querySelector(".pc-enabled").checked,
    base_url: card.querySelector(".f-base").value.trim(),
    api_key: card.querySelector(".f-key").value,
    model: card.querySelector(".f-model").value.trim(),
    max_tokens: parseInt(card.querySelector(".f-tokens").value) || 4096,
    temperature: parseFloat(card.querySelector(".f-temp").value) || 0,
    top_p: parseFloat(card.querySelector(".f-topp").value) || 0.95,
    seed: seedV === "" ? null : parseInt(seedV),
    stream: true,
  };
}
function moveProvider(idx, dir) {
  const arr = state.settings.providers;
  idx = +idx;
  const j = idx + dir;
  if (j < 0 || j >= arr.length) return;
  [arr[idx], arr[j]] = [arr[j], arr[idx]];
  renderSettings();
}
async function saveSettings() {
  const cards = [...$("providerList").querySelectorAll(".provider-card")];
  const providers = cards.map(readProviderCard);
  state.settings.providers = providers;
  state.settings.fallback_enabled = $("setFallback").checked;
  // keep the ★ main choice; only fall back if it no longer exists
  const ids = providers.map(p => p.id);
  if (!ids.includes(state.settings.active_provider)) {
    const fe = providers.find(p => p.enabled && p.api_key) || providers[0];
    if (fe) state.settings.active_provider = fe.id;
  }
  try {
    const r = await api("/api/settings", { method: "POST", body: { settings: state.settings } });
    // reload masked version for UI
    await loadSettings();
    closeModals();
    toast("Settings saved", "ok");
    runPreflight(false);
  } catch (e) { toast(e.message, "err", 6000); }
}
async function loadSettings() {
  const r = await api("/api/settings");
  state.settings = r.settings;
  if (r.signing && r.signing.detail) {
    const el = $("signingText");
    if (el) el.textContent = r.signing.detail;
  }
}

/* ---------------- recent projects ---------------- */
async function loadRecent() {
  try {
    const r = await api("/api/projects");
    const box = $("recentBox"), list = $("recentList");
    if (!r.projects.length) { box.classList.add("hidden"); return; }
    box.classList.remove("hidden");
    list.innerHTML = r.projects.map(p =>
      `<div class="recent-item" data-name="${esc(p.name)}">📱 ${esc(p.name)}
        <span style="color:var(--faint)">${esc(p.decompiled_at || "")}</span></div>`).join("");
    list.querySelectorAll(".recent-item").forEach(el => {
      el.onclick = () => openProject(el.dataset.name)
        .then(() => toast(`Opened ${el.dataset.name}`, "ok"))
        .catch(e => toast(e.message, "err"));
    });
  } catch (_) { /* ignore */ }
}

/* ---------------- suggestions ---------------- */
function bindSuggestions() {
  document.querySelectorAll(".sugg").forEach(b => {
    b.onclick = () => sendMessage(b.textContent);
  });
}

/* ---------------- wiring ---------------- */
function wire() {
  // tabs
  $("tabAgent").onclick = () => state.project && switchView("agent");
  $("tabApp").onclick = () => state.project && switchView("app");
  $("btnCloseProject").onclick = closeProject;
  $("btnNewApk").onclick = () => { closeModals(); $("viewHome").classList.remove("hidden");
    $("viewAgent").classList.add("hidden"); $("viewApp").classList.add("hidden");
    state.project && closeProject(); };

  // phone (adb) pull
  $("btnPhone").onclick = openPhoneModal;
  $("btnPhoneRefresh").onclick = openPhoneModal;
  $("btnPhoneList").onclick = listPhonePackages;
  $("btnPhonePull").onclick = pullPhoneApk;
  $("phoneFilter").onkeydown = (e) => { if (e.key === "Enter") listPhonePackages(); };

  // dropzone
  const dz = $("dropzone");
  $("btnBrowse").onclick = (e) => { e.stopPropagation(); $("fileInput").click(); };
  dz.onclick = () => $("fileInput").click();
  $("fileInput").onchange = (e) => handleUpload(e.target.files[0]);
  dz.addEventListener("dragover", (e) => { e.preventDefault(); dz.classList.add("drag"); });
  dz.addEventListener("dragleave", () => dz.classList.remove("drag"));
  dz.addEventListener("drop", (e) => {
    e.preventDefault(); dz.classList.remove("drag");
    handleUpload(e.dataTransfer.files[0]);
  });
  $("btnPath").onclick = (e) => { e.stopPropagation(); $("pathInput").value = ""; $("pathErr").textContent = ""; openModal("modalPath"); };
  $("btnPathOpen").onclick = async () => {
    const p = $("pathInput").value.trim();
    if (!p) return;
    try {
      const r = await api("/api/open_path", { method: "POST", body: { path: p } });
      closeModals();
      await decompileAndOpen(r.path, r.name);
    } catch (e) { $("pathErr").textContent = e.message; }
  };

  // chat
  $("btnSend").onclick = () => sendMessage($("chatText").value);
  $("chatText").addEventListener("input", autoGrow);
  $("chatText").addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); sendMessage($("chatText").value); }
  });
  $("btnStop").onclick = async () => {
    try { await api("/api/agent/stop", { method: "POST", body: {} }); } catch (_) {}
  };

  // editor
  $("editor").addEventListener("input", () => {
    state.dirty = true;
    $("dirtyFlag").classList.remove("hidden");
    updateGutter();
  });
  $("editor").addEventListener("scroll", gutterScroll);
  $("editor").addEventListener("keydown", (e) => {
    if (e.key === "Tab") {
      e.preventDefault();
      const ta = e.target, s = ta.selectionStart;
      ta.value = ta.value.slice(0, s) + "    " + ta.value.slice(ta.selectionEnd);
      ta.selectionStart = ta.selectionEnd = s + 4;
      state.dirty = true; $("dirtyFlag").classList.remove("hidden"); updateGutter();
    }
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "s") { e.preventDefault(); saveFile(); }
  });
  $("btnSaveFile").onclick = saveFile;
  $("btnRevert").onclick = () => state.currentFile && openFile(state.currentFile, null);
  $("btnDlFile").onclick = () => {
    if (!state.currentFile) return;
    window.location.href = `/api/download?name=${encodeURIComponent(state.project)}&path=${encodeURIComponent(state.currentFile)}`;
  };
  $("btnTreeRefresh").onclick = () => {
    $("fileTree").dataset.loaded = "1";
    loadTree().then(markActiveRow).catch(e => toast(e.message, "err"));
  };

  // header actions
  $("btnCheck").onclick = runCheck;
  $("btnBuild").onclick = runBuild;
  $("btnSysCheck").onclick = () => runPreflight(true);
  $("btnTheme").onclick = () => {
    const on = document.documentElement.classList.toggle("light");
    try { localStorage.setItem("aas_theme", on ? "light" : "dark"); } catch (_) {}
    $("btnTheme").textContent = on ? "🌙" : "☀️";
  };
  $("btnSysRerun").onclick = () => runPreflight(true);
  $("btnSysFix").onclick = async () => {
    const b = $("btnSysFix"); b.disabled = true; b.textContent = "⏳ fixing…";
    try {
      const r = await api("/api/preflight/fix", { method: "POST", body: {} });
      toast(r.message, r.done.length ? "ok" : "warn");
      await runPreflight(true);
    } catch (e) { toast(e.message, "err"); }
    finally { b.disabled = false; b.textContent = "🛠 Auto-fix"; }
  };

  // issues
  $("btnIssuesClose").onclick = () => $("issuesDrawer").classList.add("hidden");

  // gear / settings
  $("gearBtn").onclick = async () => {
    busy(true, "loading settings…");
    try { await loadSettings(); renderSettings(); openModal("modalSettings"); }
    catch (e) { toast(e.message, "err"); }
    finally { busy(false); }
  };
  $("btnSettingsSave").onclick = saveSettings;
  $("btnAddProvider").onclick = () => {
    const n = state.settings.providers.length + 1;
    state.settings.providers.push({
      id: "custom_" + Date.now(), label: "Custom " + n, type: "openai",
      enabled: true, base_url: "", api_key: "", model: "",
      max_tokens: 4096, temperature: 0.7, top_p: 0.95, seed: null,
      stream: true, api_key_set: false,
    });
    renderSettings();
    const list = $("providerList");
    list.scrollTop = list.scrollHeight;
    toast("Provider added — fill Base URL, API key, model", "info");
  };
  $("btnSettingsTest").onclick = async () => {
    const s = state.settings;
    const card = $("providerList").querySelector(`.provider-card[data-id="${CSS.escape(s.active_provider || "nvidia")}"]`)
      || $("providerList").querySelector(".provider-card");
    if (!card) return;
    const cfg = readProviderCard(card);
    const btn = $("btnSettingsTest"); btn.disabled = true; btn.textContent = "⏳ testing…";
    try {
      const r = await api("/api/settings/test", { method: "POST", body: { provider: cfg } });
      toast(r.success ? `✅ ${r.message}` : `❌ ${r.message}`, r.success ? "ok" : "err", 7000);
    } catch (e) { toast(e.message, "err"); }
    finally { btn.disabled = false; btn.textContent = "⚡ Test active"; }
  };

  // keyboard shortcuts
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") closeModals();
  });

  // status line → open system check
  $("statusLine").style.cursor = "pointer";
  $("statusLine").title = "Click to view the system check";
  $("statusLine").onclick = () => runPreflight(true);

  bindInfoEditing();
  bindSuggestions();
}

/* ---------------- boot ---------------- */
async function boot() {
  wire();
  connectSSE();
  try {
    if (localStorage.getItem("aas_theme") === "light") {
      document.documentElement.classList.add("light");
      $("btnTheme").textContent = "🌙";
    }
  } catch (_) {}
  setAgentPill("", "idle");
  await loadRecent();
  await loadSettings().catch(() => {});
  const checks = await runPreflight(false);
  // first-run: show system check automatically
  let firstRun = true;
  try { firstRun = localStorage.getItem("aas_seen") !== "1"; } catch (_) {}
  if (firstRun) {
    await runPreflight(true);
    try { localStorage.setItem("aas_seen", "1"); } catch (_) {}
  } else if (checks && checks.overall === "fail") {
    runPreflight(true);
  }
  $("statusLine").textContent = checks ?
    (((checks.counts || {}).fail) ? `${checks.counts.fail} issue(s) need attention` : "ready") : "ready";
}
document.addEventListener("DOMContentLoaded", boot);
