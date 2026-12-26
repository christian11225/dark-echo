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
        "desc": "Reflects 30% of exploit damage back as trace.",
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


def _scaled(value: float, lo: float, hi: float, rng: random.Random) -> float:
    return value * rng.uniform(lo, hi)


def generate_enemy(player_level: int, rng: random.Random, force_index: int = 0) -> dict:
    """Generate one random enemy scaled around the player's level.
    Variance means some enemies are comfortably beatable, others are a stretch."""
    lvl = max(1, player_level)
    prefix = rng.choice(ENEMY_PREFIX)
    noun = rng.choice(ENEMY_NOUN)
    name = f"{prefix} {noun}"

    # difficulty roll: most are near your level, some easier, some too tough
    difficulty_roll = rng.random()
    if difficulty_roll < 0.15:
        tier_mult, tier_label = 0.65, "easy"       # comfortably beatable
    elif difficulty_roll < 0.70:
        tier_mult, tier_label = rng.uniform(0.9, 1.15), "even"   # your level
    elif difficulty_roll < 0.90:
        tier_mult, tier_label = rng.uniform(1.2, 1.5), "hard"    # a stretch
    else:
        tier_mult, tier_label = rng.uniform(1.7, 2.4), "deadly"  # probably too tough

    # base stats scale exponentially with level, then variance
    base_firewall = 90 * (1.16 ** (lvl - 1))
    firewall = int(_scaled(base_firewall, 0.85, 1.2, rng) * tier_mult)
    trace_rate = max(3, int(_scaled(3 + lvl * 0.5, 0.8, 1.3, rng) * (0.7 + tier_mult * 0.4)))
    turn_limit = int(rng.uniform(10, 16))

    # weaknesses: 1-2 random exploits get a multiplier
    exploit_ids = [e for e in EXPLOITS]
    weaknesses = {}
    for eid in rng.sample(exploit_ids, k=min(2, len(exploit_ids))):
        weaknesses[eid] = round(rng.uniform(1.6, 3.0), 1)

    # loot scales with difficulty and level
    loot_base = 40 * (1.18 ** (lvl - 1)) * tier_mult
    loot = {
        "credits": int(_scaled(loot_base, 0.85, 1.3, rng)),
        "data": int(_scaled(loot_base * 0.3, 0.85, 1.3, rng)),
        "xp": int(_scaled(30 * (1.15 ** (lvl - 1)), 0.8, 1.3, rng) * tier_mult),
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


def generate_board(player_level: int, seed: int | None = None) -> list[dict]:
    """Generate a fresh board of enemies."""
    rng = random.Random(seed if seed is not None else random.randbytes(8).hex())
    return [generate_enemy(player_level, rng, i) for i in range(BOARD_SIZE)]


def get_modifier(enemy: dict) -> dict:
    return MODIFIERS.get(enemy.get("modifier", "none"), MODIFIERS["none"])
