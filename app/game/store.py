"""
Dark Echo — rotating store.
Stock refreshes every few hours (seeded by time window) so players have a
reason to log back in. Buy gear/scripts/rare exploits with credits, sell
duplicate items, and browse a "black market" of ultra-rare goods.
"""

import hashlib
import random
import time
from . import state as st
from . import loot as loot_mod
from .content import SCRIPTS, EXPLOITS

ROTATE_HOURS = 3          # stock refreshes every 3 hours
BLACK_MARKET_ROTATE = 12  # black market refreshes every 12 hours

# Store-only items (not found in normal drops)
STORE_ITEMS = {
    "antivirus_basic": {
        "name": "Antivirus Basic", "kind": "gear", "icon": "🛡", "price": 400,
        "desc": "+1 antivirus. Reduces credits stolen when raided.",
        "effect": {"antivirus": 1}, "rarity": "uncommon",
    },
    "antivirus_pro": {
        "name": "Antivirus Pro", "kind": "gear", "icon": "🛡", "price": 2500,
        "desc": "+2 antivirus. Strong raid damage reduction.",
        "effect": {"antivirus": 2}, "rarity": "rare",
    },
    "firewall_hw": {
        "name": "Hardware Firewall", "kind": "gear", "icon": "🧱", "price": 1800,
        "desc": "+2 firewall. Lowers the chance of being raided offline.",
        "effect": {"firewall": 2}, "rarity": "rare",
    },
    "luck_charm": {
        "name": "Luck Charm", "kind": "gear", "icon": "🍀", "price": 3000,
        "desc": "+1 luck. Better drop rates and rarer loot.",
        "effect": {"luck": 1.0}, "rarity": "epic",
    },
    # rare scripts (store exclusives)
    "script_blackmarket": {
        "name": "Black-Market Botnet", "kind": "script", "icon": "🕷", "price": 8000,
        "desc": "A rare script: +8 credits & data per second.",
        "script": {"resource": "both", "base_rate": 8.0}, "rarity": "epic",
    },
    # rare exploits (store exclusives)
    "exploit_heartbleed": {
        "name": "Exploit: Heartbleed", "kind": "exploit", "icon": "💉", "price": 6000,
        "desc": "Rare exploit. 180 damage, low trace. Unlocks permanently.",
        "exploit": {"damage": 180, "trace": 8, "ap": 2, "cooldown": 2}, "rarity": "epic",
    },
}

# Black market: ultra-rare, expensive, rotates slowly
BLACK_MARKET_ITEMS = {
    "bm_echo_fragment": {
        "name": "Echo Fragment", "kind": "gear", "icon": "🌒", "price": 60000,
        "desc": "+15% ALL output. A shard of the Echo Core.",
        "effect": {"all_mult": 0.15}, "rarity": "legendary",
    },
    "bm_ghost_protocol": {
        "name": "Ghost Protocol Chip", "kind": "gear", "icon": "👻", "price": 45000,
        "desc": "+3 firewall and +2 antivirus. You are untouchable.",
        "effect": {"firewall": 3, "antivirus": 2}, "rarity": "legendary",
    },
    "exploit_event_horizon": {
        "name": "Exploit: Event Horizon", "kind": "exploit", "icon": "🌀", "price": 90000,
        "desc": "Legendary exploit. 900 damage, moderate trace. Unlocks permanently.",
        "exploit": {"damage": 900, "trace": 30, "ap": 4, "cooldown": 5}, "rarity": "legendary",
    },
}

SELL_PRICES = {  # fraction of value when selling duplicates
    "common": 0.25, "uncommon": 0.3, "rare": 0.35, "epic": 0.4, "legendary": 0.5,
}

