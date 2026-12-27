"""
Dark Echo — loot & rarity system.
Every successful hack can drop items across five rarity tiers. Higher-tier
targets and the 'luck' stat improve the odds. Items are instant caches,
equippable gear with permanent multipliers, or cosmetic titles.
"""

import random
from . import state as st

# ---------------------------------------------------------------------------
# RARITY TIERS
# ---------------------------------------------------------------------------
RARITIES = {
    "common":    {"name": "Common",    "color": "#9aa89a", "weight": 55, "mult": 1.0},
    "uncommon":  {"name": "Uncommon",  "color": "#33ff66", "weight": 28, "mult": 2.5},
    "rare":      {"name": "Rare",      "color": "#55aaff", "weight": 12, "mult": 6.0},
    "epic":      {"name": "Epic",      "color": "#cc66ff", "weight": 4.5, "mult": 15.0},
    "legendary": {"name": "Legendary", "color": "#ffaa00", "weight": 0.5, "mult": 40.0},
}
RARITY_ORDER = ["common", "uncommon", "rare", "epic", "legendary"]

# drop chance per target tier (0-4+): probability a hack yields ANY item
DROP_CHANCE = {0: 0.45, 1: 0.50, 2: 0.58, 3: 0.70, 4: 0.80}

# ---------------------------------------------------------------------------
# ITEM DEFINITIONS
# kind: "cache" (instant), "gear" (equippable permanent bonus), "title" (cosmetic)
# ---------------------------------------------------------------------------
ITEMS = {
    # --- common: small instant caches ---
    "credit_chip": {
        "name": "Credit Chip", "rarity": "common", "kind": "cache", "icon": "▣",
        "desc": "A stolen credit chip. Instant credits.",
        "effect": {"credits_mult": 0.5},  # x target loot credits
    },
    "data_fragment": {
        "name": "Data Fragment", "rarity": "common", "kind": "cache", "icon": "▤",
        "desc": "A fragment of someone's database. Instant data.",
        "effect": {"data_mult": 0.5},
    },
    "worn_keyboard": {
        "name": "Worn Keyboard", "rarity": "common", "kind": "gear", "icon": "⌨",
        "desc": "Your first real tool. +4% idle script output.",
        "effect": {"idle_mult": 0.04},
    },
    # --- uncommon ---
    "proxy_token": {
        "name": "Proxy Token", "rarity": "uncommon", "kind": "cache", "icon": "◈",
        "desc": "Spare proxy credits. Instant credits + data.",
        "effect": {"credits_mult": 0.8, "data_mult": 0.8},
    },
    "lucky_socks": {
        "name": "Lucky Socks", "rarity": "uncommon", "kind": "gear", "icon": "🧦",
        "desc": "+3% loot from all hacks, +50% luck. Don't ask.",
        "effect": {"loot_mult": 0.03, "luck": 0.5},
    },
    "coffee_iv": {
        "name": "Coffee IV Drip", "rarity": "uncommon", "kind": "gear", "icon": "☕",
        "desc": "+5% idle script output. Stay awake.",
        "effect": {"idle_mult": 0.05},
    },
    # --- rare ---
    "ghost_key": {
        "name": "Ghost Key", "rarity": "rare", "kind": "gear", "icon": "🗝",
        "desc": "-8% trace gain during hacks.",
        "effect": {"trace_mult": -0.08},
    },
    "overclock_chip": {
        "name": "Overclock Chip", "rarity": "rare", "kind": "gear", "icon": "⚡",
        "desc": "+10% exploit damage.",
        "effect": {"damage_mult": 0.10},
    },
    "data_siphon": {
        "name": "Data Siphon", "rarity": "rare", "kind": "gear", "icon": "🜚",
        "desc": "+15% data from all sources.",
        "effect": {"data_mult_perm": 0.15},
    },
    "title_scriptkiddie": {
        "name": "Title: Script Kiddie", "rarity": "rare", "kind": "title", "icon": "🏷",
        "desc": "Everyone starts somewhere.",
        "effect": {"title": "Script Kiddie"},
    },
    # --- epic ---
    "black_ice": {
        "name": "Black ICE Shard", "rarity": "epic", "kind": "gear", "icon": "❄",
        "desc": "+20% exploit damage, +5% trace gain. Power has a price.",
        "effect": {"damage_mult": 0.20, "trace_mult": 0.05},
    },
    "phantom_cloak": {
        "name": "Phantom Cloak", "rarity": "epic", "kind": "gear", "icon": "🧥",
        "desc": "-15% trace gain. You were never here.",
        "effect": {"trace_mult": -0.15},
    },
    "golden_parachute": {
        "name": "Golden Parachute", "rarity": "epic", "kind": "gear", "icon": "🪂",
        "desc": "+25% credits from all hacks.",
        "effect": {"credits_mult_perm": 0.25},
    },
    "title_ghost": {
        "name": "Title: Ghost", "rarity": "epic", "kind": "title", "icon": "🏷",
        "desc": "For those who leave no trace.",
        "effect": {"title": "Ghost"},
    },
    # --- legendary ---
    "echo_core": {
        "name": "The Echo Core", "rarity": "legendary", "kind": "gear", "icon": "🌒",
        "desc": "+50% ALL output — hacks, scripts, everything. The heart of Dark Echo.",
        "effect": {"all_mult": 0.50},
    },
    "zero_day_crown": {
        "name": "Zero-Day Crown", "rarity": "legendary", "kind": "gear", "icon": "👑",
        "desc": "+35% exploit damage and +10% crit chance.",
        "effect": {"damage_mult": 0.35, "crit_chance": 0.10},
    },
    "infinite_loop": {
        "name": "Infinite Loop", "rarity": "legendary", "kind": "gear", "icon": "∞",
        "desc": "+100% idle script output. It never stops.",
        "effect": {"idle_mult": 1.00},
    },
    "title_legend": {
        "name": "Title: Legend", "rarity": "legendary", "kind": "title", "icon": "🏷",
        "desc": "They will tell stories about you.",
        "effect": {"title": "Legend"},
    },
}

