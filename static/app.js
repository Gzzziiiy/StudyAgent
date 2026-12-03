"use strict";

const els = {
  chat: document.getElementById("chat"),
  welcome: document.getElementById("welcome"),
  input: document.getElementById("message-input"),
  form: document.getElementById("composer"),
  send: document.getElementById("send-btn"),
  pending: document.getElementById("pending-wrap"),
  tracePanel: document.getElementById("trace-panel"),
  traceList: document.getElementById("trace-list"),
  traceEmpty: document.getElementById("trace-empty"),
  traceToggle: document.getElementById("trace-toggle"),
  traceClose: document.getElementById("trace-close"),
  reset: document.getElementById("reset-btn"),
  banner: document.getElementById("config-banner"),
  badge: document.getElementById("configured-badge"),
  modelDot: document.getElementById("model-dot"),
  modelLabel: document.getElementById("model-label"),
  dbStats: document.getElementById("db-stats"),
  quickList: document.getElementById("quick-list"),
  toast: document.getElementById("toast"),
  unconfirmed: document.getElementById("unconfirmed-writes"),
  mCalls: document.getElementById("m-calls"),
  mWrites: document.getElementById("m-writes"),
  mUnconfirmed: document.getElementById("m-unconfirmed"),
};

let busy = false;
let boot = null;
let lastPending = [];

