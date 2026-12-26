/* Dark Echo — frontend game logic (vanilla JS, mobile-first) */
"use strict";

const G = {
  state: null,
  content: null,
  targets: [],
  currentTab: "dashboard",
  pollTimer: null,
  firstLoad: true,
};

// ---------- helpers ----------------------------------------------------------

async function api(path, method = "GET", body = null) {
  const opts = { method, headers: {} };
  if (body !== null) {
    opts.headers["Content-Type"] = "application/json";
    opts.body = JSON.stringify(body);
  }
  const resp = await fetch(path, opts);
  if (resp.status === 401) {
    window.location.href = "/login";
    throw new Error("unauthorized");
  }
  let data = {};
  try { data = await resp.json(); } catch (e) { /* non-json */ }
  if (!resp.ok) {
    const err = new Error(data.detail || `HTTP ${resp.status}`);
    err.status = resp.status;
    throw err;
  }
  return data;
}

function fmt(n) {
  n = Number(n) || 0;
  if (n >= 1e12) return (n / 1e12).toFixed(2) + "T";
  if (n >= 1e9) return (n / 1e9).toFixed(2) + "B";
  if (n >= 1e6) return (n / 1e6).toFixed(2) + "M";
  if (n >= 1e4) return (n / 1e3).toFixed(1) + "k";
  return n.toLocaleString("en-US", { maximumFractionDigits: 0 });
}

function fmtTime(sec) {
  sec = Math.floor(sec);
  const h = Math.floor(sec / 3600), m = Math.floor((sec % 3600) / 60), s = sec % 60;
  if (h > 0) return `${h}h ${m}m`;
  if (m > 0) return `${m}m ${s}s`;
  return `${s}s`;
}