# --- Crypto Exchange: premium items bought ONLY with crypto (from Port Override).
# These can NOT be bought with credits or data. Effects are permanent.
CRYPTO_ITEMS = {
    "crypto_ap_core": {
        "name": "AP Core", "icon": "⚡", "price": 40,
        "desc": "+1 permanent max AP in every hack. Rare crate pull. Max 1.",
        "effect": {"ap_bonus": 1}, "max_owned": 1,
    },
    "crypto_overclock": {
        "name": "Overclock Chip", "icon": "🧠", "price": 55,
        "desc": "+10% permanent exploit damage. Stacks up to 5.",
        "effect": {"damage_mult": 0.10}, "max_owned": 5,
    },
    "crypto_ghost_key": {
        "name": "Ghost Key", "icon": "👻", "price": 50,
        "desc": "-10% permanent trace gain. Stacks up to 3.",
        "effect": {"trace_mult": -0.10}, "max_owned": 3,
    },
    "crypto_midas": {
        "name": "Midas Protocol", "icon": "🤖", "price": 80,
        "desc": "+15% permanent ALL output (idle + hacks). Stacks up to 3.",
        "effect": {"all_mult": 0.15}, "max_owned": 3,
    },
    "crypto_luck": {
        "name": "Loaded Dice", "icon": "🎲", "price": 45,
        "desc": "+1 permanent luck (better drops). Stacks up to 3.",
        "effect": {"luck": 1.0}, "max_owned": 3,
    },
    "crypto_title_phantom": {
        "name": "Title: Phantom", "icon": "🎭", "price": 30,
        "desc": "Exclusive cosmetic title 'Phantom'. Flex it on the leaderboard.",
        "effect": {"title": "Phantom"}, "max_owned": 1,
    },
    "crypto_exploit_nemesis": {
        "name": "Exploit: Nemesis", "icon": "☠️", "price": 120,
        "desc": "Ultimate exploit: 1500 dmg, 20 trace, 3 AP, cd 4. Found nowhere else.",
        "exploit": {"damage": 1500, "trace": 20, "ap": 3, "cooldown": 4},
        "max_owned": 1,
    },
}


def crypto_bonus(state: dict, effect_key: str) -> float:
    """Sum a permanent effect across all owned crypto upgrades."""
    total = 0.0
    owned = state.get("crypto_upgrades", {})
    for iid, count in owned.items():
        if count <= 0:
            continue
        item = CRYPTO_ITEMS.get(iid)
        if not item:
            continue
        total += item.get("effect", {}).get(effect_key, 0.0) * count
    return total


# --- Crypto Crate: a lootbox. Strong permanent upgrades are NOT sold directly;
# you gamble a crate and usually get credits/xp/data, sometimes an upgrade,
# and rarely the big ones (AP Core, Nemesis). ---
CRATE_PRICE = 30  # crypto per crate

# Loot table: (weight, kind, payload). Kinds: credits/xp/data/upgrade/title/exploit.
CRATE_TABLE = [
    (40, "credits", None),
    (20, "xp", None),
    (15, "data", None),
    (13, "upgrade", ["crypto_overclock", "crypto_ghost_key", "crypto_midas", "crypto_luck"]),
    (6,  "title", "crypto_title_phantom"),
    (4,  "upgrade", ["crypto_ap_core"]),          # rare: permanent +1 AP
    (2,  "exploit", "crypto_exploit_nemesis"),    # very rare: ultimate exploit
]


def _grant_crate_item(state: dict, item_id: str) -> str:
    """Grant a crypto item as a crate reward. Returns a description.
    Falls back to credits if the item is already maxed."""
    item = CRYPTO_ITEMS[item_id]
    owned = state.setdefault("crypto_upgrades", {})
    count = owned.get(item_id, 0)
    if count >= item.get("max_owned", 1):
        # already maxed -> consolation credits instead
        amount = 400 * max(1, state.get("level", 1))
        state["credits"] += amount
        state["total_earned"] = state.get("total_earned", 0.0) + amount
        return f"{item['name']} (already maxed) → converted to {amount} credits"
    kind = "exploit" if "exploit" in item else ("title" if item.get("effect", {}).get("title") else "upgrade")
    if kind == "exploit":
        state.setdefault("store_exploits", [])
        if item_id not in state["store_exploits"]:
            state["store_exploits"].append(item_id)
        owned[item_id] = 1
    elif kind == "title":
        owned[item_id] = 1
        state.setdefault("inventory", []).append({
            "uid": random.randbytes(6).hex(), "id": item_id, "name": item["name"],
            "rarity": "legendary", "kind": "title", "icon": item["icon"],
            "desc": item["desc"], "effect": item["effect"], "level": 1, "equipped": False,
        })
    else:
        owned[item_id] = count + 1
    return f"{item['icon']} {item['name']}"


