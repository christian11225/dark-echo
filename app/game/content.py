"""
Dark Echo — game content definitions.
All static game data: exploits, stealth moves, utility actions, idle scripts,
skill tree and targets. Game logic lives in engine.py / hack.py.
"""

# ---------------------------------------------------------------------------
# EXPLOITS — offensive actions used during a hack. They damage the firewall
# but raise your trace. Each has an AP cost and a cooldown in turns.
# ---------------------------------------------------------------------------
EXPLOITS = {
    "sqli": {
        "name": "SQL Injection",
        "desc": "Inject malicious queries into a vulnerable login form.",
        "damage": 40, "trace": 12, "ap": 1, "cooldown": 0,
        "unlock_level": 1, "research_cost": 0, "kind": "exploit",
    },
    "brute": {
        "name": "Brute Force",
        "desc": "Hammer the login with every password in the dictionary.",
        "damage": 70, "trace": 30, "ap": 2, "cooldown": 2,
        "unlock_level": 2, "research_cost": 50, "kind": "exploit",
    },
    "xss": {
        "name": "Cross-Site Scripting",
        "desc": "Hijack an admin session via a reflected script payload.",
        "damage": 55, "trace": 15, "ap": 1, "cooldown": 1,
        "unlock_level": 4, "research_cost": 120, "kind": "exploit",
    },
    "bof": {
        "name": "Buffer Overflow",
        "desc": "Overwrite memory past the buffer and seize control.",
        "damage": 110, "trace": 25, "ap": 2, "cooldown": 2,
        "unlock_level": 7, "research_cost": 400, "kind": "exploit",
    },
    "ddos": {
        "name": "DDoS",
        "desc": "Flood the target with traffic. Slow, loud, effective.",
        "damage": 160, "trace": 45, "ap": 3, "cooldown": 3,
        "unlock_level": 11, "research_cost": 1500, "kind": "exploit",
    },
    "zeroday": {
        "name": "Zero-Day",
        "desc": "An unknown vulnerability. Devastating and nearly silent.",
        "damage": 300, "trace": 18, "ap": 3, "cooldown": 4,
        "unlock_level": 16, "research_cost": 6000, "kind": "exploit",
    },
    "rootkit": {
        "name": "Rootkit Deploy",
        "desc": "Burrow deep into the kernel. Massive damage, low trace.",
        "damage": 500, "trace": 28, "ap": 3, "cooldown": 5,
        "unlock_level": 24, "research_cost": 25000, "kind": "exploit",
    },
    # Procedurally scaled endgame exploit
    "singularity": {
        "name": "Singularity",
        "desc": "Collapse the target's entire stack into a single point.",
        "damage": 2000, "trace": 48, "ap": 4, "cooldown": 6,
        "unlock_level": 40, "research_cost": 250000, "kind": "exploit",
    },
    # --- Store exclusives (only obtainable via the rotating store / black market) ---
    "exploit_heartbleed": {
        "name": "Heartbleed",
        "desc": "Bleed the target's memory. Rare store exclusive.",
        "damage": 180, "trace": 8, "ap": 2, "cooldown": 2,
        "unlock_level": 1, "research_cost": 0, "kind": "exploit",
        "store_only": True,
    },
    "exploit_event_horizon": {
        "name": "Event Horizon",
        "desc": "Tear open a point of no return. Legendary black-market exclusive.",
        "damage": 900, "trace": 30, "ap": 4, "cooldown": 5,
        "unlock_level": 1, "research_cost": 0, "kind": "exploit",
        "store_only": True,
    },
    "crypto_exploit_nemesis": {
        "name": "Nemesis",
        "desc": "Ultimate crypto-exclusive exploit. Devastating but loud.",
        "damage": 1500, "trace": 20, "ap": 3, "cooldown": 4,
        "unlock_level": 1, "research_cost": 0, "kind": "exploit",
        "store_only": True,
    },
}

