"""
Dark Echo — random enemy board.
Instead of a fixed target list, players get a board of procedurally generated
enemies scaled around their level (with variance — some are too tough).
Each enemy can carry a MODIFIER that forces a different tactic, so no single
combo keeps working. The board can be refreshed for new opponents.
"""

import random
import time
from .content import EXPLOITS
from . import state as st
from . import loot as loot_mod

# ---------------------------------------------------------------------------
# MODIFIERS — special enemy traits that demand a different approach.
# Each modifier is checked by hack.py during the fight.
# ---------------------------------------------------------------------------
MODIFIERS = {
    "none": {
        "name": "—", "desc": "No special defences.", "icon": "",
        "color": "#6a8a6a",
    },
    "honeypot": {
        "name": "Honeypot", "icon": "🍯", "color": "#ffcc55",
        "desc": "Trace rises 2× as fast. Stealth is mandatory.",
        "trace_mult": 2.0,
    },
    "counter_ice": {
        "name": "Counter-ICE", "icon": "🔁", "color": "#ff5555",
        "desc": "Repeating the same exploit twice in a row makes it hit back (+trace).",
        "counter_trace": 18,
    },
    "data_vault": {
        "name": "Data Vault", "icon": "🜚", "color": "#55aaff",
        "desc": "Low firewall but a brutal trace rate. It's a race.",
        "firewall_mult": 0.6, "trace_rate_bonus": 8,
    },
    "shuffler": {
        "name": "Shuffler", "icon": "🎲", "color": "#cc66ff",
        "desc": "Swaps its weakness halfway through the fight. Stay sharp.",
        "shuffle_turn": 4,
    },
    "ap_drain": {
        "name": "AP Drain", "icon": "🩸", "color": "#ff5555",
        "desc": "Drains 1 AP at the start of every turn after the first.",
        "ap_drain": 1,
    },
    "regenerator": {
        "name": "Regenerator", "icon": "♻", "color": "#33ff66",
        "desc": "Firewall slowly repairs itself each turn. Burst it down.",
        "regen_pct": 0.04,
    },
    "mirror": {
        "name": "Mirror", "icon": "🪞", "color": "#55aaff",
        "desc": "Reflects 30% of exploit trace back as extra trace.",
        "reflect": 0.30,
    },
}

# modifier unlock by player level (so early game stays simple)
MODIFIER_MIN_LEVEL = {
    "none": 1,
    "honeypot": 3,
    "data_vault": 4,
    "counter_ice": 6,
    "regenerator": 8,
    "ap_drain": 10,
    "shuffler": 12,
    "mirror": 15,
}

ENEMY_PREFIX = ["Neon", "Silent", "Obsidian", "Crimson", "Hollow", "Phantom",
                "Static", "Midnight", "Quantum", "Void", "Echo", "Onyx",
                "Ghost", "Iron", "Velvet", "Solar", "Lunar", "Zero"]
ENEMY_NOUN = ["Mainframe", "Server", "Vault", "Node", "Array", "Core",
              "Gateway", "Proxy", "Cluster", "Relay", "Spire", "Grid",
              "Archive", "Exchange", "Lab", "Depot"]

BOARD_SIZE = 4
REFRESH_COOLDOWN = 30          # seconds between free refreshes
REFRESH_COST = 25              # credits to refresh instantly during cooldown


def player_dps(state: dict) -> float:
    """Conservative estimate of the player's damage per turn with their best
    available exploit. Used to scale enemies so fights last a few turns
    regardless of level — instead of a fixed curve that becomes trivial or
    impossible."""
    from . import engine as _engine
    from . import store as _store
    dmg_mult = ((1 + st.skill_bonus(state, "damage_mult")
                 + loot_mod.gear_bonus(state, "damage_mult")
                 + _store.crypto_bonus(state, "damage_mult"))
                * state.get("prestige_mult", 1.0))
    ap_max = (3 + int(st.skill_bonus(state, "ap_bonus"))
              + int(_store.crypto_bonus(state, "ap_bonus")))
    best = 0.0
    for eid, a in EXPLOITS.items():
        if not _engine.is_action_unlocked(state, eid):
            continue
        eff = a["damage"] * 1.6 * dmg_mult          # conservative avg weakness
        per_turn = eff * (ap_max / max(1, a["ap"]))
        if a["cooldown"] > 0:
            per_turn /= (1 + a["cooldown"])         # cooldown downtime
        best = max(best, per_turn)
    return best


def _scaled(value: float, lo: float, hi: float, rng: random.Random) -> float:
    return value * rng.uniform(lo, hi)