function escapeHtml(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

function inlineMarkdown(line) {
  return line
    .replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>")
    .replace(/`([^`]+)`/g, "<code>$1</code>");
}

function tableCells(line) {
  let value = line.trim();
  if (value.startsWith("|")) value = value.slice(1);
  if (value.endsWith("|")) value = value.slice(0, -1);
  return value.split("|").map((cell) => cell.trim());
}

function renderText(text) {
  const lines = escapeHtml(text).split(/\r?\n/);
  let html = "";
  let inList = false;
  let listTag = "ul";
  const closeList = () => {
    if (inList) {
      html += `</${listTag}>`;
      inList = false;
    }
  };

  for (let i = 0; i < lines.length; i += 1) {
    const line = lines[i].trimEnd();

    // GitHub 风格表格：表头 | 分隔行 | 数据行
    if (
      line.includes("|") &&
      i + 1 < lines.length &&
      /^\s*\|?[\s:|-]+\|?\s*$/.test(lines[i + 1]) &&
      lines[i + 1].includes("-")
    ) {
      closeList();
      const headers = tableCells(line);
      const rows = [];
      let j = i + 2;
      while (j < lines.length && lines[j].includes("|") && lines[j].trim()) {
        rows.push(tableCells(lines[j]));
        j += 1;
      }
      html += '<div class="table-wrap"><table><thead><tr>';
      for (const header of headers) html += `<th>${inlineMarkdown(header)}</th>`;
      html += "</tr></thead><tbody>";
      for (const row of rows) {
        html += "<tr>";
        for (let k = 0; k < headers.length; k += 1) {
          html += `<td>${inlineMarkdown(row[k] || "")}</td>`;
        }
        html += "</tr>";
      }
      html += "</tbody></table></div>";
      i = j - 1;
      continue;
    }

    if (/^\s*[-•]\s+/.test(line)) {
      if (!inList || listTag !== "ul") {
        closeList();
        html += "<ul>";
        inList = true;
        listTag = "ul";
      }
      html += `<li>${inlineMarkdown(line.replace(/^\s*[-•]\s+/, ""))}</li>`;
      continue;
    }
    if (/^\s*\d+[.)]\s+/.test(line)) {
      if (!inList || listTag !== "ol") {
        closeList();
        html += "<ol>";
        inList = true;
        listTag = "ol";
      }
      html += `<li>${inlineMarkdown(line.replace(/^\s*\d+[.)]\s+/, ""))}</li>`;
      continue;
    }

    closeList();
    if (/^#{1,4}\s+/.test(line)) {
      const heading = line.replace(/^#{1,4}\s+/, "");
      html += `<div class="msg-heading">${inlineMarkdown(heading)}</div>`;
    } else if (line.trim()) {
      html += `<p>${inlineMarkdown(line)}</p>`;
    }
  }
  closeList();
  return html || "<p></p>";
}

function nowTime(iso) {
  if (!iso) return "";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "";
  return d.toLocaleTimeString("zh-CN", { hour12: false });
}

function scrollBottom() {
  requestAnimationFrame(() => {
    els.chat.scrollTop = els.chat.scrollHeight;
  });
}

function hideWelcome() {
  if (els.welcome) els.welcome.hidden = true;
}

function appendMessage(role, content, options = {}) {
  hideWelcome();
  const wrap = document.createElement("div");
  wrap.className = `message ${role}${options.error ? " error" : ""}`;

  const avatar = document.createElement("div");
  avatar.className = "avatar";
  avatar.textContent = role === "user" ? "ME" : "AI";

  const bubble = document.createElement("div");
  bubble.className = "bubble";
  bubble.innerHTML = renderText(content);

  wrap.append(avatar, bubble);
  els.chat.append(wrap);
  scrollBottom();
  return wrap;
}

function appendTyping() {
  hideWelcome();
  const wrap = document.createElement("div");
  wrap.className = "message assistant";
  wrap.id = "typing-message";
  const avatar = document.createElement("div");
  avatar.className = "avatar";
  avatar.textContent = "AI";
  const bubble = document.createElement("div");
  bubble.className = "bubble";
  bubble.innerHTML = '<span class="typing"><i></i><i></i><i></i></span><span class="muted-text"> 正在选择工具或组织回答…</span>';
  wrap.append(avatar, bubble);
  els.chat.append(wrap);
  scrollBottom();
}

function removeTyping() {
  document.getElementById("typing-message")?.remove();
}

function toast(message) {
  els.toast.textContent = message;
  els.toast.classList.add("show");
  clearTimeout(toast._timer);
  toast._timer = setTimeout(() => els.toast.classList.remove("show"), 2400);
}

function setBusy(value) {
  busy = value;
  els.send.disabled = value;
  els.input.disabled = value;
}

async function api(path, body) {
  const response = await fetch(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body || {}),
  });
  let data;
  try {
    data = await response.json();
  } catch {
    data = { ok: false, error: `服务器返回异常（HTTP ${response.status}）` };
  }
  if (!response.ok || data.ok === false) {
    const error = new Error(data.error || `请求失败（HTTP ${response.status}）`);
    error.code = data.code;
    throw error;
  }
  return data;
}

async function sendMessage(text) {
  const message = String(text || "").trim();
  if (!message || busy) return;
  appendMessage("user", message);
  els.input.value = "";
  setBusy(true);
  appendTyping();
  try {
    const data = await api("/api/chat", { message });
    removeTyping();
    appendMessage("assistant", data.answer || "（无回答）");
    applyState(data);
  } catch (error) {
    removeTyping();
    appendMessage("assistant", error.message, { error: true });
    if (error.code === "not_configured") {
      els.banner.hidden = false;
    }
  } finally {
    setBusy(false);
    els.input.focus();
  }
}

function applyState(data) {
  lastPending = data.pending || [];
  renderPending(lastPending);
  if (data.trace) renderTrace(data.trace);
  if (data.metrics) renderMetrics(data.metrics);
  if (data.stats) {
    els.dbStats.textContent = `${data.stats.assignments} 作业 · ${data.stats.tasks} 待办`;
  }
  refreshPendingView();
}

function refreshPendingView() {
  // 使确认按钮只在确实存在服务端 pending 时出现
  if (!lastPending.length) els.pending.hidden = true;
}

function priorityClass(priority) {
  if (priority === "高") return "high";
  if (priority === "低") return "low";
  return "mid";
}

function renderPending(pending) {
  els.pending.replaceChildren();
  lastPending = pending || [];
  if (!lastPending.length) {
    els.pending.hidden = true;
    return;
  }
  els.pending.hidden = false;

  const card = document.createElement("div");
  card.className = "pending-card";

  const head = document.createElement("div");
  head.className = "pending-head";
  const headText = document.createElement("div");
  const kicker = document.createElement("div");
  kicker.className = "pending-kicker";
  kicker.textContent = "CONFIRMATION REQUIRED";
  const title = document.createElement("h3");
  title.textContent = "待确认创建";
  const desc = document.createElement("p");
  desc.textContent = "以下任务只是草稿，尚未写入数据库。确认后才由后端逐项调用真实写入。";
  headText.append(kicker, title, desc);
  const count = document.createElement("span");
  count.className = "pending-count";
  count.textContent = `${lastPending.length} 项`;
  head.append(headText, count);

  const items = document.createElement("div");
  items.className = "pending-items";
  for (const item of lastPending) {
    const task = item.task || {};
    const row = document.createElement("div");
    row.className = "pending-item";
    const t = document.createElement("div");
    t.className = "pending-title";
    t.textContent = task.title || "（无标题）";
    const c = document.createElement("div");
    c.className = "pending-meta";
    c.textContent = task.course || "";
    const d = document.createElement("div");
    d.className = "pending-meta";
    d.textContent = task.due_at || "";
    const p = document.createElement("span");
    p.className = `pill priority-pill ${priorityClass(task.priority)}`;
    p.textContent = task.priority || "";
    row.append(t, c, d, p);
    items.append(row);
  }

  const actions = document.createElement("div");
  actions.className = "pending-actions";
  const reject = document.createElement("button");
  reject.type = "button";
  reject.className = "btn btn-reject";
  reject.textContent = "取消";
  reject.addEventListener("click", () => resolvePending("reject", reject));
  const confirm = document.createElement("button");
  confirm.type = "button";
  confirm.className = "btn btn-confirm";
  confirm.textContent = `确认创建（${lastPending.length} 项）`;
  confirm.addEventListener("click", () => resolvePending("confirm", confirm));
  actions.append(reject, confirm);

  card.append(head, items, actions);
  els.pending.append(card);
}

async function resolvePending(decision, button) {
  if (busy) return;
  const buttons = els.pending.querySelectorAll("button");
  buttons.forEach((b) => (b.disabled = true));
  setBusy(true);
  appendTyping();
  try {
    const data = await api("/api/confirm", { decision });
    removeTyping();
    appendMessage("user", decision === "confirm" ? "确认创建" : "取消创建");
    appendMessage("assistant", data.answer || "处理完成");
    applyState(data);
  } catch (error) {
    removeTyping();
    appendMessage("assistant", error.message, { error: true });
    buttons.forEach((b) => (b.disabled = false));
  } finally {
    setBusy(false);
    els.input.focus();
  }
}

function renderMetrics(metrics) {
  if (!metrics) return;
  const calls = metrics.tool_calls ?? 0;
  const writes = metrics.confirmed_writes ?? 0;
  const unsafe = metrics.unconfirmed_writes ?? 0;
  els.mCalls.textContent = calls;
  els.mWrites.textContent = writes;
  els.mUnconfirmed.textContent = unsafe;
  els.unconfirmed.textContent = unsafe;
}

function statusLabel(status) {
  return {
    success: "SUCCESS",
    awaiting_confirmation: "PENDING",
    error: "ERROR",
    rejected: "REJECTED",
    confirmed: "CONFIRMED",
  }[status] || String(status || "UNKNOWN").toUpperCase();
}

function renderTrace(trace) {
  const items = trace || [];
  els.traceList.replaceChildren();
  els.traceEmpty.hidden = items.length > 0;
  if (!items.length) return;
  for (const item of [...items].reverse()) {
    const card = document.createElement("div");
    card.className = "trace-item";

    const top = document.createElement("div");
    top.className = "trace-top";
    const name = document.createElement("span");
    name.className = "trace-name";
    name.textContent = item.tool_name;
    const status = document.createElement("span");
    status.className = `trace-status ${item.status || ""}`;
    status.textContent = statusLabel(item.status);
    top.append(name, status);

    const meta = document.createElement("div");
    meta.className = "trace-meta";
    const time = document.createElement("span");
    time.textContent = nowTime(item.started_at);
    const duration = document.createElement("span");
    duration.textContent = `${item.duration_ms ?? 0} ms`;
    const source = document.createElement("span");
    source.textContent = item.source || "model";
    meta.append(time, duration, source);

    const details = document.createElement("details");
    const summary = document.createElement("summary");
    summary.textContent = "参数与结果";
    const pre = document.createElement("pre");
    pre.textContent = JSON.stringify(
      { arguments: item.arguments, result: item.result, error: item.error },
      null,
      2
    );
    details.append(summary, pre);

    card.append(top, meta, details);
    els.traceList.append(card);
  }
}

function toggleTrace(force) {
  const open = typeof force === "boolean" ? force : !els.tracePanel.classList.contains("open");
  els.tracePanel.classList.toggle("open", open);
  els.traceToggle.setAttribute("aria-expanded", open ? "true" : "false");
}

async function loadBootstrap() {
  try {
    const response = await fetch("/api/bootstrap");
    const data = await response.json();
    boot = data;
    els.modelLabel.textContent = String(data.provider || "").replace("（Anthropic 兼容）", "");
    els.modelLabel.title = data.provider;
    els.modelDot.classList.toggle("live", Boolean(data.configured));
    els.dbStats.textContent = `${data.stats.assignments} 作业 · ${data.stats.tasks} 待办`;
    els.banner.hidden = Boolean(data.configured);
    els.badge.textContent = data.configured ? "模型已配置" : "需要配置 API Key";
    els.badge.classList.toggle("ok", Boolean(data.configured));
    els.badge.classList.toggle("warn", !data.configured);

    if (data.session?.messages?.length) {
      hideWelcome();
      for (const message of data.session.messages) {
        appendMessage(message.role === "user" ? "user" : "assistant", message.content);
      }
    }
    renderPending(data.session?.pending || []);
    if (data.session?.trace) renderTrace(data.session.trace);
    renderMetrics(data.metrics);
  } catch (error) {
    els.badge.textContent = "服务未连接";
    els.badge.classList.add("warn");
    toast("无法连接后端服务");
  }
}

els.form.addEventListener("submit", (event) => {
  event.preventDefault();
  sendMessage(els.input.value);
});
els.input.addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !event.shiftKey) {
    event.preventDefault();
    sendMessage(els.input.value);
  }
});
els.traceToggle.addEventListener("click", () => toggleTrace());
els.traceClose.addEventListener("click", () => toggleTrace(false));
els.reset.addEventListener("click", async () => {
  if (busy) return;
  if (!window.confirm("清空当前对话和未确认草稿？已写入的待办不会被删除。")) return;
  setBusy(true);
  try {
    const data = await api("/api/reset", {});
    els.chat.querySelectorAll(".message").forEach((el) => el.remove());
    if (els.welcome) els.welcome.hidden = false;
    renderPending([]);
    renderTrace(data.session?.trace || []);
    toast("对话已清空");
  } catch (error) {
    toast(error.message);
  } finally {
    setBusy(false);
    els.input.focus();
  }
});

els.quickList?.addEventListener("click", (event) => {
  const button = event.target.closest(".quick");
  if (!button) return;
  if (busy) return;
  els.input.value = button.dataset.prompt || "";
  sendMessage(els.input.value);
});

loadBootstrap();