# ---------------------------------------------------------------------------
# STEALTH — lower your trace. No damage, but essential to survive long hacks.
# ---------------------------------------------------------------------------
STEALTH = {
    "proxy": {
        "name": "Proxy Chain",
        "desc": "Route your traffic through a chain of proxies.",
        "trace_reduce": 22, "ap": 1, "cooldown": 0,
        "unlock_level": 1, "research_cost": 0, "kind": "stealth",
    },
    "logwipe": {
        "name": "Log Wipe",
        "desc": "Delete the target's logs of your intrusion.",
        "trace_reduce": 35, "ap": 2, "cooldown": 2,
        "unlock_level": 3, "research_cost": 80, "kind": "stealth",
    },
    "spoof": {
        "name": "Spoof MAC",
        "desc": "Falsify your hardware identity mid-connection.",
        "trace_reduce": 50, "ap": 2, "cooldown": 3,
        "unlock_level": 8, "research_cost": 600, "kind": "stealth",
    },
    "vpn": {
        "name": "VPN Rotate",
        "desc": "Swap exit nodes every few seconds. Hard to pin down.",
        "trace_reduce": 80, "ap": 3, "cooldown": 4,
        "unlock_level": 14, "research_cost": 3000, "kind": "stealth",
    },
    "ghost": {
        "name": "Ghost Protocol",
        "desc": "Become a whisper in the machine. Trace collapses.",
        "trace_reduce": 150, "ap": 3, "cooldown": 5,
        "unlock_level": 22, "research_cost": 20000, "kind": "stealth",
    },
}

# ---------------------------------------------------------------------------
# UTILITY — information and control actions.
# ---------------------------------------------------------------------------
UTILITY = {
    "portscan": {
        "name": "Port Scan",
        "desc": "Reveal the target's weaknesses (exploit multipliers).",
        "ap": 1, "cooldown": 0, "unlock_level": 1, "kind": "utility",
        "effect": "reveal_weaknesses",
    },
    "deepscan": {
        "name": "Deep Scan",
        "desc": "Analyse the target: reveals trace rate & loot, and grants +15% crit & -15% countermeasure trace for this hack.",
        "ap": 1, "cooldown": 1, "unlock_level": 5, "kind": "utility",
        "effect": "reveal_details",
    },
    "disconnect": {
        "name": "Disconnect",
        "desc": "Abort the hack. Keep partial loot, avoid capture.",
        "ap": 0, "cooldown": 0, "unlock_level": 1, "kind": "utility",
        "effect": "disconnect",
    },
}

ALL_ACTIONS = {**EXPLOITS, **STEALTH, **UTILITY}

# ---------------------------------------------------------------------------
# IDLE SCRIPTS — purchased in the market, generate resources over time,
# including while offline. Cost scales exponentially per unit owned.
# ---------------------------------------------------------------------------
SCRIPTS = {
    "scanner": {
        "name": "Port Scanner",
        "desc": "Automatically scans open ports. Generates Data.",
        "resource": "data", "base_rate": 0.5,
        "base_cost": 25, "cost_mult": 1.18,
        "unlock_level": 1,
    },
    "harvester": {
        "name": "Credential Harvester",
        "desc": "Phishes credentials from low-value targets. Generates Credits.",
        "resource": "credits", "base_rate": 1.0,
        "base_cost": 50, "cost_mult": 1.18,
        "unlock_level": 1,
    },
    "botnet": {
        "name": "Botnet Node",
        "desc": "A compromised machine in your botnet. Generates both.",
        "resource": "both", "base_rate": 0.6,
        "base_cost": 400, "cost_mult": 1.20,
        "unlock_level": 5,
    },
    "crawler": {
        "name": "Data Crawler",
        "desc": "Mines databases around the clock. Generates Data.",
        "resource": "data", "base_rate": 4.0,
        "base_cost": 2500, "cost_mult": 1.21,
        "unlock_level": 9,
    },
    "launderer": {
        "name": "Credit Launderer",
        "desc": "Washes stolen funds through shell companies. Generates Credits.",
        "resource": "credits", "base_rate": 12.0,
        "base_cost": 15000, "cost_mult": 1.22,
        "unlock_level": 14,
    },
    "zerofarm": {
        "name": "Zero-Day Farm",
        "desc": "An army of machines finding vulnerabilities. Generates both.",
        "resource": "both", "base_rate": 25.0,
        "base_cost": 120000, "cost_mult": 1.24,
        "unlock_level": 22,
    },
    "quantum": {
        "name": "Quantum Miner",
        "desc": "Break encryption by brute-forcing probability itself.",
        "resource": "both", "base_rate": 200.0,
        "base_cost": 2_000_000, "cost_mult": 1.26,
        "unlock_level": 35,
    },
    # --- Store exclusive (only via rotating store) ---
    "store_script_blackmarket": {
        "name": "Black-Market Botnet",
        "desc": "A rare script: +8 credits & data per second.",
        "resource": "both", "base_rate": 8.0,
        "base_cost": 10**9, "cost_mult": 2.0,  # not buyable via normal upgrade
        "unlock_level": 1,
        "store_only": True,
    },
}