def generate_enemy(player_level: int, rng: random.Random, force_index: int = 0,
                   state: dict | None = None) -> dict:
    """Generate one random enemy. The difficulty label is DERIVED from the
    actual firewall relative to the player's dps, so the label always matches
    how long the fight really takes (no more 'hard' weaker than 'even')."""
    lvl = max(1, player_level)
    prefix = rng.choice(ENEMY_PREFIX)
    noun = rng.choice(ENEMY_NOUN)
    name = f"{prefix} {noun}"

    # pick a target fight-length; the tier label follows from it
    difficulty_roll = rng.random()
    if difficulty_roll < 0.15:
        turns_needed = rng.uniform(1.6, 2.6)       # easy
    elif difficulty_roll < 0.70:
        turns_needed = rng.uniform(2.8, 4.2)       # even
    elif difficulty_roll < 0.90:
        turns_needed = rng.uniform(4.5, 6.0)       # hard
    else:
        turns_needed = rng.uniform(6.5, 9.0)       # deadly

    # firewall from player dps (dynamic) or level-curve fallback
    if state is not None:
        dps = max(60.0, player_dps(state))
        firewall = int(dps * turns_needed)
    else:
        base_firewall = 90 * (1.16 ** (lvl - 1))
        firewall = int(base_firewall * turns_needed * 0.5)
    firewall = max(70, firewall)

    # derive the label from the ACTUAL fight length so it always matches
    real_turns = firewall / max(60.0, player_dps(state)) if state is not None else turns_needed
    if real_turns < 2.7:
        tier_label = "easy"
    elif real_turns < 4.4:
        tier_label = "even"
    elif real_turns < 6.2:
        tier_label = "hard"
    else:
        tier_label = "deadly"
    tier_mult = {"easy": 0.75, "even": 1.0, "hard": 1.4, "deadly": 1.9}[tier_label]

    # trace rate: moderate, but always a real factor so stealth matters
    trace_rate = int(min(12, max(5, 5 + lvl * 0.12 + rng.uniform(-1, 2))))
    turn_limit = int(rng.uniform(11, 15))

    # weaknesses: 1-2 random standard exploits get a multiplier
    exploit_ids = [e for e, a in EXPLOITS.items() if not a.get("store_only")]
    weaknesses = {}
    for eid in rng.sample(exploit_ids, k=min(2, len(exploit_ids))):
        weaknesses[eid] = round(rng.uniform(1.6, 3.0), 1)

    # loot scales with the enemy's firewall (tougher fight = bigger reward),
    # kept modest so players must save up for store items
    # Active hacking must clearly out-earn idling, otherwise there is no reason
    # to play the core loop. Firewall scales with player DPS, so stronger players
    # earn more per hack — a self-balancing reward curve.
    loot_base = (firewall * 0.42 + 30 * (1.14 ** (lvl - 1))) * tier_mult
    loot = {
        "credits": int(_scaled(loot_base, 0.85, 1.25, rng)),
        "data": int(_scaled(loot_base * 0.35, 0.85, 1.25, rng)),
        "xp": int(_scaled(22 * (1.14 ** (lvl - 1)), 0.8, 1.25, rng) * tier_mult),
        "rep": max(1, int(rng.uniform(1, 3) * tier_mult)),
    }

    # modifier: chance grows with level; higher tiers more likely modified
    modifier = "none"
    available_mods = [m for m, ml in MODIFIER_MIN_LEVEL.items()
                      if ml <= lvl and m != "none"]
    mod_chance = min(0.75, 0.15 + lvl * 0.03 + (tier_mult - 1.0) * 0.3)
    if available_mods and rng.random() < mod_chance:
        modifier = rng.choice(available_mods)

    # apply modifier stat changes
    mod = MODIFIERS[modifier]
    if "firewall_mult" in mod:
        firewall = int(firewall * mod["firewall_mult"])
    if "trace_rate_bonus" in mod:
        trace_rate += mod["trace_rate_bonus"]

    tier = min(4, lvl // 6)
    return {
        "id": f"rnd{int(time.time())}_{force_index}_{rng.randbytes(3).hex()}",
        "name": name,
        "tier": tier,
        "tier_label": tier_label,
        "desc": f"A {tier_label} target. {mod['desc'] if modifier != 'none' else ''}",
        "firewall": firewall,
        "trace_rate": trace_rate,
        "turn_limit": turn_limit,
        "loot": loot,
        "weaknesses": weaknesses,
        "modifier": modifier,
        "req_level": 1,
        "req_rep": 0,
        "is_random": True,
    }


def generate_board(player_level: int, seed: int | None = None, state: dict | None = None) -> list[dict]:
    """Generate a fresh board of enemies."""
    rng = random.Random(seed if seed is not None else random.randbytes(8).hex())
    return [generate_enemy(player_level, rng, i, state=state) for i in range(BOARD_SIZE)]


def get_modifier(enemy: dict) -> dict:
    return MODIFIERS.get(enemy.get("modifier", "none"), MODIFIERS["none"])
