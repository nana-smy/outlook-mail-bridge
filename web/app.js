const $ = (id) => document.getElementById(id);

window.__errors = [];
window.addEventListener("error", (event) => {
  window.__errors.push(String(event.message) + " @" + event.filename + ":" + event.lineno);
});
window.addEventListener("unhandledrejection", (event) => {
  window.__errors.push("promise: " + String(event.reason));
});

let state = null;
let logTimer = null;

function api() {
  return window.pywebview && window.pywebview.api;
}

function toast(message, isError = false) {
  const el = $("toast");
  el.textContent = message;
  el.classList.toggle("error", !!isError);
  el.classList.add("show");
  clearTimeout(el._timer);
  el._timer = setTimeout(() => el.classList.remove("show"), 3200);
}

async function call(method, ...args) {
  const bridge = api();
  if (!bridge || typeof bridge[method] !== "function") {
    throw new Error("后端未就绪");
  }
  return bridge[method](...args);
}

/* ------------------------------------------------------------------ render */
function render(s) {
  state = s;

  const badge = $("statusBadge");
  const running = !!s.running;
  badge.className = "badge " + (running ? "badge-ok" : "badge-idle");
  badge.innerHTML = `<span class="dot"></span>${running ? "服务运行中" : "服务已停止"}`;

  const toggle = $("btnToggle");
  toggle.textContent = running ? "停止服务" : "启动服务";
  toggle.classList.toggle("btn-primary", !running);
  toggle.classList.toggle("btn-ghost", running);

  $("kvImap").textContent = s.imap_port;
  $("kvSmtp").textContent = s.smtp_port;
  $("inputImapPort").value = s.imap_port;
  $("inputSmtpPort").value = s.smtp_port;
  $("chkAutostart").checked = !!s.autostart;
  $("dataDir").textContent = s.data_dir || "—";
  $("certState").textContent = s.cert_trusted
    ? "已安装到当前用户受信任根"
    : "尚未受信任，建议点击右侧按钮安装";

  renderAccounts(s.accounts || []);

  if (s.busy) {
    toggle.disabled = true;
    toggle.innerHTML = `<span class="spinner"></span>${s.busy === "authorize" ? "等待授权" : "处理中"}`;
  } else {
    toggle.disabled = false;
  }
}

function renderAccounts(accounts) {
  const list = $("accountList");
  const empty = $("accountEmpty");
  list.innerHTML = "";

  if (!accounts.length) {
    empty.classList.remove("hidden");
    return;
  }
  empty.classList.add("hidden");

  accounts.forEach((account) => {
    const li = document.createElement("li");
    li.className = "account";

    const initial = (account.email[0] || "?").toUpperCase();
    const pill = account.authorised
      ? '<span class="pill pill-ok">已授权</span>'
      : '<span class="pill">未授权</span>';

    li.innerHTML = `
      <div class="account-main">
        <div class="avatar">${initial}</div>
        <div class="account-text">
          <strong>${escapeHtml(account.email)}</strong>
          <span>${account.authorised ? "令牌有效，可收发邮件" : "需要浏览器授权一次"}</span>
        </div>
      </div>
      <div class="account-actions">
        ${pill}
        <button class="btn btn-ghost btn-sm" data-action="auth">${account.authorised ? "重新授权" : "授权"}</button>
        <button class="btn btn-danger btn-sm" data-action="remove">移除</button>
      </div>`;

    li.querySelector('[data-action="auth"]').addEventListener("click", async (event) => {
      const button = event.currentTarget;
      button.disabled = true;
      button.textContent = "浏览器授权中…";
      toast("已打开浏览器，请完成 Microsoft 登录");
      try {
        const result = await call("authorize", account.email);
        toast(result.message || (result.ok ? "授权成功" : "授权失败"), !result.ok);
        if (result.state) render(result.state);
      } catch (err) {
        toast(String(err), true);
      } finally {
        button.disabled = false;
      }
    });

    li.querySelector('[data-action="remove"]').addEventListener("click", async () => {
      if (!confirm(`移除账户 ${account.email}？已保存的令牌不会被删除。`)) return;
      try {
        const result = await call("remove_account", account.email);
        toast(result.message || "已移除");
        if (result.state) render(result.state);
      } catch (err) {
        toast(String(err), true);
      }
    });

    list.appendChild(li);
  });
}