# ---------------------------------------------------------------------------
# SKILL TREE — three branches. Each skill has ranks; each rank costs 1 SP.
# Effects are consumed by engine.py / hack.py via get_skill_bonus().
# ---------------------------------------------------------------------------
SKILLS = {
    # --- Black Hat: offense ---
    "bh_damage": {
        "name": "Payload Tuning", "branch": "blackhat", "max_rank": 10,
        "desc": "+8% exploit damage per rank.",
        "per_rank": 0.08, "effect": "damage_mult",
        "unlock_level": 1,
    },
    "bh_ap": {
        "name": "Overclock", "branch": "blackhat", "max_rank": 3,
        "desc": "+1 max AP per rank during hacks.",
        "per_rank": 1, "effect": "ap_bonus",
        "unlock_level": 3,
    },
    "bh_crit": {
        "name": "Zero-Day Instinct", "branch": "blackhat", "max_rank": 5,
        "desc": "+4% crit chance per rank (crits deal 2x damage).",
        "per_rank": 0.04, "effect": "crit_chance",
        "unlock_level": 10,
    },
    # --- Ghost: stealth ---
    "gh_trace": {
        "name": "Cover Tracks", "branch": "ghost", "max_rank": 10,
        "desc": "-5% trace gain per rank.",
        "per_rank": 0.05, "effect": "trace_mult",
        "unlock_level": 1,
    },
    "gh_stealth": {
        "name": "Deep Cover", "branch": "ghost", "max_rank": 10,
        "desc": "+10% stealth action strength per rank.",
        "per_rank": 0.10, "effect": "stealth_mult",
        "unlock_level": 4,
    },
    "gh_loot": {
        "name": "Clean Getaway", "branch": "ghost", "max_rank": 5,
        "desc": "+10% loot bonus per rank when finishing under 40% trace.",
        "per_rank": 0.10, "effect": "ghost_loot",
        "unlock_level": 9,
    },
    "gh_luck": {
        "name": "Data Sleuth", "branch": "ghost", "max_rank": 5,
        "desc": "+50% luck per rank (higher drop chance & rarer loot).",
        "per_rank": 0.5, "effect": "luck",
        "unlock_level": 6,
    },
    # --- Architect: idle / economy ---
    "ar_rate": {
        "name": "Optimisation", "branch": "architect", "max_rank": 10,
        "desc": "+10% idle script output per rank.",
        "per_rank": 0.10, "effect": "idle_mult",
        "unlock_level": 1,
    },
    "ar_offline": {
        "name": "Always On", "branch": "architect", "max_rank": 5,
        "desc": "+2h offline earnings cap per rank (base 8h).",
        "per_rank": 2, "effect": "offline_hours",
        "unlock_level": 3,
    },
    "ar_cost": {
        "name": "Bulk Licensing", "branch": "architect", "max_rank": 5,
        "desc": "-4% script cost per rank.",
        "per_rank": 0.04, "effect": "cost_mult",
        "unlock_level": 7,
    },
    "ar_xp": {
        "name": "Pattern Recognition", "branch": "architect", "max_rank": 5,
        "desc": "+10% XP gain per rank.",
        "per_rank": 0.10, "effect": "xp_mult",
        "unlock_level": 5,
    },
    # --- Sentinel: defence against being hacked yourself ---
    "def_firewall": {
        "name": "Personal Firewall", "branch": "sentinel", "max_rank": 10,
        "desc": "-8% chance of being raided while offline per rank; improves trace-back.",
        "per_rank": 1, "effect": "firewall",
        "unlock_level": 2,
    },
    "def_av": {
        "name": "Antivirus Suite", "branch": "sentinel", "max_rank": 5,
        "desc": "-10% credits stolen per rank when raided.",
        "per_rank": 1, "effect": "antivirus",
        "unlock_level": 4,
    },
}

