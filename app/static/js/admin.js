/* Dark Echo — admin panel logic */
"use strict";

const A = { users: [], me: null };

async function api(path, method = "GET", body = null) {
  const opts = { method, headers: {} };
  if (body !== null) {
    opts.headers["Content-Type"] = "application/json";
    opts.body = JSON.stringify(body);
  }
  const resp = await fetch(path, opts);
  if (resp.status === 401) { window.location.href = "/login"; throw new Error("unauthorized"); }
  if (resp.status === 403) {
    document.body.innerHTML = '<div class="login-wrap"><div class="login-box"><h1 class="red">403</h1><p class="center dim">Admin access required.</p><a href="/game" class="btn block center">→ Back to game</a></div></div>';
    throw new Error("forbidden");
  }
  let data = {};
  try { data = await resp.json(); } catch (e) {}
  if (!resp.ok) throw new Error(data.detail || `HTTP ${resp.status}`);
  return data;
}

function $(id) { return document.getElementById(id); }
function esc(s) {
  return String(s).replace(/[&<>"']/g, c =>
    ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}
function fmt(n) {
  n = Number(n) || 0;
  if (n >= 1e6) return (n / 1e6).toFixed(1) + "M";
  if (n >= 1e4) return (n / 1e3).toFixed(1) + "k";
  return n.toLocaleString("en-US");
}

let toastTimer = null;
function toast(msg, isError = false) {
  const el = $("toast");
  el.textContent = msg;
  el.className = "toast" + (isError ? " error" : "");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => el.classList.add("hidden"), 3000);
}

function showModal(html) {
  $("modal-content").innerHTML = html;
  $("modal-backdrop").classList.remove("hidden");
}
function hideModal() { $("modal-backdrop").classList.add("hidden"); }

async function loadAll() {
  const [me, users, stats] = await Promise.all([
    api("/api/me"),
    api("/api/admin/users"),
    api("/api/admin/stats"),
  ]);
  A.me = me;
  A.users = users.users;
  $("whoami").textContent = me.username;
  $("admin-stats").innerHTML = `
    Total operators: <span class="green">${stats.total_users}</span> ·
    Admins: <span class="amber">${stats.admins}</span> ·
    Turnstile login: <span class="${stats.turnstile_enabled ? "green" : "red"}">${stats.turnstile_enabled ? "enabled" : "DISABLED"}</span>
  `;
  renderUsers();
}

function renderUsers() {
  const tbody = $("users-tbody");
  tbody.innerHTML = A.users.map(u => `
    <tr>
      <td data-label="ID">${u.id}</td>
      <td data-label="Username">${esc(u.username)}</td>
      <td data-label="Level">${u.level}</td>
      <td data-label="Credits">${fmt(u.credits)}</td>
      <td data-label="Role">${u.is_admin ? '<span class="tag amber">admin</span>' : '<span class="tag">operator</span>'}</td>
      <td data-label="Actions">
        <span class="flex" style="gap:4px">
          <button class="btn small" onclick="promptPassword(${u.id}, '${esc(u.username)}')">🔑</button>
          <button class="btn small" onclick="toggleAdmin(${u.id}, ${!u.is_admin})"
            ${u.id === A.me.id ? "disabled" : ""}>${u.is_admin ? "⬇" : "⬆"}</button>
          <button class="btn small danger" onclick="confirmDelete(${u.id}, '${esc(u.username)}')"
            ${u.id === A.me.id ? "disabled" : ""}>✕</button>
        </span>
      </td>
    </tr>`).join("");
}

async function createUser(e) {
  e.preventDefault();
  const username = $("new-username").value.trim();
  const password = $("new-password").value;
  const isAdmin = $("new-admin").checked;
  $("create-error").textContent = "";
  $("create-ok").textContent = "";
  try {
    await api("/api/admin/users", "POST", { username, password, is_admin: isAdmin });
    $("create-ok").textContent = `Account '${username}' created.`;
    $("create-form").reset();
    await loadAll();
  } catch (err) {
    $("create-error").textContent = err.message;
  }
}

function promptPassword(userId, username) {
  showModal(`
    <h2>// RESET PASSWORD</h2>
    <p class="small dim">Set a new password for <b>${esc(username)}</b>.</p>
    <label>New password (min 8 chars)</label>
    <input type="password" id="modal-password" minlength="8">
    <div class="form-error" id="modal-error"></div>
    <div class="flex mt">
      <button class="btn primary" onclick="submitPassword(${userId})">Set password</button>
      <button class="btn" onclick="hideModal()">Cancel</button>
    </div>
  `);
}

async function submitPassword(userId) {
  const pw = $("modal-password").value;
  try {
    await api(`/api/admin/users/${userId}/password`, "POST", { password: pw });
    hideModal();
    toast("Password updated.");
  } catch (e) {
    $("modal-error").textContent = e.message;
  }
}

async function toggleAdmin(userId, makeAdmin) {
  try {
    await api(`/api/admin/users/${userId}/admin`, "POST", { is_admin: makeAdmin });
    toast(makeAdmin ? "Admin rights granted." : "Admin rights revoked.");
    await loadAll();
  } catch (e) {
    toast(e.message, true);
  }
}

function confirmDelete(userId, username) {
  showModal(`
    <h2 class="red">// DELETE OPERATOR?</h2>
    <p class="small">Permanently delete <b>${esc(username)}</b> and all their game progress?
    This cannot be undone.</p>
    <div class="flex mt">
      <button class="btn danger" onclick="doDelete(${userId})">Delete forever</button>
      <button class="btn" onclick="hideModal()">Cancel</button>
    </div>
  `);
}

async function doDelete(userId) {
  try {
    await api(`/api/admin/users/${userId}`, "DELETE");
    hideModal();
    toast("Operator deleted.");
    await loadAll();
  } catch (e) {
    toast(e.message, true);
  }
}

document.addEventListener("DOMContentLoaded", () => {
  $("create-form").addEventListener("submit", createUser);
  $("logout-btn").addEventListener("click", async (e) => {
    e.preventDefault();
    await api("/api/logout", "POST");
    window.location.href = "/login";
  });
  $("modal-backdrop").addEventListener("click", (e) => {
    if (e.target === $("modal-backdrop")) hideModal();
  });
  loadAll().catch(e => { if (e.message !== "unauthorized" && e.message !== "forbidden") toast(e.message, true); });
});