function escapeHtml(text) {
  return String(text).replace(/[&<>"']/g, (ch) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  }[ch]));
}

/* ------------------------------------------------------------------ actions */
async function refresh() {
  try {
    const s = await call("get_state");
    render(s);
  } catch (err) {
    /* backend not ready yet */
  }
}

async function loadLogs() {
  try {
    const which = $("logSelect").value;
    const text = await call("get_logs", which);
    const box = $("logBox");
    box.textContent = text && text.trim() ? text : "（暂无日志）";
    box.scrollTop = box.scrollHeight;
  } catch (err) {
    /* ignore */
  }
}

function copyText(text) {
  const ta = document.createElement("textarea");
  ta.value = text;
  ta.style.position = "fixed";
  ta.style.opacity = "0";
  document.body.appendChild(ta);
  ta.select();
  try { document.execCommand("copy"); } catch (e) { /* noop */ }
  document.body.removeChild(ta);
}

/* ------------------------------------------------------------------ wiring */
function wire() {
  $("btnToggle").addEventListener("click", async () => {
    const button = $("btnToggle");
    button.disabled = true;
    const running = state && state.running;
    button.innerHTML = `<span class="spinner"></span>${running ? "停止中" : "启动中"}`;
    try {
      const result = running ? await call("stop") : await call("start");
      toast(result.message || "完成", !result.ok);
      if (result.state) render(result.state);
      await loadLogs();
    } catch (err) {
      toast(String(err), true);
      await refresh();
    }
  });

  $("btnAddToggle").addEventListener("click", () => {
    $("addForm").classList.toggle("hidden");
    if (!$("addForm").classList.contains("hidden")) $("inputEmail").focus();
  });

  $("btnAddCancel").addEventListener("click", () => {
    $("addForm").classList.add("hidden");
  });

  $("addForm").addEventListener("submit", async (event) => {
    event.preventDefault();
    const email = $("inputEmail").value.trim();
    const clientId = $("inputClientId").value.trim();
    if (!email) return;
    try {
      const result = await call("add_account", email, clientId, "common");
      toast(result.message || "已保存", !result.ok);
      if (result.ok) {
        $("inputEmail").value = "";
        $("inputClientId").value = "";
        $("addForm").classList.add("hidden");
      }
      if (result.state) render(result.state);
    } catch (err) {
      toast(String(err), true);
    }
  });

  $("chkAutostart").addEventListener("change", async (event) => {
    try {
      const result = await call("set_autostart", event.target.checked);
      toast(result.message || "已更新", !result.ok);
      if (result.state) render(result.state);
    } catch (err) {
      toast(String(err), true);
    }
  });

  $("btnCert").addEventListener("click", async () => {
    try {
      const result = await call("install_certificate");
      toast(result.message || "完成", !result.ok);
      if (result.state) render(result.state);
    } catch (err) {
      toast(String(err), true);
    }
  });

  $("portForm").addEventListener("submit", async (event) => {
    event.preventDefault();
    try {
      const result = await call(
        "set_ports",
        Number($("inputImapPort").value),
        Number($("inputSmtpPort").value)
      );
      toast(result.message || "已更新", !result.ok);
      if (result.state) render(result.state);
    } catch (err) {
      toast(String(err), true);
    }
  });

  $("btnDataDir").addEventListener("click", async () => {
    try { await call("open_data_dir"); } catch (err) { toast(String(err), true); }
  });

  $("btnCopy").addEventListener("click", () => {
    if (!state) return;
    const text = [
      "服务器: 127.0.0.1",
      `IMAP 端口: ${state.imap_port}`,
      `SMTP 端口: ${state.smtp_port}`,
      "密码: proxy",
    ].join("\n");
    copyText(text);
    toast("连接参数已复制");
  });

  $("btnRefreshLog").addEventListener("click", loadLogs);
  $("logSelect").addEventListener("change", loadLogs);
}

function boot() {
  wire();
  refresh();
  loadLogs();
  logTimer = setInterval(() => {
    if (!document.hidden) loadLogs();
  }, 5000);
  setInterval(refresh, 6000);
}

let booted = false;

function ensureBoot() {
  if (booted) return;
  if (!window.pywebview || !window.pywebview.api) return;
  booted = true;
  boot();
}

document.addEventListener("pywebviewready", ensureBoot);
window.addEventListener("DOMContentLoaded", () => {
  ensureBoot();
  let tries = 0;
  const timer = setInterval(() => {
    ensureBoot();
    tries += 1;
    if (booted || tries > 40) clearInterval(timer);
  }, 250);
});