def open_crate(state: dict, rng: random.Random | None = None) -> dict:
    """Open a crypto crate: pay CRATE_PRICE crypto, get a random reward."""
    rng = rng or random
    if int(state.get("crypto", 0)) < CRATE_PRICE:
        return {"ok": False, "error": f"Not enough crypto (need {CRATE_PRICE})."}
    state["crypto"] = int(state.get("crypto", 0)) - CRATE_PRICE
    state["crates_opened"] = int(state.get("crates_opened", 0)) + 1

    # weighted pick
    total = sum(w for w, _, _ in CRATE_TABLE)
    roll = rng.uniform(0, total)
    acc = 0
    kind, payload = "credits", None
    for w, k, p in CRATE_TABLE:
        acc += w
        if roll <= acc:
            kind, payload = k, p
            break

    level = max(1, state.get("level", 1))
    rarity = "common"
    if kind == "credits":
        amount = int(rng.uniform(300, 700) * level)
        state["credits"] += amount
        state["total_earned"] = state.get("total_earned", 0.0) + amount
        reward = f"🪙 {amount} credits"
    elif kind == "xp":
        amount = int(rng.uniform(40, 90) * (1 + level * 0.15))
        from . import state as _st
        _st.grant_xp(state, amount)
        reward = f"📈 {amount} XP"
    elif kind == "data":
        amount = int(rng.uniform(200, 500) * level)
        state["data"] += amount
        reward = f"💾 {amount} data"
    elif kind == "upgrade":
        item_id = rng.choice(payload)
        reward = _grant_crate_item(state, item_id)
        rarity = "epic" if item_id == "crypto_ap_core" else "rare"
    elif kind == "title":
        reward = _grant_crate_item(state, payload)
        rarity = "epic"
    elif kind == "exploit":
        reward = _grant_crate_item(state, payload)
        rarity = "legendary"
    else:
        reward = "?"

    st.add_log(state, f"Opened a crypto crate: {reward}.", "market")
    return {"ok": True, "reward": reward, "kind": kind, "rarity": rarity,
            "crypto_left": int(state["crypto"])}


def get_crate_view(state: dict) -> dict:
    """Crypto crate view: price, balance, owned upgrades, and the loot odds."""
    owned = state.get("crypto_upgrades", {})
    upgrades = []
    for iid, it in CRYPTO_ITEMS.items():
        upgrades.append({
            "id": iid, "name": it["name"], "icon": it["icon"], "desc": it["desc"],
            "owned": owned.get(iid, 0), "max_owned": it.get("max_owned", 1),
        })
    total = sum(w for w, _, _ in CRATE_TABLE)
    odds = [{"weight": w, "kind": k, "chance": round(w / total * 100, 1)} for w, k, _ in CRATE_TABLE]
    return {
        "crate_price": CRATE_PRICE,
        "crypto": int(state.get("crypto", 0)),
        "crates_opened": int(state.get("crates_opened", 0)),
        "can_afford": int(state.get("crypto", 0)) >= CRATE_PRICE,
        "upgrades": upgrades,
        "odds": odds,
    }