function esc(str) {
  return String(str).replace(/[&<>"']/g, c =>
    ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

function $(id) { return document.getElementById(id); }

let toastTimer = null;
function toast(msg, isError = false) {
  const el = $("toast");
  el.textContent = msg;
  el.className = "toast" + (isError ? " error" : "");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => el.classList.add("hidden"), 3500);
}

function showModal(html) {
  $("modal-content").innerHTML = html;
  $("modal-backdrop").classList.remove("hidden");
}
function hideModal() { $("modal-backdrop").classList.add("hidden"); }

// ---------- state ------------------------------------------------------------

async function refreshState() {
  try {
    const data = await api("/api/state");
    const gains = data.gains || { elapsed: 0, credits: 0, data: 0 };
    G.state = data;
    if (G.firstLoad) {
      G.firstLoad = false;
      if (gains.elapsed > 120 && (gains.credits > 1 || gains.data > 1)) {
        showModal(`
          <h2>// WELCOME BACK, OPERATOR</h2>
          <p class="dim small">Your scripts kept running for <b>${fmtTime(gains.elapsed)}</b>:</p>
          <div class="big">+${fmt(gains.credits)} credits<br>+${fmt(gains.data)} data</div>
          <button class="btn primary block" onclick="hideModal()">Resume</button>
        `);
      }
    }
    render();
  } catch (e) {
    if (e.message !== "unauthorized") console.error(e);
  }
}

async function refreshContent() {
  G.content = await api("/api/content");
}

async function refreshTargets() {
  const data = await api("/api/targets");
  G.targets = data.targets;
}

// ---------- rendering ----------------------------------------------------------

function render() {
  const s = G.state;
  if (!s) return;
  const r = s.resources;

  $("whoami").textContent = s.user.username + (s.user.is_admin ? " (admin)" : "");
  $("admin-link").classList.toggle("hidden", !s.user.is_admin);

  $("res-credits").textContent = fmt(r.credits);
  $("rate-credits").textContent = s.rates.credits > 0 ? `+${fmt(s.rates.credits)}/s` : "";
  $("res-data").textContent = fmt(r.data);
  $("rate-data").textContent = s.rates.data > 0 ? `+${fmt(s.rates.data)}/s` : "";
  $("res-level").textContent = r.level;
  $("res-xp").textContent = `${fmt(r.xp)} / ${fmt(r.xp_need)}`;
  $("xpbar-fill").style.width = Math.min(100, (r.xp / r.xp_need) * 100) + "%";
  $("res-rep").textContent = fmt(r.rep);
  $("res-prestige").textContent = s.prestige_mult > 1 ? `x${s.prestige_mult} mult` : "";
  $("res-heat").textContent = Math.round(r.heat) + "%";
  $("res-heat-box").classList.toggle("high", r.heat >= 60);
  $("res-heat-sub").textContent = r.heat >= 60 ? "⚠ attention!" : "";
  $("res-sp").textContent = s.skill_points;
  $("res-sp-sub").textContent = s.skill_points > 0 ? "unspent!" : "";

  // hack tab visibility
  const hackActive = s.hack && s.hack.status === "active";
  const hackFinished = s.hack && s.hack.status !== "active";
  $("tabbtn-hack").classList.toggle("hidden", !s.hack);
  $("hack-badge").classList.toggle("hidden", !hackActive);

  renderDashboard();
  if (G.currentTab === "targets") renderTargets();
  if (G.currentTab === "hack") renderHack();
  if (G.currentTab === "scripts") renderScripts();
  if (G.currentTab === "skills") renderSkills();
  if (G.currentTab === "prestige") renderPrestige();
}

function renderDashboard() {
  const s = G.state;
  const r = s.resources;
  const totalScripts = Object.values(s.scripts || {}).reduce((a, b) => a + b, 0);

  // onboarding for brand-new operators
  const isNew = r.level === 1 && s.stats.hacks_won === 0 && totalScripts === 0;
  $("onboarding-panel").classList.toggle("hidden", !isNew);

  $("dashboard-status").innerHTML = `
    Operator <span class="green">${esc(s.user.username)}</span> ·
    Level <span class="blue">${r.level}</span> ·
    Reputation <span class="green">${fmt(r.rep)}</span> ·
    Scripts running: <span class="green">${totalScripts}</span><br>
    Idle output: <span class="green">+${fmt(s.rates.credits)} cr/s</span>,
    <span class="green">+${fmt(s.rates.data)} data/s</span>
    ${s.prestiges > 0 ? `· Prestiges: <span class="amber">${s.prestiges}</span> (x${s.prestige_mult} permanent)` : ""}
  `;
  const log = (s.log || []).map(e => {
    const t = new Date(e.t * 1000);
    const ts = `${String(t.getHours()).padStart(2, "0")}:${String(t.getMinutes()).padStart(2, "0")}`;
    return `<div class="${e.kind}"><span class="time">${ts}</span>${esc(e.msg)}</div>`;
  }).join("");
  $("event-log").innerHTML = log || '<div class="dim">No events yet. Go hack something.</div>';
}

// ---------- targets -------------------------------------------------------------

async function renderTargets() {
  await refreshTargets();
  const s = G.state;
  const cleared = new Set(s.cleared || []);
  const html = G.targets.map(t => {
    const isCleared = cleared.has(t.id);
    const tierLabel = ["Script Kiddie", "Corporate", "Government", "Black Vault", "Endgame"][t.tier] || "Unknown";
    return `
      <div class="card ${isCleared ? "cleared" : ""}">
        <div class="row">
          <div class="title">${esc(t.name)} ${isCleared ? '<span class="tag green">cleared</span>' : ""}</div>
          <span class="tag ${t.tier >= 3 ? "red" : t.tier === 2 ? "amber" : "blue"}">${tierLabel}</span>
        </div>
        <div class="desc">${esc(t.desc)}</div>
        <div class="small dim">
          Firewall: <span class="red">${fmt(t.firewall)}</span> ·
          Turn limit: ${t.turn_limit} ·
          Req: level ${t.req_level}${t.req_rep ? `, ${t.req_rep} rep` : ""}
        </div>
        <div class="row mt">
          <div class="small">
            <span class="tag green">${fmt(t.loot.credits)} cr</span>
            <span class="tag blue">${fmt(t.loot.data)} data</span>
            <span class="tag">${fmt(t.loot.xp)} xp</span>
            <span class="tag amber">${fmt(t.loot.rep)} rep</span>
          </div>
          <button class="btn small primary" onclick="startHack('${t.id}')"
            ${s.hack && s.hack.status === "active" ? "disabled" : ""}>
            ${isCleared ? "Re-hack" : "Hack"}
          </button>
        </div>
      </div>`;
  }).join("");
  $("targets-list").innerHTML = html || '<p class="dim">No targets available. Level up or gain reputation.</p>';
}

async function startHack(targetId) {
  try {
    await api("/api/hack/start", "POST", { target_id: targetId });
    await refreshState();
    switchTab("hack");
  } catch (e) {
    toast(e.message, true);
  }
}

// ---------- hack ------------------------------------------------------------------

function renderHack() {
  const s = G.state;
  const h = s.hack;
  const el = $("hack-content");
  if (!h) {
    el.innerHTML = '<p class="dim">No hack in progress. Pick a target first.</p>' +
      '<button class="btn mt" onclick="switchTab(\'targets\')">→ Find targets</button>';
    return;
  }

  const fwPct = Math.max(0, (h.firewall / h.firewall_max) * 100);
  const tracePct = Math.min(100, h.trace);
  const t = h.target;

  let weaknessHtml = "";
  if (h.weaknesses) {
    const names = Object.entries(h.weaknesses).map(([eid, mult]) => {
      const a = G.content && G.content.actions[eid];
      const nm = a ? a.name : eid;
      return `<span class="tag ${mult >= 2 ? "red" : mult < 1 ? "dim" : "amber"}">${esc(nm)} x${mult}</span>`;
    }).join("");
    weaknessHtml = `<div class="weakness-list">${names}</div>`;
  }

  const lootHtml = h.loot ? `
    <div class="small dim center mb">
      Loot: <span class="green">${fmt(h.loot.credits)} cr</span> ·
      <span class="blue">${fmt(h.loot.data)} data</span> ·
      ${fmt(h.loot.xp)} xp · <span class="amber">${fmt(h.loot.rep)} rep</span>
      · trace rate +${t.trace_rate}/turn
    </div>` : "";

  const apDots = Array.from({ length: h.ap_max }, (_, i) =>
    `<div class="ap-dot ${i < h.ap ? "full" : "empty"}"></div>`).join("");

  // end-of-hack result block
  let resultHtml = "";
  if (h.status !== "active") {
    const loot = h.loot_earned || {};
    const lootLines = [];
    if (loot.credits) lootLines.push(`<span class="${loot.credits >= 0 ? "green" : "red"}">${loot.credits >= 0 ? "+" : ""}${fmt(loot.credits)} credits</span>`);
    if (loot.data) lootLines.push(`<span class="blue">+${fmt(loot.data)} data</span>`);
    if (loot.xp) lootLines.push(`<span class="blue">+${fmt(loot.xp)} XP</span>`);
    if (loot.rep) lootLines.push(`<span class="amber">+${fmt(loot.rep)} rep</span>`);
    const title = h.status === "won" ? "🔓 ACCESS GRANTED"
      : h.status === "lost" ? "🚨 BUSTED" : "⚡ DISCONNECTED";
    const cls = h.status === "won" ? "green" : h.status === "lost" ? "red" : "amber";
    resultHtml = `
      <div class="center mt">
        <p class="${cls}" style="font-size:1.15rem;font-weight:bold">${title}</p>
        ${h.loss_reason ? `<p class="dim small">${esc(h.loss_reason)}</p>` : ""}
        ${lootLines.length ? `<p class="mt">${lootLines.join(" · ")}</p>` : ""}
        <button class="btn primary block mt" onclick="closeHack()">Continue</button>
      </div>`;
  }

  const actionsHtml = h.status === "active" ? `
    <div class="ap-dots">${apDots}</div>
    <div class="small center dim mb">${h.ap}/${h.ap_max} AP · Turn ${h.turn}/${h.turn_limit}</div>
    <div class="action-grid">
      ${h.actions.map(a => `
        <button class="btn action-btn ${a.kind}" data-action="${a.id}"
          onclick="hackAction('${a.id}')" ${a.disabled ? "disabled" : ""}>
          <span class="aname">${esc(a.name)}</span>
          <span class="ameta">${a.ap} AP${a.cooldown > 0 ? ` · ⏳ ${a.cooldown}` : ""}${
            a.damage ? ` · ${a.damage} dmg · +${a.trace}% trace` : ""}${
            a.trace_reduce ? ` · -${a.trace_reduce}% trace` : ""}</span>
        </button>`).join("")}
    </div>
    <button class="btn block mt" onclick="endTurn()">End Turn ▸ (target counterattacks)</button>
  ` : resultHtml;

  const logHtml = h.log.map(l => `<div class="${l.kind}">${esc(l.msg)}</div>`).join("");

  el.innerHTML = `
    <div class="hack-target">
      <div class="name">${esc(t.name)}</div>
      <div class="desc">${esc(t.desc)}</div>
    </div>
    ${lootHtml}
    <div class="meter firewall">
      <div class="meter-label"><span>FIREWALL</span><span>${fmt(h.firewall)} / ${fmt(h.firewall_max)}</span></div>
      <div class="bar"><div style="width:${fwPct}%"></div></div>
    </div>
    <div class="meter trace">
      <div class="meter-label"><span>TRACE</span><span>${Math.round(tracePct)}%</span></div>
      <div class="bar"><div style="width:${tracePct}%"></div><span></span></div>
    </div>
    ${weaknessHtml}
    ${actionsHtml}
    <div class="hack-log mt" id="hack-log">${logHtml}</div>
  `;

  // scroll log to bottom
  const logEl = $("hack-log");
  if (logEl) logEl.scrollTop = logEl.scrollHeight;
}

async function hackAction(actionId) {
  try {
    const data = await api("/api/hack/action", "POST", { action_id: actionId });
    if (data.state) G.state = data.state;
    render();
  } catch (e) {
    toast(e.message, true);
    refreshState();
  }
}

async function endTurn() {
  try {
    const data = await api("/api/hack/endturn", "POST");
    if (data.state) G.state = data.state;
    render();
  } catch (e) {
    toast(e.message, true);
  }
}

async function closeHack() {
  try {
    await api("/api/hack/abandon", "POST");
    await refreshState();
    switchTab("targets");
  } catch (e) {
    toast(e.message, true);
  }
}

// ---------- scripts market -----------------------------------------------------------

function renderScripts() {
  const s = G.state;
  const c = G.content;
  if (!c) return;
  $("offline-cap").textContent = s.offline_cap_hours;
  const html = Object.entries(c.scripts).map(([sid, sc]) => {
    const locked = !sc.unlocked;
    return `
      <div class="card ${locked ? "locked" : ""}">
        <div class="row">
          <div class="title">${esc(sc.name)} ${sc.owned > 0 ? `<span class="tag green">x${sc.owned}</span>` : ""}</div>
          ${locked ? `<span class="tag">level ${sc.unlock_level}</span>` : ""}
        </div>
        <div class="desc">${esc(sc.desc)}</div>
        <div class="small dim">Produces: ${sc.resource === "both" ? "credits + data" : sc.resource}
          · ${fmt(sc.base_rate)}/s each</div>
        <div class="row mt">
          <span class="small ${s.resources.credits >= sc.cost ? "green" : "red"}">${fmt(sc.cost)} credits</span>
          <span class="flex">
            <button class="btn small" onclick="buyScript('${sid}',1)" ${locked || s.resources.credits < sc.cost ? "disabled" : ""}>Buy</button>
            <button class="btn small" onclick="buyScript('${sid}',10)" ${locked || s.resources.credits < sc.cost ? "disabled" : ""}>x10</button>
            <button class="btn small" onclick="buyScript('${sid}',-1)" ${locked || s.resources.credits < sc.cost ? "disabled" : ""}>Max</button>
          </span>
        </div>
      </div>`;
  }).join("");
  $("scripts-list").innerHTML = html;
}

async function buyScript(scriptId, amount) {
  try {
    const data = await api("/api/script/buy", "POST", { script_id: scriptId, amount });
    if (data.state) G.state = data.state;
    await refreshContent();
    render();
    if (data.ok) toast(`Purchased ${data.bought || amount}x script for ${fmt(data.spent)} credits.`);
    else toast(data.error || "Purchase failed.", true);
  } catch (e) {
    toast(e.message, true);
  }
}

// ---------- skills & research ----------------------------------------------------------

function renderSkills() {
  const s = G.state;
  const c = G.content;
  if (!c) return;
  $("skills-sp").textContent = s.skill_points;

  // group skills by branch
  const byBranch = {};
  for (const [sid, sk] of Object.entries(c.skills)) {
    (byBranch[sk.branch] = byBranch[sk.branch] || []).push([sid, sk]);
  }
  let html = "";
  for (const [bid, branch] of Object.entries(c.branches)) {
    const skills = byBranch[bid] || [];
    html += `<div class="branch"><h3 style="color:${branch.color}">${branch.icon} ${esc(branch.name)}</h3>`;
    for (const [sid, sk] of skills) {
      const pips = Array.from({ length: sk.max_rank }, (_, i) =>
        `<div class="skill-pip ${i < sk.rank ? "filled" : ""}"></div>`).join("");
      const canBuy = sk.unlocked && sk.rank < sk.max_rank && s.skill_points > 0;
      html += `
        <div class="skill-row ${sk.unlocked ? "" : "locked"}">
          <div class="sinfo">
            <div class="sname">${esc(sk.name)} <span class="dim small">${sk.rank}/${sk.max_rank}</span>
              ${!sk.unlocked ? `<span class="tag">lvl ${sk.unlock_level}</span>` : ""}</div>
            <div class="sdesc">${esc(sk.desc)}</div>
            <div class="skill-pips">${pips}</div>
          </div>
          <button class="btn small" onclick="upgradeSkill('${sid}')" ${canBuy ? "" : "disabled"}>+</button>
        </div>`;
    }
    html += `</div>`;
  }
  $("skills-list").innerHTML = html;

  // research list
  const researchHtml = Object.entries(c.actions)
    .filter(([aid, a]) => a.kind !== "utility" && a.research_cost > 0)
    .map(([aid, a]) => {
      const unlocked = a.unlocked;
      const canResearch = !unlocked && s.resources.level >= a.unlock_level && s.resources.data >= a.research_cost;
      return `
        <div class="card ${unlocked ? "cleared" : ""}">
          <div class="row">
            <div class="title">${esc(a.name)} ${unlocked ? '<span class="tag green">researched</span>' : ""}</div>
            <span class="tag ${a.kind === "exploit" ? "red" : "blue"}">${a.kind}</span>
          </div>
          <div class="desc">${esc(a.desc)}</div>
          <div class="row">
            <span class="small dim">${unlocked ? "Available in hacks" : `Requires level ${a.unlock_level} · ${fmt(a.research_cost)} data`}</span>
            ${unlocked ? "" : `<button class="btn small" onclick="research('${aid}')" ${canResearch ? "" : "disabled"}>Research</button>`}
          </div>
        </div>`;
    }).join("");
  $("research-list").innerHTML = researchHtml;
}

async function upgradeSkill(skillId) {
  try {
    const data = await api("/api/skill/upgrade", "POST", { skill_id: skillId });
    if (data.state) G.state = data.state;
    await refreshContent();
    render();
    if (!data.ok) toast(data.error || "Failed.", true);
  } catch (e) {
    toast(e.message, true);
  }
}

async function research(actionId) {
  try {
    const data = await api("/api/research", "POST", { action_id: actionId });
    if (data.state) G.state = data.state;
    await refreshContent();
    render();
    if (data.ok) toast("Research complete!");
    else toast(data.error || "Research failed.", true);
  } catch (e) {
    toast(e.message, true);
  }
}

// ---------- prestige / identity ----------------------------------------------------------

function renderPrestige() {
  const s = G.state;
  const gain = s.prestige_gain;
  $("prestige-content").innerHTML = `
    <p class="small dim">Burn your current identity and start over — but leave a permanent echo behind.
    You keep: <span class="green">reputation</span>, <span class="green">researched actions</span>,
    <span class="green">cleared targets</span> and a permanent <span class="amber">output multiplier</span>.</p>
    <div class="card mt">
      <div class="row">
        <span>Current multiplier</span><span class="amber">x${s.prestige_mult}</span>
      </div>
      <div class="row">
        <span>Gain on burn (level ${s.resources.level})</span>
        <span class="${gain > 0 ? "green" : "dim"}">${gain > 0 ? "+" + gain : "reach level 10"}</span>
      </div>
      <div class="row">
        <span>Prestiges so far</span><span>${s.prestiges}</span>
      </div>
    </div>
    <button class="btn danger block mt" id="prestige-btn" ${s.can_prestige ? "" : "disabled"}
      onclick="confirmPrestige()">🔥 Burn Identity (+${gain} multiplier)</button>
    <p class="dim small center mt">Resets: level, XP, credits, data, scripts, skills, heat.</p>
  `;

  const heat = s.resources.heat;
  const cost = Math.floor(50 * heat);
  $("laylow-cost").textContent = heat > 0 ? `Cost: ${fmt(cost)} credits` : "";
  $("laylow-btn").disabled = heat <= 0 || s.resources.credits < cost;

  $("stats-content").innerHTML = `
    Lifetime credits earned: <span class="green">${fmt(s.stats.total_earned)}</span><br>
    Hacks won: <span class="green">${s.stats.hacks_won}</span> ·
    Hacks lost: <span class="red">${s.stats.hacks_lost}</span><br>
    Targets cleared: <span class="green">${(s.cleared || []).length}</span><br>
    Account created: <span class="dim">${new Date((s.created_at || 0) * 1000).toLocaleDateString()}</span>
  `;
}

function confirmPrestige() {
  const s = G.state;
  showModal(`
    <h2>// BURN IDENTITY?</h2>
    <p class="small">This resets your level, credits, data, scripts and skills.
    You gain a permanent <span class="amber">+${s.prestige_gain}</span> output multiplier
    (total becomes x${(s.prestige_mult + s.prestige_gain).toFixed(2)}).</p>
    <p class="small dim mt">Reputation, research and cleared targets are kept.</p>
    <div class="flex mt">
      <button class="btn danger" onclick="doPrestige()">Yes, burn it</button>
      <button class="btn" onclick="hideModal()">Cancel</button>
    </div>
  `);
}

async function doPrestige() {
  try {
    const data = await api("/api/prestige", "POST");
    hideModal();
    if (data.ok) {
      G.state = data.state;
      await refreshContent();
      render();
      toast(`Identity burned. Multiplier is now x${data.state.prestige_mult}.`);
    } else {
      toast(data.error || "Prestige failed.", true);
    }
  } catch (e) {
    toast(e.message, true);
  }
}

async function layLow() {
  try {
    const data = await api("/api/laylow", "POST");
    if (data.state) G.state = data.state;
    render();
    if (data.ok) toast("Heat reduced to zero. Stay quiet.");
    else toast(data.error || "Failed.", true);
  } catch (e) {
    toast(e.message, true);
  }
}

// ---------- tabs ---------------------------------------------------------------------------

function switchTab(name) {
  G.currentTab = name;
  document.querySelectorAll(".tabs button").forEach(b =>
    b.classList.toggle("active", b.dataset.tab === name));
  document.querySelectorAll(".tab-page").forEach(p =>
    p.classList.toggle("hidden", p.id !== "tab-" + name));
  if (name === "targets") renderTargets();
  if (name === "hack") renderHack();
  if (name === "scripts") renderScripts();
  if (name === "skills") renderSkills();
  if (name === "prestige") renderPrestige();
}

// ---------- boot -----------------------------------------------------------------------------

async function boot() {
  // tab buttons
  document.querySelectorAll(".tabs button").forEach(b =>
    b.addEventListener("click", () => switchTab(b.dataset.tab)));
  $("logout-btn").addEventListener("click", async (e) => {
    e.preventDefault();
    await api("/api/logout", "POST");
    window.location.href = "/login";
  });
  $("laylow-btn").addEventListener("click", layLow);
  $("modal-backdrop").addEventListener("click", (e) => {
    if (e.target === $("modal-backdrop")) hideModal();
  });

  await refreshContent();
  await refreshState();

  // poll: fast during an active hack, slow otherwise
  schedulePoll();
}

function schedulePoll() {
  clearTimeout(G.pollTimer);
  const hackActive = G.state && G.state.hack && G.state.hack.status === "active";
  const interval = hackActive ? 4000 : 8000;
  G.pollTimer = setTimeout(async () => {
    await refreshState();
    schedulePoll();
  }, interval);
}

document.addEventListener("DOMContentLoaded", boot);