# which items can drop at which target tier (min tier required)
ITEM_MIN_TIER = {
    "credit_chip": 0, "data_fragment": 0, "worn_keyboard": 0,
    "proxy_token": 0, "lucky_socks": 0, "coffee_iv": 1,
    "ghost_key": 1, "overclock_chip": 2, "data_siphon": 1, "title_scriptkiddie": 2,
    "black_ice": 2, "phantom_cloak": 2, "golden_parachute": 3, "title_ghost": 3,
    "echo_core": 3, "zero_day_crown": 3, "infinite_loop": 4, "title_legend": 4,
}

MAX_EQUIPPED = 3


# ---------------------------------------------------------------------------
# DROP LOGIC
# ---------------------------------------------------------------------------

def roll_rarity(tier: int, luck: float, rng: random.Random) -> str | None:
    """Roll a rarity tier, or None if no drop. Higher tier + luck = better odds."""
    drop_chance = DROP_CHANCE.get(min(tier, 4), 0.80) + luck * 0.02
    if rng.random() > min(drop_chance, 0.95):
        return None
    # build weighted table; higher tiers shift weight toward rarer items
    tier_bonus = min(tier, 4)
    weights = {}
    for r in RARITY_ORDER:
        w = RARITIES[r]["weight"]
        # each tier above 0 shifts probability mass toward rare+ items
        if r in ("rare", "epic", "legendary"):
            w *= (1.0 + 0.35 * tier_bonus)
        if r == "legendary":
            w *= (1.0 + luck * 0.5)
        weights[r] = w
    total = sum(weights.values())
    roll = rng.random() * total
    acc = 0.0
    for r in RARITY_ORDER:
        acc += weights[r]
        if roll <= acc:
            return r
    return "common"


def item_level_factor(level: int) -> float:
    """Stat multiplier for an item's level. Level 1 = 1.0x, each level +30%."""
    return 1.0 + 0.30 * (max(1, level) - 1)


def item_price(base_price: int, level: int) -> int:
    """Store price for an item at a given level — steep curve so high-level
    gear costs dramatically more than low-level gear."""
    return int(base_price * (1.55 ** (max(1, level) - 1)))