def _window_seed(hours: int, salt: str = "") -> int:
    salt_int = int(hashlib.sha256(salt.encode()).hexdigest()[:8], 16)
    return int(time.time() // (hours * 3600)) + (salt_int % 100000)


def get_stock(state: dict) -> dict:
    """Current rotating stock + black market, seeded by time window."""
    rng = random.Random(_window_seed(ROTATE_HOURS, "store"))
    bm_rng = random.Random(_window_seed(BLACK_MARKET_ROTATE, "blackmarket"))

    # pick a rotating subset of store items
    store_ids = list(STORE_ITEMS.keys())
    rng.shuffle(store_ids)
    stock = store_ids[:4]  # 4 items per rotation

    bm_ids = list(BLACK_MARKET_ITEMS.keys())
    bm_rng.shuffle(bm_ids)
    black = bm_ids[:2]  # 2 black market items

    # seconds until next rotation
    now = time.time()
    next_rotate = int((now // (ROTATE_HOURS * 3600) + 1) * ROTATE_HOURS * 3600)
    next_bm = int((now // (BLACK_MARKET_ROTATE * 3600) + 1) * BLACK_MARKET_ROTATE * 3600)

    player_level = state.get("level", 1)

    def item_view(iid, table, rng):
        it = table[iid]
        owned = _owned_count(state, iid, it)
        view = {**it, "id": iid, "owned": owned}
        if it["kind"] == "gear":
            # Gear in the store carries an item level that scales with the
            # player's level (stable within a rotation via the seeded rng).
            # Higher level = stronger stats AND a steeply higher price.
            base_lvl = 1 + (player_level - 1) // 2
            lvl = max(1, base_lvl + rng.randint(-1, 2))
            price = loot_mod.item_price(it["price"], lvl)
            view["level"] = lvl
            view["base_price"] = it["price"]
            view["price"] = price
        view["affordable"] = state["credits"] >= view["price"]
        return view

    return {
        "stock": [item_view(i, STORE_ITEMS, rng) for i in stock],
        "black_market": [item_view(i, BLACK_MARKET_ITEMS, bm_rng) for i in black],
        "rotate_in": next_rotate - int(now),
        "black_market_in": next_bm - int(now),
        "credits": int(state["credits"]),
    }


def _owned_count(state: dict, iid: str, item: dict) -> int:
    if item["kind"] == "gear":
        return sum(1 for i in state.get("inventory", []) if i.get("id") == iid)
    if item["kind"] == "script":
        return 1 if iid in state.get("scripts", {}) or iid in state.get("store_scripts", []) else 0
    if item["kind"] == "exploit":
        return 1 if iid in state.get("researched", []) or iid in state.get("store_exploits", []) else 0
    return 0


def buy_item(state: dict, item_id: str) -> dict:
    table = {**STORE_ITEMS, **BLACK_MARKET_ITEMS}
    if item_id not in table:
        return {"ok": False, "error": "Item not in stock."}
    # Use the *stock view* so the price/level match exactly what the player saw
    # (gear prices scale with item level).
    stock = get_stock(state)
    views = {i["id"]: i for i in stock["stock"] + stock["black_market"]}
    if item_id not in views:
        return {"ok": False, "error": "Item not in current stock."}
    view = views[item_id]
    item = table[item_id]
    kind = item["kind"]
    if kind == "exploit" and item_id in state.get("store_exploits", []):
        return {"ok": False, "error": "You already own this exploit."}
    price = view["price"]
    if state["credits"] < price:
        return {"ok": False, "error": "Not enough credits."}

    state["credits"] -= price
    if kind == "gear":
        state.setdefault("inventory", []).append({
            "uid": random.randbytes(6).hex(), "id": item_id, "name": item["name"],
            "rarity": item["rarity"], "kind": "gear", "icon": item["icon"],
            "desc": item["desc"], "effect": item["effect"],
            "level": view.get("level", 1), "equipped": False,
        })
    elif kind == "script":
        # Store scripts are statically defined in content.py (store_only=True).
        # Buying one just increments the owned count in the player's state.
        state.setdefault("store_scripts", []).append(item_id)
        sid = f"store_{item_id}"
        state.setdefault("scripts", {})
        state["scripts"][sid] = state["scripts"].get(sid, 0) + 1
    elif kind == "exploit":
        # Store exploits are statically defined in content.py with store_only=True.
        # Buying one just records ownership in the player's state; the unlock
        # check (engine.is_action_unlocked) reads state["store_exploits"].
        if item_id not in state.setdefault("store_exploits", []):
            state["store_exploits"].append(item_id)
    st.add_log(state, f"Bought {item['name']} for {price} credits.", "market")
    return {"ok": True, "item": item["name"], "spent": price}


def sell_item(state: dict, uid: str) -> dict:
    """Sell a duplicate inventory item for credits."""
    inv = state.get("inventory", [])
    item = next((i for i in inv if i["uid"] == uid), None)
    if not item:
        return {"ok": False, "error": "Item not found."}
    if item.get("equipped"):
        return {"ok": False, "error": "Unequip before selling."}
    # only allow selling duplicates (keep at least one)
    same = [i for i in inv if i.get("id") == item.get("id")]
    if len(same) <= 1:
        return {"ok": False, "error": "Can't sell your only copy."}
    base = {"common": 100, "uncommon": 300, "rare": 900, "epic": 3000, "legendary": 12000}
    # sale value scales with the item's level, so high-level duplicates are worth more
    level_mult = loot_mod.item_level_factor(item.get("level", 1))
    price = int(base.get(item["rarity"], 100) * SELL_PRICES.get(item["rarity"], 0.3) * level_mult)
    state["credits"] += price
    state["inventory"] = [i for i in inv if i["uid"] != uid]
    st.add_log(state, f"Sold {item['name']} for {price} credits.", "market")
    return {"ok": True, "item": item["name"], "earned": price}