BRANCHES = {
    "blackhat": {"name": "Black Hat", "color": "#ff5555", "icon": "🔴"},
    "ghost": {"name": "Ghost", "color": "#55aaff", "icon": "🔵"},
    "architect": {"name": "Architect", "color": "#ffcc55", "icon": "🟡"},
    "sentinel": {"name": "Sentinel", "color": "#33ffaa", "icon": "🛡"},
}

# ---------------------------------------------------------------------------
# TARGETS — handcrafted progression + procedural endgame generation.
# weaknesses: exploit_id -> damage multiplier when used against this target.
# ---------------------------------------------------------------------------
TARGETS = [
    {
        "id": "tut1", "name": "Script Kiddie's Blog", "tier": 0,
        "desc": "A forgotten WordPress blog. The owner uses 'password123'.",
        "firewall": 100, "trace_rate": 4, "turn_limit": 12,
        "loot": {"credits": 60, "data": 15, "xp": 50, "rep": 1},
        "weaknesses": {"sqli": 2.0, "brute": 1.5},
        "req_level": 1, "req_rep": 0,
    },
    {
        "id": "tut2", "name": "Local Bakery POS", "tier": 0,
        "desc": "The bakery around the corner. Their till runs Windows XP.",
        "firewall": 180, "trace_rate": 5, "turn_limit": 12,
        "loot": {"credits": 140, "data": 30, "xp": 90, "rep": 2},
        "weaknesses": {"sqli": 1.5, "brute": 2.0},
        "req_level": 2, "req_rep": 0,
    },
    {
        "id": "corp1", "name": "MegaCorp HR Portal", "tier": 1,
        "desc": "A Fortune-500 HR system. Employee data is valuable.",
        "firewall": 420, "trace_rate": 7, "turn_limit": 14,
        "loot": {"credits": 600, "data": 120, "xp": 160, "rep": 5},
        "weaknesses": {"xss": 2.5, "sqli": 1.0},
        "req_level": 4, "req_rep": 3,
    },
    {
        "id": "corp2", "name": "Bank of Evila — ATM Network", "tier": 1,
        "desc": "Cash machines running an unpatched embedded OS.",
        "firewall": 750, "trace_rate": 8, "turn_limit": 14,
        "loot": {"credits": 1800, "data": 200, "xp": 280, "rep": 8},
        "weaknesses": {"bof": 2.5, "brute": 0.5},
        "req_level": 7, "req_rep": 10,
    },
    {
        "id": "gov1", "name": "Ministry of Truth Archive", "tier": 2,
        "desc": "A government archive. Air-gapped, but not air-tight.",
        "firewall": 1600, "trace_rate": 10, "turn_limit": 16,
        "loot": {"credits": 4000, "data": 800, "xp": 600, "rep": 15},
        "weaknesses": {"zeroday": 3.0, "brute": 0.5},
        "req_level": 12, "req_rep": 25,
    },
    {
        "id": "gov2", "name": "SURVEILLANCE GRID Node 7", "tier": 2,
        "desc": "A node of a mass-surveillance network. Fight back.",
        "firewall": 3200, "trace_rate": 12, "turn_limit": 16,
        "loot": {"credits": 9000, "data": 2000, "xp": 1200, "rep": 25},
        "weaknesses": {"ddos": 2.0, "bof": 2.0},
        "req_level": 16, "req_rep": 45,
    },
    {
        "id": "black1", "name": "The Black Vault", "tier": 3,
        "desc": "A legendary server holding every zero-day ever found.",
        "firewall": 8000, "trace_rate": 15, "turn_limit": 18,
        "loot": {"credits": 30000, "data": 8000, "xp": 3500, "rep": 60},
        "weaknesses": {"rootkit": 3.0, "zeroday": 2.0},
        "req_level": 24, "req_rep": 90,
    },
]