def roll_item(tier: int, luck: float, rng: random.Random,
              exclude_titles: set[str] | None = None,
              player_level: int = 1) -> dict | None:
    """Roll a concrete item drop for a hack win. Returns item instance or None.
    Gear gets an item `level` that scales with the enemy tier / player level;
    higher-level gear has proportionally stronger stats."""
    rarity = roll_rarity(tier, luck, rng)
    if rarity is None:
        return None
    exclude_titles = exclude_titles or set()

    def _allowed(iid: str, it: dict, r: str) -> bool:
        if it["rarity"] != r or ITEM_MIN_TIER.get(iid, 0) > tier:
            return False
        # don't drop a title the player already owns
        if it["kind"] == "title" and it.get("effect", {}).get("title") in exclude_titles:
            return False
        return True

    # candidate items of this rarity that are allowed at this tier
    candidates = [iid for iid, it in ITEMS.items() if _allowed(iid, it, rarity)]
    if not candidates:
        # fall back to a lower rarity that has candidates
        for r in reversed(RARITY_ORDER):
            candidates = [iid for iid, it in ITEMS.items() if _allowed(iid, it, r)]
            if candidates:
                rarity = r
                break
    if not candidates:
        return None
    iid = rng.choice(candidates)
    item = ITEMS[iid]
    # Item level: scales with enemy tier and player level, with some variance.
    # Only gear gets levels; titles/caches are level-less.
    if item["kind"] == "gear":
        base_lvl = 1 + tier * 2 + max(0, (player_level - 1) // 4)
        lvl = max(1, base_lvl + rng.randint(-1, 2))
    else:
        lvl = 1
    return {
        "uid": rng.randbytes(6).hex(),
        "id": iid,
        "name": item["name"],
        "rarity": rarity,
        "kind": item["kind"],
        "icon": item["icon"],
        "desc": item["desc"],
        "effect": item["effect"],
        "level": lvl,
        "equipped": False,
    }


def apply_cache_item(state: dict, item: dict, target_loot: dict) -> dict:
    """Apply an instant cache item. Returns what was gained."""
    eff = item["effect"]
    gained = {}
    if "credits_mult" in eff:
        amount = int(target_loot.get("credits", 100) * eff["credits_mult"])
        state["credits"] += amount
        state["total_earned"] = state.get("total_earned", 0.0) + amount
        gained["credits"] = amount
    if "data_mult" in eff:
        amount = int(target_loot.get("data", 50) * eff["data_mult"])
        state["data"] += amount
        gained["data"] = amount
    return gained


# ---------------------------------------------------------------------------
# GEAR BONUSES — consumed by engine.py / hack.py
# ---------------------------------------------------------------------------

def gear_bonus(state: dict, effect_key: str) -> float:
    """Sum an effect across all equipped gear, scaled by each item's level.
    Percentage-critical stats (crit_chance, trace_mult reduction) are softly
    capped so very high item levels don't break combat balance."""
    total = 0.0
    for item in state.get("inventory", []):
        if item.get("kind") == "gear" and item.get("equipped"):
            base = item.get("effect", {}).get(effect_key, 0.0)
            if base:
                total += base * item_level_factor(item.get("level", 1))
    if effect_key == "crit_chance":
        total = min(0.35, total)
    elif effect_key == "trace_mult":
        total = max(-0.40, total)
    return total


def equip_item(state: dict, uid: str) -> dict:
    inv = state.get("inventory", [])
    item = next((i for i in inv if i["uid"] == uid), None)
    if not item:
        return {"ok": False, "error": "Item not found."}
    if item["kind"] != "gear":
        return {"ok": False, "error": "Only gear can be equipped."}
    if item.get("equipped"):
        item["equipped"] = False
        return {"ok": True, "equipped": False, "item": item["name"]}
    if any(i.get("equipped") and i.get("id") == item.get("id") for i in inv):
        return {"ok": False, "error": f"You already have {item['name']} equipped."}
    equipped_count = sum(1 for i in inv if i.get("kind") == "gear" and i.get("equipped"))
    if equipped_count >= MAX_EQUIPPED:
        return {"ok": False, "error": f"Max {MAX_EQUIPPED} gear items equipped. Unequip one first."}
    item["equipped"] = True
    return {"ok": True, "equipped": True, "item": item["name"]}


def set_title(state: dict, title: str | None) -> dict:
    state["active_title"] = title
    return {"ok": True, "title": title}


def owned_titles(state: dict) -> list[str]:
    return list(dict.fromkeys(
        i["effect"]["title"] for i in state.get("inventory", [])
        if i.get("kind") == "title" and "title" in i.get("effect", {})
    ))
