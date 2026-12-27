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
    // Could be setup-required or not-admin; check header.
    if (resp.headers.get("X-Setup-Required")) { window.location.href = "/setup"; throw new Error("setup"); }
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
      <td data-label="Username">${esc(u.username)}${u.must_change_password ? ' <span class="tag amber">setup</span>' : ''}</td>
      <td data-label="Email" class="small">${esc(u.email || "—")}</td>
      <td data-label="Level">${u.level}</td>
      <td data-label="Credits">${fmt(u.credits)}</td>
      <td data-label="2FA">${u.totp_enabled ? '<span class="tag green">on</span>' : '<span class="tag dim">off</span>'}</td>
      <td data-label="Role">${u.is_admin ? '<span class="tag amber">admin</span>' : '<span class="tag">operator</span>'}</td>
      <td data-label="Actions">
        <span class="flex" style="gap:4px;flex-wrap:wrap">
          <button class="btn small" title="New random password" onclick="resetPassword(${u.id}, '${esc(u.username)}')">🔑</button>
          <button class="btn small" title="Reset 2FA" onclick="resetTotp(${u.id}, '${esc(u.username)}')"
            ${u.totp_enabled ? "" : "disabled"}>📱</button>
          <button class="btn small" title="Reset game to level 1" onclick="confirmResetGame(${u.id}, '${esc(u.username)}', ${u.level})">🔄</button>
          <button class="btn small" title="Toggle admin" onclick="toggleAdmin(${u.id}, ${!u.is_admin})"
            ${u.id === A.me.id ? "disabled" : ""}>${u.is_admin ? "⬇" : "⬆"}</button>
          <button class="btn small danger" title="Delete" onclick="confirmDelete(${u.id}, '${esc(u.username)}')"
            ${u.id === A.me.id ? "disabled" : ""}>✕</button>
        </span>
      </td>
    </tr>`).join("");
}

function showTempPassword(username, pw) {
  showModal(`
    <h2>// TEMPORARY PASSWORD</h2>
    <p class="small">Give this one-time password to <b>${esc(username)}</b>. They must choose their own
    password and set up 2FA at first login.</p>
    <div class="secret-key" style="font-size:1rem;text-align:center;padding:14px;user-select:all">${esc(pw)}</div>
    <div class="flex mt">
      <button class="btn primary" onclick="copyTemp('${esc(pw)}')">Copy</button>
      <button class="btn" onclick="hideModal()">Done</button>
    </div>
  `);
}

function copyTemp(pw) {
  navigator.clipboard.writeText(pw).then(() => toast("Copied to clipboard."));
}

async function createUser(e) {
  e.preventDefault();
  const username = $("new-username").value.trim();
  const email = $("new-email").value.trim();
  const isAdmin = $("new-admin").checked;
  $("create-error").textContent = "";
  $("create-ok").textContent = "";
  try {
    const data = await api("/api/admin/users", "POST", {
      username, email, is_admin: isAdmin,
    });
    $("create-form").reset();
    await loadAll();
    if (data.temporary_password) {
      showTempPassword(username, data.temporary_password);
    } else {
      $("create-ok").textContent = `Account '${username}' created.`;
    }
  } catch (err) {
    $("create-error").textContent = err.message;
  }
}

function resetPassword(userId, username) {
  showModal(`
    <h2>// RESET PASSWORD</h2>
    <p class="small">Generate a new <b>random</b> password for <b>${esc(username)}</b>?
    Their sessions are killed and they must choose a new password at next login.</p>
    <div class="form-error" id="modal-error"></div>
    <div class="flex mt">
      <button class="btn primary" onclick="doResetPassword(${userId}, '${esc(username)}')">Generate new password</button>
      <button class="btn" onclick="hideModal()">Cancel</button>
    </div>
  `);
}

async function doResetPassword(userId, username) {
  try {
    const data = await api(`/api/admin/users/${userId}/reset-password`, "POST");
    await loadAll();
    showTempPassword(username, data.temporary_password);
  } catch (e) {
    $("modal-error").textContent = e.message;
  }
}

function resetTotp(userId, username) {
  showModal(`
    <h2>// RESET 2FA</h2>
    <p class="small">Remove the authenticator (2FA) from <b>${esc(username)}</b>?
    They will be asked to set up a new authenticator at next login.</p>
    <div class="form-error" id="modal-error"></div>
    <div class="flex mt">
      <button class="btn danger" onclick="doResetTotp(${userId})">Reset 2FA</button>
      <button class="btn" onclick="hideModal()">Cancel</button>
    </div>
  `);
}

async function doResetTotp(userId) {
  try {
    await api(`/api/admin/users/${userId}/reset-totp`, "POST");
    hideModal();
    toast("2FA reset.");
    await loadAll();
  } catch (e) {
    $("modal-error").textContent = e.message;
  }
}

function confirmResetGame(userId, username, level) {
  showModal(`
    <h2 class="red">// RESET GAME PROGRESS?</h2>
    <p class="small">Reset <b>${esc(username)}</b> (level ${level}) back to <b>level 1</b>?
    All credits, data, scripts, skills, loot, achievements and progress are <b>wiped</b>.
    The account itself (login, email, 2FA) is kept.</p>
    <p class="small amber">Are you sure?</p>
    <div class="form-error" id="modal-error"></div>
    <div class="flex mt">
      <button class="btn danger" onclick="doResetGame(${userId})">Yes, wipe progress</button>
      <button class="btn" onclick="hideModal()">Cancel</button>
    </div>
  `);
}

async function doResetGame(userId) {
  try {
    await api(`/api/admin/users/${userId}/reset-game`, "POST");
    hideModal();
    toast("Game progress reset to level 1.");
    await loadAll();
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

// --- SMTP settings -----------------------------------------------------------------

async function loadSmtp() {
  try {
    const data = await api("/api/admin/settings/smtp");
    $("smtp-host").value = data.smtp.host || "";
    $("smtp-port").value = data.smtp.port || 587;
    $("smtp-user").value = data.smtp.user || "";
    $("smtp-from").value = data.smtp.from || "";
    if (data.smtp.has_password) {
      $("smtp-pass").placeholder = "•••••••• (saved — leave blank to keep)";
    }
  } catch (e) { /* ignore */ }
}

async function saveSmtp(e) {
  e.preventDefault();
  $("smtp-error").textContent = "";
  $("smtp-ok").textContent = "";
  try {
    await api("/api/admin/settings/smtp", "POST", {
      host: $("smtp-host").value.trim(),
      port: parseInt($("smtp-port").value) || 587,
      user: $("smtp-user").value.trim(),
      password: $("smtp-pass").value,
      sender: $("smtp-from").value.trim(),
    });
    $("smtp-pass").value = "";
    $("smtp-ok").textContent = "SMTP settings saved.";
  } catch (err) {
    $("smtp-error").textContent = err.message;
  }
}

async function testSmtp() {
  const btn = $("smtp-test-btn");
  $("smtp-error").textContent = "";
  $("smtp-ok").textContent = "";
  btn.disabled = true;
  btn.textContent = "Testing…";
  try {
    const data = await api("/api/admin/settings/smtp/test", "POST");
    if (data.ok) $("smtp-ok").textContent = data.message;
    else $("smtp-error").textContent = data.message;
  } catch (err) {
    $("smtp-error").textContent = err.message;
  } finally {
    btn.disabled = false;
    btn.textContent = "Send test email";
  }
}

// --- invites -------------------------------------------------------------------------

async function generateInvite() {
  const btn = $("gen-invite-btn");
  btn.disabled = true;
  try {
    const data = await api("/api/admin/invites", "POST", { is_admin: $("invite-admin").checked });
    const box = $("invite-result");
    box.innerHTML = `
      <div class="secret-key" style="text-align:left">
        <div class="small dim mb">One-time link (valid ${data.expires_in_hours}h) — share this with the player:</div>
        <div style="user-select:all;word-break:break-all;color:var(--green)">${esc(data.url)}</div>
      </div>
      <button class="btn small mt" onclick="copyInvite('${esc(data.url)}')">Copy link</button>`;
    loadInvites();
  } catch (e) {
    toast(e.message, true);
  } finally {
    btn.disabled = false;
  }
}

function copyInvite(url) {
  navigator.clipboard.writeText(url).then(() => toast("Invite link copied."));
}

async function loadInvites() {
  try {
    const data = await api("/api/admin/invites");
    const el = $("invites-list");
    if (!data.invites.length) { el.innerHTML = '<p class="dim small">No invites yet.</p>'; return; }
    el.innerHTML = `<div style="overflow-x:auto"><table class="admin">
      <thead><tr><th>Link</th><th>Status</th><th>Admin</th><th>Used by</th><th></th></tr></thead>
      <tbody>${data.invites.map(inv => {
        const short = esc(inv.token.slice(0, 8)) + "…";
        const status = inv.used ? '<span class="tag dim">used</span>'
          : inv.expired ? '<span class="tag red">expired</span>'
          : '<span class="tag green">active</span>';
        return `<tr>
          <td data-label="Link" class="small">${short}</td>
          <td data-label="Status">${status}</td>
          <td data-label="Admin">${inv.is_admin ? "yes" : "no"}</td>
          <td data-label="Used by" class="small">${esc(inv.used_by_name || "—")}</td>
          <td>${inv.active ? `<button class="btn small danger" onclick="revokeInvite('${esc(inv.token)}')">Revoke</button>` : ""}</td>
        </tr>`;
      }).join("")}</tbody></table></div>`;
  } catch (e) { /* ignore */ }
}

async function revokeInvite(token) {
  try {
    await api(`/api/admin/invites/${encodeURIComponent(token)}/revoke`, "POST");
    toast("Invite revoked.");
    loadInvites();
  } catch (e) { toast(e.message, true); }
}

document.addEventListener("DOMContentLoaded", () => {
  $("create-form").addEventListener("submit", createUser);
  $("gen-invite-btn").addEventListener("click", generateInvite);
  $("refresh-invites-btn").addEventListener("click", loadInvites);
  $("smtp-form").addEventListener("submit", saveSmtp);
  $("smtp-test-btn").addEventListener("click", testSmtp);
  $("logout-btn").addEventListener("click", async (e) => {
    e.preventDefault();
    await api("/api/logout", "POST");
    window.location.href = "/login";
  });
  $("modal-backdrop").addEventListener("click", (e) => {
    if (e.target === $("modal-backdrop")) hideModal();
  });
  loadAll().catch(e => { if (!["unauthorized", "forbidden", "setup"].includes(e.message)) toast(e.message, true); });
  loadSmtp();
  loadInvites();
});
