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
  if (resp.status === 403 && resp.headers.get("X-Setup-Required")) {
    window.location.href = "/setup";
    throw new Error("setup required");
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

// ---------- contextual hints (first-time explanations per screen) ----------

const HINTS = {
  targets: {
    title: "// CHOOSING A TARGET",
    html: `<p>Every target has a <span class="red">firewall</span> — think of it as the target's
           <b>health bar</b>. Bring it to 0 to win.</p>
           <p class="mt">While you hack, your <span class="amber">trace</span> (how close they are to
           catching <b>you</b>) goes up each turn. If it hits 100%, you lose.</p>
           <p class="mt">The coloured tags show difficulty: <span class="green">green</span> = easy,
           <span class="blue">blue</span> = even, <span class="amber">amber</span> = hard,
           <span class="red">red</span> = deadly. Harder targets give better loot but fight back harder.
           Some need a minimum <b>level</b> or <b>reputation</b> — you'll see that listed per target.</p>`,
  },
  hack: {
    title: "// HOW HACKING WORKS",
    html: `<p>Each turn you get <span class="green">AP</span> (action points) — your moves.
           Spend them on three kinds of actions:</p>
           <p class="mt"><span class="red">■ Exploits</span> — damage the firewall, but raise your trace. Your main attacks.</p>
           <p><span class="blue">■ Stealth</span> — lower your trace. No damage, but keeps you hidden.</p>
           <p><span class="amber">■ Utility</span> — <kbd>Port Scan</kbd> reveals which attack is extra
           effective against this target (a <b>weakness</b>, shown as x2/x3).</p>
           <p class="mt"><b>Win:</b> firewall to <span class="red">0</span> before trace hits
           <span class="amber">100%</span> or you run out of turns. Out of AP? Press <kbd>End Turn</kbd>
           — then the target counterattacks and your trace rises.</p>
           <p class="mt"><b>Tip:</b> alternate different attacks for a <b>combo</b> bonus, and don't spam
           one attack — the target <b>adapts</b> and takes less damage.</p>`,
  },
  scripts: {
    title: "// PASSIVE INCOME (SCRIPTS)",
    html: `<p>Scripts are little programs that earn <span class="green">credits</span> and
           <span class="blue">data</span> for you <b>24/7 — even while you're offline</b>
           (up to a few hours, more via skills).</p>
           <p class="mt">Each script you buy makes the <b>next one pricier</b>. Use <kbd>Max</kbd> to buy
           as many as you can afford. Reinvest your hack loot here to grow faster — this is how you snowball.</p>`,
  },
  skills: {
    title: "// SKILLS & RESEARCH",
    html: `<p>Every time you <b>level up</b> you get a <span class="green">skill point</span>.
           Spend them in four branches:</p>
           <p class="mt"><span class="red">Black Hat</span> (more damage/AP) ·
           <span class="blue">Ghost</span> (stealth/loot) ·
           <span class="amber">Architect</span> (idle income) ·
           <span class="green">Sentinel</span> (defence against raids).</p>
           <p class="mt"><span class="blue">Research</span> spends <span class="blue">data</span> to unlock
           new, stronger attacks — you'll need them for harder targets.</p>`,
  },
  loot: {
    title: "// LOOT & RARITY",
    html: `<p>Winning hacks can drop items. They come in five rarities, from common to legendary:</p>
           <p class="mt"><span style="color:#9aa89a">Common</span> →
           <span style="color:#33ff66">Uncommon</span> →
           <span style="color:#55aaff">Rare</span> →
           <span style="color:#cc66ff">Epic</span> →
           <span style="color:#ffaa00">Legendary</span></p>
           <p class="mt"><span class="green">Gear</span> can be equipped (max 3 at a time) for permanent
           bonuses — higher-<b>level</b> gear is stronger. <span class="amber">Titles</span> are just for
           show next to your name. Harder targets drop better loot, so hunt that
           <span style="color:#ffaa00">Legendary</span>!</p>`,
  },
  prestige: {
    title: "// IDENTITY, HEAT & DEFENCE",
    html: `<p><span class="amber">Heat</span> is how much attention the police have on you.
           Hacking raises it. At <span class="red">100%</span> they raid you and you lose credits.
           Use <kbd>Lay Low</kbd> (costs credits) to cool down.</p>
           <p class="mt"><b>Offline raids:</b> while you're away, others may hack <b>you</b> and steal
           credits. Firewall/antivirus gear and the <span class="green">Sentinel</span> skill reduce this.</p>
           <p class="mt"><span class="green">Burn Identity</span> (prestige) resets your level &amp; scripts
           for a <span class="amber">permanent multiplier</span>. You keep your reputation, research and items.
           You can do this forever.</p>`,
  },
  store: {
    title: "// STORE, BLACK MARKET & CRATES",
    html: `<p>Spend <span class="green">credits</span> on gear, scripts and rare exploits.
           The stock <span class="amber">rotates every few hours</span>, so log back in for new items.
           Gear here has a <b>level</b> — higher level = stronger but much pricier.</p>
           <p class="mt">The <span class="amber">Black Market</span> has ultra-rare legendaries.
           Sell <span class="blue">duplicate gear</span> at the bottom for credits.</p>
           <p class="mt">📦 <b>Crypto Crates</b>: gamble <span class="amber">₿ crypto</span> (earned in
           🔌 Ports) for a chance at permanent upgrades. Usually you get credits/XP — rarely the big ones.</p>`,
  },
  bank: {
    title: "// BANK HEIST (CODEBREAKER)",
    html: `<p>A logic puzzle. The bank has a secret <b>code</b> (a row of digits). You guess, and after
           each guess you learn two things:</p>
           <p class="mt"><span class="green">exact</span> = how many digits are right <b>and</b> in the
           right position. <span class="amber">partial</span> = right digit but <b>wrong</b> position.</p>
           <p class="mt">Use those clues to narrow it down (like the game Mastermind). Fewer guesses =
           bigger reward. Max <span class="amber">3 heists per hour</span>, but the loot beats normal hacking.</p>`,
  },
  ports: {
    title: "// PORT OVERRIDE (FIREWALL GRID)",
    html: `<p>A grid puzzle. <b>Goal: make every port <span class="green">green ○</span></b> (shut).
           <span class="red">◉ red</span> = a port that's still open and must be closed.</p>
           <p class="mt">Clicking a port flips <b>that port AND its neighbours</b> (up/down/left/right)
           to the other colour. So think ahead — one click changes several ports at once.</p>
           <p class="mt">Solve in fewer moves than <span class="amber">par</span> for bonus
           <span class="amber">₿ crypto</span>, which you gamble in the Store's 📦 Crates.
           Max <span class="amber">5 grids per hour</span>.</p>`,
  },
};

function maybeShowHint(tab) {
  const s = G.state;
  if (!s || !HINTS[tab]) return;
  const seen = s.seen_hints || [];
  if (seen.includes(tab)) return;
  const box = $("hint-" + tab);
  if (!box) return;
  const h = HINTS[tab];
  box.innerHTML = `<h3>${h.title}</h3>${h.html}
    <button class="btn small hint-dismiss" onclick="dismissHint('${tab}')">Got it</button>`;
  box.classList.remove("hidden");
}

async function dismissHint(tab) {
  const box = $("hint-" + tab);
  if (box) box.classList.add("hidden");
  if (G.state) {
    G.state.seen_hints = G.state.seen_hints || [];
    if (!G.state.seen_hints.includes(tab)) G.state.seen_hints.push(tab);
  }
  try { await api("/api/hints/seen", "POST", { hint_id: tab }); } catch (e) {}
}

// ---------- state ------------------------------------------------------------

async function refreshState() {
  try {
    const data = await api("/api/state");
    const gains = data.gains || { elapsed: 0, credits: 0, data: 0 };
    G.state = data;

    // random idle event notification
    if (gains.event && !G.firstLoad) {
      toast(`⚡ ${gains.event.msg}`, gains.event.kind !== "good");
    }
    // offline raid notification
    if (data.raid) {
      showModal(`
        <h2 class="red">// YOU'VE BEEN HACKED</h2>
        <p class="small">While you were away <b>${data.raid.offline_hours}h</b>, an attacker breached your system.</p>
        <div class="big red">−${fmt(data.raid.stolen)} credits</div>
        <p class="dim small">Upgrade your <span class="green">Sentinel</span> firewall and buy antivirus in the Store to reduce future raids.
        You can attempt a <span class="blue">trace-back</span> in the Identity tab to recover part of it.</p>
        <button class="btn primary block mt" onclick="hideModal()">Secure my system</button>
      `);
    }
    // achievement notifications (from any action response)
    if (data.achievements_unlocked) {
      data.achievements_unlocked.forEach(a => {
        toast(`🏆 Achievement: ${a.name}`, false);
      });
    }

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

// ---------- rendering ----------------------------------------------------------

function render() {
  const s = G.state;
  if (!s) return;
  const r = s.resources;

  $("whoami").innerHTML = esc(s.user.username) +
    (s.user.title ? `<span class="player-title">«${esc(s.user.title)}»</span>` : "") +
    (s.user.is_admin ? ' <span class="dim small">(admin)</span>' : "");
  $("admin-link").classList.toggle("hidden", !s.user.is_admin);

  $("res-credits").textContent = fmt(r.credits);
  $("rate-credits").textContent = s.rates.credits > 0 ? `+${fmt(s.rates.credits)}/s` : "";
  $("res-data").textContent = fmt(r.data);
  $("res-crypto").textContent = fmt(r.crypto || 0);
  $("res-crypto-sub").textContent = (r.crypto || 0) > 0 ? "premium currency" : "earn via Port Override";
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
  $("tabbtn-hack").classList.toggle("hidden", !s.hack);
  $("hack-badge").classList.toggle("hidden", !hackActive);

  renderDashboard();
  if (G.currentTab === "targets") renderTargets();
  if (G.currentTab === "hack") renderHack();
  if (G.currentTab === "scripts") renderScripts();
  if (G.currentTab === "skills") renderSkills();
  if (G.currentTab === "loot") renderLoot();
  if (G.currentTab === "store") renderStore();
  if (G.currentTab === "bank") renderBank();
  if (G.currentTab === "ports") renderPorts();
  if (G.currentTab === "prestige") renderPrestige();
  if (G.currentTab === "ranks") renderRanks();
  if (G.currentTab === "help") renderHelp();

  // loot tab badge: show inventory count
  const invCount = (s.inventory || []).length;
  const lootBadge = $("loot-badge");
  if (lootBadge) {
    lootBadge.textContent = invCount;
    lootBadge.classList.toggle("hidden", invCount === 0);
    lootBadge.style.background = "var(--blue)";
  }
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
  }).join("");  $("event-log").innerHTML = log || '<div class="dim">No events yet. Go hack something.</div>';
}

// ---------- targets / enemy board ---------------------------------------------------------

const TIER_COLORS = { easy: "#33ff66", even: "#55aaff", hard: "#ffcc55", deadly: "#ff5555" };

async function renderTargets() {
  const s = G.state;
  let boardData;
  try { boardData = await api("/api/board"); } catch (e) { return; }
  const board = boardData.board || [];
  const storyData = await api("/api/targets");
  const story = storyData.targets || [];
  const cleared = new Set(s.cleared || []);
  const boardCleared = new Set([...(s.board_cleared || []), ...(s.cleared || [])]);
  const hackActive = s.hack && s.hack.status === "active";

  // cooldown info
  const now = Math.floor(Date.now() / 1000);
  const elapsed = now - (boardData.board_updated || 0);
  const cdLeft = Math.max(0, (boardData.refresh_cooldown || 30) - elapsed);
  const refreshLabel = cdLeft > 0
    ? `Refresh (${boardData.refresh_cost} cr)`
    : "↻ Refresh board";

  const enemyCard = (e) => {
    const mod = e.modifier && e.modifier !== "none";
    const tierColor = TIER_COLORS[e.tier_label] || "#6a8a6a";
    const isCleared = boardCleared.has(e.id);
    return `
      <div class="card ${isCleared ? "cleared" : ""}" ${isCleared ? 'style="opacity:0.45"' : ""}>
        <div class="row">
          <div class="title">${esc(e.name)} ${isCleared ? '<span class="tag green">cleared</span>' : ""}</div>
          <span class="tag" style="color:${tierColor};border-color:${tierColor}">${e.tier_label}</span>
        </div>
        ${mod ? `<div class="small" style="color:var(--amber)">⚠ ${esc(e.desc)}</div>` : `<div class="desc">${esc(e.desc)}</div>`}
        <div class="small dim">
          Firewall: <span class="red">${fmt(e.firewall)}</span> ·
          Turns: ${e.turn_limit} ·
          ${mod ? `<span class="amber">modifier!</span>` : ""}
        </div>
        <div class="row mt">
          <div class="small">
            <span class="tag green">${fmt(e.loot.credits)} cr</span>
            <span class="tag blue">${fmt(e.loot.data)} data</span>
            <span class="tag">${fmt(e.loot.xp)} xp</span>
          </div>
          ${isCleared
            ? `<button class="btn small" disabled>Cleared</button>`
            : `<button class="btn small primary" onclick="startHack('${esc(e.id)}')"
                ${hackActive ? "disabled" : ""}>Hack</button>`}
        </div>
      </div>`;
  };

  const storyCard = (t) => {
    const isCleared = cleared.has(t.id);
    const tierLabel = ["Story", "Corporate", "Government", "Black Vault", "Endgame"][t.tier] || "Story";
    return `
      <div class="card ${isCleared ? "cleared" : ""}">
        <div class="row">
          <div class="title">${esc(t.name)} ${isCleared ? '<span class="tag green">cleared</span>' : ""}</div>
          <span class="tag blue">${tierLabel}</span>
        </div>
        <div class="desc">${esc(t.desc)}</div>
        <div class="small dim">Firewall: <span class="red">${fmt(t.firewall)}</span> · Req: level ${t.req_level}${t.req_rep ? `, ${t.req_rep} rep` : ""}</div>
        <div class="row mt">
          <div class="small">
            <span class="tag green">${fmt(t.loot.credits)} cr</span>
            <span class="tag amber">${fmt(t.loot.rep)} rep</span>
          </div>
          <button class="btn small" onclick="startHack('${t.id}')" ${hackActive ? "disabled" : ""}>${isCleared ? "Re-hack" : "Hack"}</button>
        </div>
      </div>`;
  };

  $("targets-list").innerHTML = `
    <div class="flex mb">
      <h2 style="flex:1">// ENEMY BOARD <span class="dim">— scan & pick your fight</span></h2>
      <button class="btn small" id="refresh-board-btn" onclick="refreshBoard()"
        ${hackActive ? "disabled" : ""}>${refreshLabel}</button>
    </div>
    <p class="dim small mb">Enemies scale around your level — <span style="color:#33ff66">green</span> is easy,
    <span style="color:#ff5555">red</span> is likely too tough. Some carry a <span class="amber">modifier</span> that changes the fight.</p>
    <div class="inv-grid">${board.map(enemyCard).join("")}</div>
    <h2 class="mt" style="margin-top:22px">// STORY TARGETS <span class="dim">— fixed progression</span></h2>
    ${story.map(storyCard).join("") || '<p class="dim small">No story targets unlocked yet.</p>'}
  `;
}

async function refreshBoard() {
  try {
    const data = await api("/api/board/refresh", "POST");
    if (data.ok) {
      toast("New targets scanned.");
      renderTargets();
    } else {
      toast(data.error || "Refresh failed.", true);
    }
  } catch (e) { toast(e.message, true); }
}

async function startRandomHack(enemy) {
  try {
    await api("/api/hack/start", "POST", { target_id: enemy.id, enemy });
    await refreshState();
    switchTab("hack");
  } catch (e) {
    toast(e.message, true);
  }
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

  const lootHtml = t.loot ? `
    <div class="small dim center mb">
      Telemetry: <span class="green">${fmt(t.loot.credits)} cr</span> ·
      <span class="blue">${fmt(t.loot.data)} data</span> ·
      ${fmt(t.loot.xp)} xp · <span class="amber">${fmt(t.loot.rep)} rep</span>
      · trace +${t.trace_rate}/turn
      <span class="tag green">Deep Scan: +15% crit, -15% trace</span>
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

    // rarity drop reveal
    let dropHtml = "";
    if (h.drop) {
      const d = h.drop;
      const rc = RARITY_COLORS[d.rarity] || "#9aa89a";
      const cacheMsg = d.cache_gained
        ? Object.entries(d.cache_gained).map(([k, v]) => `+${fmt(v)} ${k}`).join(", ")
        : "";
      dropHtml = `
        <div class="drop-reveal rarity-${d.rarity}" style="--rc:${rc}">
          <div class="drop-rarity">${d.rarity} drop!</div>
          <div class="drop-icon">${d.icon}</div>
          <div class="drop-name">${esc(d.name)}</div>
          <div class="drop-desc">${esc(d.desc)}</div>
          ${cacheMsg ? `<div class="small green mt">${cacheMsg}</div>` : ""}
          ${d.kind === "gear" ? '<div class="small dim mt">→ Equip it in the Loot tab</div>' : ""}
        </div>`;
    }

    // achievements unlocked during this hack
    let achHtml = "";
    if (h.achievements_unlocked && h.achievements_unlocked.length) {
      achHtml = h.achievements_unlocked.map(a => `
        <div class="drop-reveal" style="--rc:var(--amber)">
          <div class="drop-icon">${a.icon}</div>
          <div class="drop-name" style="color:var(--amber)">🏆 ${esc(a.name)}</div>
          <div class="drop-desc">${esc(a.desc)}</div>
          <div class="small amber mt">${rewardText(a.reward)}</div>
        </div>`).join("");
    }

    resultHtml = `
      <div class="center mt">
        <p class="${cls}" style="font-size:1.15rem;font-weight:bold">${title}</p>
        ${h.loss_reason ? `<p class="dim small">${esc(h.loss_reason)}</p>` : ""}
        ${lootLines.length ? `<p class="mt">${lootLines.join(" · ")}</p>` : ""}
      </div>
      ${dropHtml}
      ${achHtml}
      <button class="btn primary block mt" onclick="closeHack()">Continue</button>`;
  }

  const actionMeta = (a) => {
    let m = a.ap + " AP";
    if (a.cooldown > 0) m += " · ⏳ " + a.cooldown;
    if (a.damage) m += " · " + a.damage + " dmg · +" + a.trace + "% trace";
    if (a.trace_reduce) m += " · -" + a.trace_reduce + "% trace";
    return m;
  };
  const actionReason = (a) => (a.disabled && a.disabled_reason)
    ? '<span class="ameta" style="color:var(--amber)">' + esc(a.disabled_reason) + "</span>"
    : "";
  const actionTitle = (a) => (a.disabled && a.disabled_reason) ? esc(a.disabled_reason) : "";

  const actionsHtml = h.status === "active" ? `
    <div class="ap-dots">${apDots}</div>
    <div class="small center dim mb">${h.ap}/${h.ap_max} AP · Turn ${h.turn}/${h.turn_limit}${
      h.combo > 0 ? ` · <span style="color:var(--amber)">🔥 combo x${h.combo} (+${h.combo * 8}% dmg)</span>` : ""}</div>
    <div class="small center dim mb" style="margin-top:-6px">Tip: wissel aanvallen af voor combo · herhalen bouwt resistentie op</div>
    <div class="action-grid">
      ${h.actions.map(a => `
        <button class="btn action-btn ${a.kind}" data-action="${a.id}"
          onclick="hackAction('${a.id}')" ${a.disabled ? "disabled" : ""}
          title="${actionTitle(a)}">
          <span class="aname">${esc(a.name)}</span>
          <span class="ameta">${actionMeta(a)}</span>
          ${actionReason(a)}
        </button>`).join("")}
    </div>
    <button class="btn block mt" onclick="endTurn()">End Turn ▸ (target counterattacks)</button>
  ` : resultHtml;

  const logHtml = h.log.map(l => `<div class="${l.kind}">${esc(l.msg)}</div>`).join("");

  el.innerHTML = `
    <div class="hack-target">
      <div class="name">${esc(t.name)}</div>
      ${t.modifier_info && t.modifier !== "none" ? `
        <div class="small" style="color:${t.modifier_info.color};margin:4px 0">
          ${t.modifier_info.icon} <b>${esc(t.modifier_info.name)}</b> — ${esc(t.modifier_info.desc)}
        </div>` : ""}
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

// ---------- loot / inventory / achievements -------------------------------------

const RARITY_COLORS = {
  common: "#9aa89a", uncommon: "#33ff66", rare: "#55aaff",
  epic: "#cc66ff", legendary: "#ffaa00",
};

function effectSummary(effect, level) {
  // Scale displayed stats by the item level so they match real in-game values.
  const lf = level ? (1 + 0.30 * (Math.max(1, level) - 1)) : 1;
  const parts = [];
  const pct = (v) => `${v >= 0 ? "+" : ""}${Math.round(v * lf * 100)}%`;
  if (effect.loot_mult) parts.push(`${pct(effect.loot_mult)} loot`);
  if (effect.idle_mult) parts.push(`${pct(effect.idle_mult)} idle output`);
  if (effect.damage_mult) parts.push(`${pct(effect.damage_mult)} exploit damage`);
  if (effect.trace_mult) parts.push(`${pct(effect.trace_mult)} trace gain`);
  if (effect.crit_chance) parts.push(`${pct(effect.crit_chance)} crit chance`);
  if (effect.credits_mult_perm) parts.push(`${pct(effect.credits_mult_perm)} hack credits`);
  if (effect.data_mult_perm) parts.push(`${pct(effect.data_mult_perm)} data`);
  if (effect.all_mult) parts.push(`${pct(effect.all_mult)} ALL output`);
  if (effect.firewall) parts.push(`+${Math.round(effect.firewall * lf)} firewall`);
  if (effect.antivirus) parts.push(`+${Math.round(effect.antivirus * lf)} antivirus`);
  if (effect.luck) parts.push(`+${(effect.luck * lf).toFixed(1)} luck`);
  return parts.join(", ");
}

function levelBadge(i) {
  return (i.kind === "gear" && i.level && i.level > 1)
    ? `<span class="tag amber">lvl ${i.level}</span>` : "";
}

async function renderLoot() {
  const s = G.state;
  let data;
  try { data = await api("/api/inventory"); } catch (e) { return; }
  const inv = data.items || [];

  $("inv-count").textContent = `${inv.length} item${inv.length === 1 ? "" : "s"}`;
  $("inv-equipped").textContent = `${data.equipped_count}/${data.max_equipped}`;

  // inventory
  const gear = inv.filter(i => i.kind === "gear");
  const titles = inv.filter(i => i.kind === "title");
  const caches = inv.filter(i => i.kind === "cache");

  let html = "";
  if (inv.length === 0) {
    html = '<p class="dim small">No items yet. Win hacks to find loot — higher-tier targets drop better rarities.</p>';
  }
  const itemCard = (i) => `
    <div class="card rarity-card rarity-${i.rarity} inv-item ${i.equipped ? "equipped" : ""}">
      <div class="row">
        <div class="title"><span class="icon">${i.icon}</span><span class="rname">${esc(i.name)}</span>
          <span class="rarity-tag">${i.rarity}</span>
          ${levelBadge(i)}
          ${i.equipped ? '<span class="equipped-badge">· equipped</span>' : ""}
        </div>
      </div>
      <div class="desc">${esc(i.desc)}</div>
      ${i.kind === "gear" ? `<div class="small" style="color:${RARITY_COLORS[i.rarity]}">${esc(effectSummary(i.effect, i.level))}</div>` : ""}
      ${i.kind === "gear" ? `
        <div class="row mt">
          <button class="btn small ${i.equipped ? "danger" : "primary"}" onclick="equipItem('${i.uid}')">
            ${i.equipped ? "Unequip" : "Equip"}
          </button>
        </div>` : ""}
      ${i.kind === "title" ? `
        <div class="row mt">
          <button class="btn small" onclick="setTitle('${esc(i.effect.title)}')"
            ${s.user.title === i.effect.title ? "disabled" : ""}>
            ${s.user.title === i.effect.title ? "Active" : "Wear title"}
          </button>
        </div>` : ""}
    </div>`;

  if (gear.length) html += `<h3 class="small dim mb">// GEAR</h3><div class="inv-grid">${gear.map(itemCard).join("")}</div>`;
  if (titles.length) html += `<h3 class="small dim mb mt">// TITLE ITEMS</h3><div class="inv-grid">${titles.map(itemCard).join("")}</div>`;
  if (caches.length) html += `<p class="small dim mt">${caches.length} cache item${caches.length === 1 ? "" : "s"} already claimed (instant bonuses).</p>`;
  $("inventory-list").innerHTML = html;

  // titles row
  const ownedTitles = data.titles || [];
  $("titles-list").innerHTML = ownedTitles.length === 0
    ? '<p class="dim">No titles yet. Rare+ drops can contain titles.</p>'
    : `<div class="flex">
        <button class="btn small ${!data.active_title ? "primary" : ""}" onclick="setTitle(null)">None</button>
        ${ownedTitles.map(t => `
          <button class="btn small ${data.active_title === t ? "primary" : ""}"
            onclick="setTitle('${esc(t)}')">${esc(t)}</button>`).join("")}
      </div>`;

  // achievements
  let ach;
  try { ach = await api("/api/achievements"); } catch (e) { return; }
  const list = ach.achievements || [];
  const unlockedCount = list.filter(a => a.unlocked).length;
  $("ach-count").textContent = `${unlockedCount}/${list.length}`;
  $("achievements-list").innerHTML = list.map(a => `
    <div class="ach-row ${a.unlocked ? "unlocked" : "locked"}">
      <div class="aicon">${a.unlocked ? a.icon : "🔒"}</div>
      <div style="flex:1">
        <div class="aname">${esc(a.name)}</div>
        <div class="adesc">${esc(a.desc)}</div>
        <div class="areward">${rewardText(a.reward)}</div>
      </div>
    </div>`).join("");
}

function rewardText(reward) {
  if (!reward) return "";
  const parts = [];
  if (reward.credits) parts.push(`${fmt(reward.credits)} credits`);
  if (reward.data) parts.push(`${fmt(reward.data)} data`);
  if (reward.skill_points) parts.push(`${reward.skill_points} SP`);
  return parts.length ? "Reward: " + parts.join(", ") : "";
}

async function equipItem(uid) {
  try {
    const data = await api("/api/inventory/equip", "POST", { uid });
    if (data.state) G.state = data.state;
    render();
    if (data.ok) toast(data.equipped ? `${data.item} equipped.` : `${data.item} unequipped.`);
    else toast(data.error || "Failed.", true);
  } catch (e) { toast(e.message, true); }
}

async function setTitle(title) {
  try {
    const data = await api("/api/inventory/title", "POST", { title });
    if (data.state) G.state = data.state;
    render();
    if (data.ok) toast(title ? `Title set: ${title}` : "Title cleared.");
    else toast(data.error || "Failed.", true);
  } catch (e) { toast(e.message, true); }
}

// ---------- prestige / identity ----------------------------------------------------------

function renderPrestige() {
  const s = G.state;
  const gain = s.prestige_gain;
  renderDefense();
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

// ---------- leaderboard / ranks ---------------------------------------------------------

async function renderRanks() {
  const tbody = $("ranks-tbody");
  if (!tbody) return;
  let data;
  try { data = await api("/api/leaderboard"); } catch (e) { return; }
  const ops = data.operators || [];
  tbody.innerHTML = ops.map((o, idx) => `
    <tr class="${o.is_me ? "me-row" : ""}">
      <td data-label="#">${idx + 1}</td>
      <td data-label="Operator">
        <span class="${o.is_me ? "green" : ""}">${esc(o.username)}</span>
        ${o.title ? `<span class="player-title">«${esc(o.title)}»</span>` : ""}
      </td>
      <td data-label="Level">${o.level}</td>
      <td data-label="Prestige">${o.prestiges > 0 ? `<span class="amber">${o.prestiges} (x${o.prestige_mult})</span>` : '<span class="dim">0</span>'}</td>
      <td data-label="Cleared">${o.cleared}</td>
      <td data-label="Hacks Won">${o.hacks_won}</td>
      <td data-label="Rep">${fmt(o.rep)}</td>
    </tr>`).join("") || '<tr><td colspan="7" class="dim">No operators yet.</td></tr>';
}

// ---------- store -------------------------------------------------------------------

function fmtDur(sec) {
  sec = Math.max(0, Math.floor(sec));
  const h = Math.floor(sec / 3600), m = Math.floor((sec % 3600) / 60);
  return h > 0 ? `${h}h ${m}m` : `${m}m`;
}

async function renderStore() {
  let data;
  try { data = await api("/api/store"); } catch (e) { return; }
  $("store-rotate").textContent = fmtDur(data.rotate_in);
  $("store-bm-rotate").textContent = fmtDur(data.black_market_in);

  const card = (i, isBM) => `
    <div class="card rarity-card rarity-${i.rarity}">
      <div class="row">
        <div class="title"><span class="icon">${i.icon}</span><span class="rname">${esc(i.name)}</span>
          <span class="rarity-tag">${i.rarity}</span>${levelBadge(i)}${i.owned ? '<span class="tag green">owned</span>' : ""}</div>
      </div>
      <div class="desc">${esc(i.desc)}</div>
      ${i.kind === "gear" ? `<div class="small" style="color:${RARITY_COLORS[i.rarity]}">${esc(effectSummary(i.effect, i.level))}</div>` : ""}
      <div class="row">
        <span class="small ${data.credits >= i.price ? "green" : "red"}">${fmt(i.price)} cr${
          i.base_price && i.price > i.base_price ? ` <span class="dim">(base ${fmt(i.base_price)})</span>` : ""}</span>
        <button class="btn small primary" onclick="buyStoreItem('${i.id}')"
          ${data.credits < i.price ? "disabled" : ""}>Buy</button>
      </div>
    </div>`;

  $("store-list").innerHTML = `<div class="inv-grid">${(data.stock || []).map(i => card(i, false)).join("")}</div>`;
  $("store-bm-list").innerHTML = `<div class="inv-grid">${(data.black_market || []).map(i => card(i, true)).join("")}</div>`;

  // sell duplicates
  const s = G.state;
  const inv = s.inventory || [];
  const counts = {};
  inv.forEach(i => { counts[i.id] = (counts[i.id] || 0) + 1; });
  const sellable = inv.filter(i => counts[i.id] > 1 && !i.equipped && i.kind === "gear");
  $("store-sell-list").innerHTML = sellable.length === 0
    ? '<p class="dim small">No duplicate gear to sell. Win hacks to find more loot.</p>'
    : `<div class="inv-grid">${sellable.map(i => `
        <div class="card rarity-card rarity-${i.rarity}">
          <div class="title"><span class="icon">${i.icon}</span><span class="rname">${esc(i.name)}</span></div>
          <div class="row mt">
            <span class="dim small">duplicate</span>
            <button class="btn small" onclick="sellStoreItem('${i.uid}')">Sell</button>
          </div>
        </div>`).join("")}</div>`;
  renderCryptoExchange();
}

async function buyStoreItem(itemId) {
  try {
    const data = await api("/api/store/buy", "POST", { item_id: itemId });
    if (data.state) G.state = data.state;
    renderStore(); render();
    if (data.ok) toast(`Bought ${data.item}.`);
    else toast(data.error || "Purchase failed.", true);
  } catch (e) { toast(e.message, true); }
}

async function sellStoreItem(uid) {
  try {
    const data = await api("/api/store/sell", "POST", { uid });
    if (data.state) G.state = data.state;
    renderStore(); render();
    if (data.ok) toast(`Sold ${data.item} for ${fmt(data.earned)} credits.`);
    else toast(data.error || "Sale failed.", true);
  } catch (e) { toast(e.message, true); }
}

// ---------- bank / codebreaker ---------------------------------------------------------

let cbSelection = [];   // current code being entered

// ---------- help / explanation -------------------------------------------------

const GLOSSARY = [
  ["Credits", "The main money in the game. Earn it by hacking targets and with idle scripts. Spend it on scripts, gear and store items."],
  ["Data", "A second resource, shown in blue. You spend it on Research to unlock new attacks. Earned by hacking and scripts."],
  ["Crypto (₿)", "A rare premium currency. You only earn it in the 🔌 Ports puzzle. Spend it on 📦 Crates in the Store for permanent upgrades."],
  ["Firewall", "The 'health bar' of a target. Bring it to 0 to win the hack. Shown in red."],
  ["Trace", "How close the target is to catching YOU. It rises each turn and when you attack. If it hits 100% you lose. Shown in amber. Keep it low!"],
  ["AP (Action Points)", "Your moves per turn. Every attack costs AP. You get a few each turn (base 3, more via the Overclock skill). When AP is gone, press End Turn."],
  ["Exploit", "An attack that damages the firewall but raises your trace. The red actions."],
  ["Stealth", "A move that lowers your trace instead of damaging. The blue actions. Use them to stay hidden."],
  ["Utility", "Support actions like Port Scan (reveals weaknesses) and Deep Scan. The amber actions."],
  ["Weakness", "Some targets take extra damage from a specific exploit (shown as x2, x3…). Scan to discover them."],
  ["Resistance", "If you use the SAME attack repeatedly on one target, it adapts and takes less damage. Rotate your attacks!"],
  ["Combo", "Alternating between different attacks builds a damage bonus (up to +40%). Repeating the same attack resets it."],
  ["Turn", "One round of a hack. You spend AP, then press End Turn and the target counterattacks (trace goes up)."],
  ["Heat", "How much attention the police have on you. Hacking raises it. At 100% you get raided and lose credits. Use Lay Low to cool down."],
  ["Reputation (rep)", "A score for beating story targets. Some targets require a minimum rep to attempt."],
  ["Level & XP", "You gain XP from hacks. Level up to get skill points and unlock harder targets. Levels go on forever."],
  ["Skill Point", "Earned each level. Spend them in the Skills tab on permanent bonuses (damage, stealth, idle income, defence)."],
  ["Scripts", "Automated programs that earn credits/data for you 24/7, even while offline. Buy them in the Scripts tab. Each next one costs more."],
  ["Loot / Rarity", "Items dropped by targets. Five rarities: Common → Uncommon → Rare → Epic → Legendary. Better targets drop better loot."],
  ["Gear", "Equippable items (max 3) giving permanent bonuses. Higher-level gear is stronger."],
  ["Prestige / Burn Identity", "Reset your level and scripts for a permanent multiplier. You keep reputation, research and items. Repeatable forever."],
  ["Offline raids", "While you're away, others may hack YOU and steal credits. Firewall/antivirus gear and the Sentinel skill reduce this."],
  ["Par", "In the Ports puzzle: the target number of moves. Solve in fewer moves than par for bonus crypto."],
];

const HELP_SECTIONS = [
  ["The goal", `
    <p>You play a hacker climbing from nobody to legend. There is no end — levels go on forever.
    You become stronger by <b>hacking targets</b> (active) and by building <b>idle scripts</b> that earn while you're away (passive).</p>`],
  ["The two loops", `
    <p><b>1. Active hacking (Targets tab):</b> pick a target, then fight its firewall turn-by-turn.
    Spend AP on attacks, watch your trace, and win before you're caught.</p>
    <p><b>2. Idle income (Scripts tab):</b> buy scripts that generate credits &amp; data 24/7.
    Reinvest your hack loot here to grow faster.</p>
    <p><b>3. Puzzles (Bank &amp; Ports tabs):</b> two mini-games for big rewards —
    the Bank Heist (deduction) and Port Override (a grid puzzle) that earns crypto.</p>`],
  ["How a hack works", `
    <p>Each turn you get <b>AP</b> (action points). Spend them on:</p>
    <ul style="margin:6px 0 6px 18px;line-height:1.8">
      <li><span class="red">Exploits</span> — damage the firewall, but raise trace.</li>
      <li><span class="blue">Stealth</span> — lower your trace (no damage).</li>
      <li><span class="amber">Utility</span> — scan to reveal weaknesses.</li>
    </ul>
    <p>When you're out of AP, press <b>End Turn</b> — the target raises your trace.
    Win by bringing the firewall to 0 before trace hits 100% or you run out of turns.</p>
    <p><b>Tip:</b> alternate different attacks for a combo bonus, and don't spam one attack (the target adapts).</p>`],
  ["Making progress", `
    <p>Win hacks → earn credits, data, XP and loot → buy scripts &amp; skills → unlock harder targets → earn more.
    Stuck? Do the Bank/Ports puzzles for a boost, or lay low if your heat is high.</p>`],
];

function renderHelp() {
  const el = $("help-content");
  if (!el) return;
  const glossaryHtml = GLOSSARY.map(([term, def]) => `
    <div class="help-term">
      <div class="help-term-name">${esc(term)}</div>
      <div class="help-term-def">${esc(def)}</div>
    </div>`).join("");
  const sectionsHtml = HELP_SECTIONS.map(([title, html]) => `
    <div class="help-section">
      <h3>${esc(title)}</h3>
      ${html}
    </div>`).join("");
  // All per-screen tutorial hints, permanently readable here (not just as popups).
  const screenNames = {
    targets: "🎯 Targets", hack: "⚔️ Hacking", scripts: "🤖 Scripts (idle income)",
    skills: "📈 Skills & Research", loot: "💎 Loot & Rarity", store: "🏪 Store & Crates",
    bank: "🏦 Bank Heist", ports: "🔌 Port Override", prestige: "🛡️ Identity, Heat & Defence",
  };
  const screensHtml = Object.entries(HINTS).map(([key, h]) => `
    <div class="help-section help-screen">
      <h3>${esc(screenNames[key] || key)}</h3>
      ${h.html}
    </div>`).join("");
  el.innerHTML = `
    ${sectionsHtml}
    <div class="help-section">
      <h3>📖 Glossary — what the terms mean</h3>
      <p class="dim small mb">New to this? These are the words the game uses, in plain language.</p>
      <div class="help-glossary">${glossaryHtml}</div>
    </div>
    <div class="help-section">
      <h3>🗺️ Explanation per screen</h3>
      <p class="dim small mb">The same tips that pop up the first time you visit a screen — all here to read anytime.</p>
      ${screensHtml}
    </div>`;
}

async function resetHints() {
  try {
    await api("/api/hints/reset", "POST");
    if (G.state) G.state.seen_hints = [];
    toast("All tutorial tips will show again as you visit each screen.");
  } catch (e) { toast(e.message, true); }
}

// ---------- port override (firewall grid) -------------------------------------------------

async function renderPorts() {
  let data;
  try { data = await api("/api/portgrid"); } catch (e) { return; }
  $("pg-attempts").textContent = data.attempts_remaining;
  const el = $("ports-content");
  const act = data.active;

  if (!act) {
    const tiers = (data.tiers || []).map((t, i) => {
      const locked = !t.unlocked;
      return `<button class="btn ${i === data.best_tier ? "primary" : ""}" onclick="pgStart(${i})"
        ${locked || data.attempts_remaining <= 0 ? "disabled" : ""}>
        ${esc(t.label)} · ${t.size}x${t.size} · ${t.crypto}₿ ${locked ? "🔒" : ""}</button>`;
    }).join(" ");
    el.innerHTML = `
      <div class="pg-goal" style="text-align:left">
        <b>How does it work?</b>
        <ol style="margin:8px 0 0 18px;line-height:1.8">
          <li>You see a grid of network ports. <span class="red">◉ red</span> = <b>OPEN</b>, <span class="green">○ green</span> = <b>SHUT</b>.</li>
          <li><b>Goal:</b> turn <b>all</b> ports green ○ (shut) to crash the firewall.</li>
          <li>Clicking a port flips <b>that port AND its direct neighbours</b> (up/down/left/right).</li>
          <li>Fewer moves than <b>par</b> earns more <span class="amber">₿ crypto</span>.</li>
        </ol>
      </div>
      <div class="small dim mb">Choose a grid:</div>
      <div class="flex mt">${tiers}</div>
      ${data.attempts_remaining <= 0 ? '<p class="red small mt">No grids left this hour. Come back later.</p>' : ""}`;
    return;
  }

  // active grid
  const size = act.size;
  const hintSet = new Set(G._pgHint || []);
  let cells = "";
  let openCount = 0;
  for (let r = 0; r < size; r++) {
    for (let c = 0; c < size; c++) {
      const open = act.grid[r][c] === 1;
      if (open) openCount++;
      const isHint = hintSet.has(r + "," + c);
      cells += `<button class="pg-cell ${open ? "open" : "shut"} ${isHint ? "hint" : ""}" onclick="pgClick(${r},${c})"
        aria-label="port ${r}-${c}">${open ? "◉" : "○"}${isHint ? "<span class=\"pg-hint-dot\"></span>" : ""}</button>`;
    }
  }
  const total = size * size;
  el.innerHTML = `
    <div class="pg-goal">
      🎯 <b>GOAL:</b> turn <b>ALL</b> ports <span class="green">GREEN ○</span>.
      <b class="${openCount ? "red" : "green"}">${openCount}</b> of ${total} ports still <b>OPEN</b> (red ◉).
    </div>
    <div class="pg-legend small">
      <span><span class="red">◉</span> = OPEN (shut it)</span> ·
      <span><span class="green">○</span> = SHUT (goal)</span> ·
      <span>Click a port → flips it <b>and its neighbours</b></span>
    </div>
    <div class="small center mb">${esc(act.tier_label)} · Moves: <b>${act.moves}</b> / par ${act.par} ·
      reward: <span class="amber">${act.crypto_potential}₿</span></div>
    <div class="pg-grid" style="grid-template-columns:repeat(${size},1fr)">${cells}</div>
    <div class="pg-progress"><div style="width:${((total - openCount) / total * 100).toFixed(0)}%"></div></div>
    <div class="small center dim">${total - openCount}/${total} ports shut</div>
    <div class="flex mt center" style="justify-content:center;gap:8px">
      <button class="btn small" onclick="pgHint()">💡 Hint</button>
      <button class="btn small danger" onclick="pgAbandon()">Abandon</button>
    </div>
    ${G._pgHint && G._pgHint.length ? `<div class="small center amber mt">💡 Follow the dotted cells — ${G._pgHint.length} click${G._pgHint.length === 1 ? "" : "s"} to solve.</div>` : ""}`;
}

async function pgHint() {
  try {
    const r = await api("/api/portgrid/hint");
    if (r.ok === false) { toast(r.error || "No hint available", true); return; }
    G._pgHint = (r.clicks || []).map(([rr, cc]) => rr + "," + cc);
    toast(`Hint: ${r.count} clicks solve this grid.`);
    renderPorts();
  } catch (e) { toast(e.message, true); }
}

async function pgStart(tier) {
  G._pgHint = null;
  const r = await api("/api/portgrid/start", "POST", { tier });
  if (r.ok === false) { toast(r.error || "Cannot start", true); }
  await refreshState(); renderPorts();
}
async function pgClick(r, c) {
  G._pgHint = null;  // grid changes -> old hint no longer valid
  const res = await api("/api/portgrid/click", "POST", { r, c });
  if (res.solved) {
    toast(`Firewall crashed! +${res.earned}₿ crypto (moves ${res.moves}/${res.par})`);
    await refreshState();
  }
  renderPorts();
}
async function pgAbandon() {
  G._pgHint = null;
  await api("/api/portgrid/abandon", "POST");
  renderPorts();
}

// ---------- crypto crate (lootbox) -------------------------------------------------

async function renderCryptoExchange() {
  let data;
  try { data = await api("/api/crypto/crate"); } catch (e) { return; }
  const bal = $("crypto-balance");
  if (bal) bal.textContent = fmt(data.crypto);
  const el = $("crypto-list");
  if (!el) return;

  const oddsHtml = (data.odds || []).map(o => {
    const label = { credits: "credits", xp: "XP", data: "data", upgrade: "upgrade",
                    title: "title", exploit: "exploit" }[o.kind] || o.kind;
    return `<span class="tag">${label} ${o.chance}%</span>`;
  }).join(" ");

  const upgradesHtml = (data.upgrades || []).map(u => `
    <div class="small" style="display:flex;justify-content:space-between;padding:3px 0;border-bottom:1px solid var(--border)">
      <span>${u.icon} ${esc(u.name)}</span>
      <span class="${u.owned >= u.max_owned ? "green" : "dim"}">${u.owned}/${u.max_owned}</span>
    </div>`).join("");

  el.innerHTML = `
    <div class="center" style="padding:10px 0">
      <div style="font-size:2.5rem">📦</div>
      <p class="small dim" style="max-width:420px;margin:8px auto">
        Gamble a crate. Usually credits / XP / data — sometimes a permanent upgrade,
        and <span class="amber">rarely</span> the big ones (AP Core, Nemesis).
      </p>
      <button class="btn primary" onclick="openCrate()" ${!data.can_afford ? "disabled" : ""}
        style="font-size:1.05rem;padding:14px 32px">
        📦 Open crate — ${data.crate_price}₿
      </button>
      <div class="small dim mt">Opened: ${data.crates_opened} · Balance: <span class="amber">${fmt(data.crypto)}₿</span></div>
      ${!data.can_afford ? '<p class="red small mt">Not enough crypto — earn more in 🔌 Ports.</p>' : ""}
    </div>
    <div id="crate-result" class="center"></div>
    <div class="mt">
      <div class="small dim mb">Odds:</div>
      <div class="flex" style="gap:6px;flex-wrap:wrap">${oddsHtml}</div>
    </div>
    <div class="mt">
      <div class="small dim mb">Your permanent upgrades:</div>
      ${upgradesHtml}
    </div>`;
}

async function openCrate() {
  const btn = document.querySelector('#crypto-list .btn.primary');
  if (btn) { btn.disabled = true; btn.textContent = "Opening…"; }
  try {
    const r = await api("/api/crypto/open", "POST");
    if (r.ok === false) { toast(r.error || "Failed", true); }
    else {
      const res = $("crate-result");
      if (res) {
        const color = { legendary: "var(--amber)", epic: "var(--blue)", rare: "var(--green)" }[r.rarity] || "var(--text)";
        res.innerHTML = `<div class="crate-reveal" style="color:${color};font-size:1.15rem;padding:14px;
          border:1px solid ${color};border-radius:8px;margin:12px auto;max-width:420px;
          animation:cratePop 0.4s ease-out">${esc(r.reward)}</div>`;
      }
      toast(r.reward);
    }
    await refreshState();
    await renderCryptoExchange();
    // re-show the result after re-render
    if (r.ok !== false && r.reward) {
      const res = $("crate-result");
      if (res) {
        const color = { legendary: "var(--amber)", epic: "var(--blue)", rare: "var(--green)" }[r.rarity] || "var(--text)";
        res.innerHTML = `<div class="crate-reveal" style="color:${color};font-size:1.15rem;padding:14px;
          border:1px solid ${color};border-radius:8px;margin:12px auto;max-width:420px;
          animation:cratePop 0.4s ease-out">${esc(r.reward)}</div>`;
      }
    }
  } catch (e) { toast(e.message, true); }
}

async function renderBank() {
  let data;
  try { data = await api("/api/codebreaker"); } catch (e) { return; }
  G._cbView = data;   // cache for cbPick/cbSubmit
  $("cb-attempts").textContent = data.attempts_remaining_hour;
  const el = $("bank-content");
  const cb = data.active;

  if (!cb) {
    // start screen: choose a tier
    const tiers = (data.tiers || []).map((t, i) => {
      const locked = data.best_tier < i;
      return `<button class="btn ${i === data.best_tier ? "primary" : ""}" onclick="cbStart(${i})"
        ${locked || data.attempts_remaining_hour <= 0 ? "disabled" : ""}>
        ${esc(t.label)} · ${t.digits} digits ${locked ? "🔒" : ""}</button>`;
    }).join(" ");
    el.innerHTML = `
      <p class="small dim">Crack the vault code by deduction. After each guess you learn how many digits are
      <span class="green">exact</span> (right digit, right place) and <span class="amber">partial</span> (right digit, wrong place).
      Fewer attempts used = bigger reward. Max ${data.max_per_hour}/hour.</p>
      <div class="flex mt">${tiers}</div>
      ${data.attempts_remaining_hour <= 0 ? '<p class="red small mt">No heists left this hour. Come back later.</p>' : ""}`;
    return;
  }

  // active / finished heist
  const symbols = data.symbols.slice(0, cb.symbols);
  const history = (cb.history || []).map(h => `
    <div class="small" style="font-family:var(--mono)">
      <span class="blue">${h.guess.join(" ")}</span> →
      <span class="green">${h.exact} exact</span> · <span class="amber">${h.partial} partial</span>
    </div>`).join("");

  let inputHtml = "";
  if (cb.status === "active") {
    // NOTE: do NOT clear cbSelection here — renderBank runs on every poll (8s)
    // and wiping it here erased the player's in-progress input.
    inputHtml = `
      <div class="mt">
        <div class="small dim mb">Enter ${cb.digits} digits (symbols: ${symbols.join(" ")})</div>
        <div class="flex" id="cb-display"></div>
        <div class="flex mt" id="cb-symbols">
          ${symbols.map(sym => `<button class="btn small" onclick="cbPick('${sym}')">${sym}</button>`).join("")}
          <button class="btn small danger" onclick="cbClear()">Clear</button>
          <button class="btn small primary" onclick="cbSubmit()">Guess ▸</button>
        </div>
        <div class="small dim mt">Attempts: ${cb.attempts_used}/${cb.attempts_max}</div>
      </div>`;
  } else {
    const won = cb.status === "won";
    inputHtml = `
      <div class="center mt">
        <p class="${won ? "green" : "red"}" style="font-size:1.1rem;font-weight:bold">
          ${won ? "🔓 VAULT CRACKED" : "🔒 VAULT LOCKED DOWN"}</p>
        <p class="small">The code was: <span class="blue" style="font-family:var(--mono)">${(cb.code || []).join(" ")}</span></p>
        ${cb.reward ? `<p class="small green">+${fmt(cb.reward.credits)} credits · +${fmt(cb.reward.data)} data · +${fmt(cb.reward.xp)} xp</p>` : ""}
        <button class="btn primary mt" onclick="cbClose()">Continue</button>
      </div>`;
  }

  el.innerHTML = `
    <div class="small dim mb">${esc(cb.tier_label)} · ${cb.digits} digits · ${cb.symbols} symbols</div>
    <div class="hack-log" style="height:160px">${history || '<div class="dim">No guesses yet.</div>'}</div>
    ${inputHtml}`;
  renderCbDisplay();
}

function renderCbDisplay() {
  const disp = $("cb-display");
  if (!disp) return;
  const cb = G.state && G.state.hack; // not used; length from bank view
  disp.innerHTML = cbSelection.map(s => `<span class="tag blue" style="font-size:1rem;padding:4px 10px">${s}</span>`).join("")
    || '<span class="dim small">_ _ _ _</span>';
}

function cbPick(sym) {
  const data = G._cbView;
  const maxLen = data && data.active ? data.active.digits : 4;
  if (cbSelection.length < maxLen) { cbSelection.push(sym); renderCbDisplay(); }
}
function cbClear() { cbSelection = []; renderCbDisplay(); }

async function cbStart(tier) {
  try {
    const data = await api("/api/codebreaker/start", "POST", { tier });
    if (data.state) G.state = data.state;
    cbSelection = [];   // fresh input for a new heist
    G._cbView = data.view || data;
    renderBank();
  } catch (e) { toast(e.message, true); }
}

async function cbSubmit() {
  const view = G._cbView;
  const need = view && view.active ? view.active.digits : cbSelection.length;
  if (cbSelection.length !== need) { toast(`Enter exactly ${need} digits.`, true); return; }
  try {
    const data = await api("/api/codebreaker/guess", "POST", { guess: cbSelection });
    if (data.state) G.state = data.state;
    cbSelection = [];
    G._cbView = data.view || data;
    renderBank(); render();
  } catch (e) { toast(e.message, true); }
}

async function cbClose() {
  try {
    await api("/api/codebreaker/abandon", "POST");
    G._cbView = null;
    cbSelection = [];
    await refreshState();
    renderBank();
  } catch (e) { toast(e.message, true); }
}

// ---------- defence ---------------------------------------------------------------------

function renderDefense() {
  const s = G.state;
  const d = s.defense || {};
  const raid = d.last_raid;
  $("defense-content").innerHTML = `
    Firewall: <span class="green">${d.firewall || 0}</span> ·
    Antivirus: <span class="green">${d.antivirus || 0}</span><br>
    Raid chance while offline: <span class="${(d.raid_chance_per_hour || 0) > 15 ? "red" : "amber"}">${d.raid_chance_per_hour || 0}%/hour</span><br>
    Trace-back success: <span class="blue">${d.traceback_chance || 0}%</span>
    ${raid ? `<div class="mt red">🚨 Last raid: −${fmt(raid.stolen)} credits stolen
      ${raid.recovered ? `(recovered ${fmt(raid.recovered)})` : ""}
      ${raid.traced_back ? "· traced" : ""}</div>` : '<div class="mt dim">No raids yet. Stay vigilant.</div>'}
    <div class="dim mt">Upgrade the <span class="green">Sentinel</span> skill branch and buy antivirus/firewall gear in the Store to protect yourself.</div>
  `;
  const btn = $("traceback-btn");
  const canTrace = raid && !raid.traced_back;
  btn.disabled = !canTrace;
  $("traceback-hint").textContent = canTrace ? ` (~${d.traceback_chance}% success)` : "";
}

async function doTraceback() {
  try {
    const data = await api("/api/defense/traceback", "POST");
    if (data.state) G.state = data.state;
    render();
    if (data.ok && data.success) toast(`Trace-back success! Recovered ${fmt(data.recovered)} credits.`);
    else if (data.ok) toast("Trace-back failed.", true);
    else toast(data.error || "Failed.", true);
  } catch (e) { toast(e.message, true); }
}

// ---------- tabs ---------------------------------------------------------------------------

// ---------- mobile hamburger menu -------------------------------------------------

function buildMobileMenu() {
  const menu = document.getElementById("mobile-menu");
  if (!menu) return;
  // Build items from the existing desktop tabs so they never drift apart.
  const tabs = document.querySelectorAll(".tabs button[data-tab]");
  let html = '<div class="mm-header">Navigate</div>';
  tabs.forEach(b => {
    const key = b.dataset.tab;
    // skip hidden tabs (e.g. the contextual Hack tab) unless relevant
    if (b.classList.contains("hidden") && key === "hack") return;
    const label = TAB_NAMES[key] || b.textContent.trim();
    html += `<button data-tab="${key}" class="${G.currentTab === key ? "active" : ""}"
      onclick="switchTab('${key}')">${esc(label)}</button>`;
  });
  menu.innerHTML = html;
}

function toggleMobileMenu() {
  const menu = document.getElementById("mobile-menu");
  const backdrop = document.getElementById("mobile-menu-backdrop");
  const btn = document.getElementById("hamburger-btn");
  if (!menu) return;
  const willOpen = menu.classList.contains("hidden");
  if (willOpen) buildMobileMenu();
  menu.classList.toggle("hidden", !willOpen);
  if (backdrop) backdrop.classList.toggle("hidden", !willOpen);
  if (btn) btn.setAttribute("aria-expanded", willOpen ? "true" : "false");
}

function closeMobileMenu() {
  const menu = document.getElementById("mobile-menu");
  const backdrop = document.getElementById("mobile-menu-backdrop");
  const btn = document.getElementById("hamburger-btn");
  if (menu) menu.classList.add("hidden");
  if (backdrop) backdrop.classList.add("hidden");
  if (btn) btn.setAttribute("aria-expanded", "false");
}

const TAB_NAMES = {
  dashboard: "Dashboard", targets: "Targets", hack: "Hack", scripts: "Scripts",
  skills: "Skills", loot: "Loot", store: "Store", bank: "🏦 Bank",
  ports: "🔌 Ports", prestige: "Identity", ranks: "Ranks", help: "❓ Help",
};

function switchTab(name) {
  G.currentTab = name;
  document.querySelectorAll(".tabs button").forEach(b =>
    b.classList.toggle("active", b.dataset.tab === name));
  document.querySelectorAll(".tab-page").forEach(p =>
    p.classList.toggle("hidden", p.id !== "tab-" + name));
  // mobile: update current-page label + active item, close the drawer
  const cur = document.getElementById("mobile-current");
  if (cur) cur.textContent = TAB_NAMES[name] || name;
  document.querySelectorAll("#mobile-menu button[data-tab]").forEach(b =>
    b.classList.toggle("active", b.dataset.tab === name));
  closeMobileMenu();
  if (name === "targets") renderTargets();
  if (name === "hack") renderHack();
  if (name === "scripts") renderScripts();
  if (name === "skills") renderSkills();
  if (name === "loot") renderLoot();
  if (name === "store") renderStore();
  if (name === "bank") renderBank();
  if (name === "ports") renderPorts();
  if (name === "prestige") renderPrestige();
  if (name === "ranks") renderRanks();
  if (name === "help") renderHelp();
  maybeShowHint(name);
}

// ---------- boot -----------------------------------------------------------------------------

async function boot() {
  // tab buttons
  document.querySelectorAll(".tabs button").forEach(b =>
    b.addEventListener("click", () => switchTab(b.dataset.tab)));
  // mobile: set the initial current-page label
  const cur = document.getElementById("mobile-current");
  if (cur) cur.textContent = TAB_NAMES[G.currentTab] || "Dashboard";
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