# Procedural endgame target names (tier 4+, infinite scaling)
ENDGAME_PREFIX = ["Obsidian", "Phantom", "Onyx", "Silent", "Crimson", "Hollow",
                  "Neon", "Quantum", "Void", "Echo", "Static", "Midnight"]
ENDGAME_NOUN = ["Mainframe", "Collective", "Array", "Core", "Spire", "Vault",
                "Network", "Citadel", "Engine", "Lattice", "Protocol", "Dominion"]

# XP required to go from level N to N+1 (infinite scaling)
def xp_for_level(level: int) -> int:
    return int(100 * (level ** 1.6) + 50 * level)

# Procedural target generator for the infinite endgame (tier 4+)
def generate_endgame_target(index: int) -> dict:
    """index starts at 0 for the first procedural target (post Black Vault)."""
    import random
    rng = random.Random(9000 + index)
    prefix = ENDGAME_PREFIX[index % len(ENDGAME_PREFIX)]
    noun = ENDGAME_NOUN[(index // len(ENDGAME_PREFIX)) % len(ENDGAME_NOUN)]
    cycle = index // (len(ENDGAME_PREFIX) * len(ENDGAME_NOUN))
    name = f"{prefix} {noun}" + (f" Mk{cycle + 2}" if cycle else "")
    scale = 1.35 ** index
    firewall = int(12000 * scale)
    loot_mult = 1.32 ** index
    all_exploits = [e for e in EXPLOITS if EXPLOITS[e]["kind"] == "exploit"]
    chosen = rng.sample(all_exploits, min(2, len(all_exploits)))
    weaknesses = {e: round(rng.uniform(1.8, 3.2), 1) for e in chosen}
    return {
        "id": f"end{index}", "name": name, "tier": 4,
        "desc": "An unknown, heavily fortified system. Only echoes remain.",
        "firewall": firewall,
        "trace_rate": min(15 + index // 2, 40),
        "turn_limit": 18 + min(index // 3, 8),
        "loot": {
            "credits": int(45000 * loot_mult),
            "data": int(12000 * loot_mult),
            "xp": int(5000 * loot_mult),
            "rep": int(80 * (1.15 ** index)),
        },
        "weaknesses": weaknesses,
        "req_level": 26 + index * 2,
        "req_rep": 120 + index * 30,
    }


def get_target(target_id: str, cleared_endgame: int = 0) -> dict | None:
    """Look up a target by id. Endgame ids ('endN') are generated on demand."""
    for t in TARGETS:
        if t["id"] == target_id:
            return t
    if target_id.startswith("end"):
        try:
            return generate_endgame_target(int(target_id[3:]))
        except ValueError:
            return None
    return None


def available_targets(level: int, rep: int, cleared: list[str]) -> list[dict]:
    """All targets the player currently qualifies for."""
    out = [t for t in TARGETS if level >= t["req_level"] and rep >= t["req_rep"]]
    # Endgame: unlock next procedural target when the previous one is cleared
    end_cleared = sum(1 for c in cleared if c.startswith("end"))
    for i in range(end_cleared + 1):
        t = generate_endgame_target(i)
        if level >= t["req_level"] and rep >= t["req_rep"]:
            out.append(t)
        else:
            break
    return out
