"""
Dark Echo — rotating store.
Stock refreshes every few hours (seeded by time window) so players have a
reason to log back in. Buy gear/scripts/rare exploits with credits, sell
duplicate items, and browse a "black market" of ultra-rare goods.
"""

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
        "desc": "+1 permanent max AP in every hack. Stacks up to 3.",
        "effect": {"ap_bonus": 1}, "max_owned": 3,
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


def get_crypto_stock(state: dict) -> dict:
    """Crypto exchange view with owned counts and affordability."""
    crypto = int(state.get("crypto", 0))
    owned = state.get("crypto_upgrades", {})
    items = []
    for iid, it in CRYPTO_ITEMS.items():
        count = owned.get(iid, 0)
        maxed = count >= it.get("max_owned", 1)
        items.append({
            **it, "id": iid, "owned": count, "maxed": maxed,
            "affordable": crypto >= it["price"] and not maxed,
        })
    return {"items": items, "crypto": crypto}


def buy_crypto_item(state: dict, item_id: str) -> dict:
    if item_id not in CRYPTO_ITEMS:
        return {"ok": False, "error": "Unknown crypto item."}
    item = CRYPTO_ITEMS[item_id]
    owned = state.setdefault("crypto_upgrades", {})
    count = owned.get(item_id, 0)
    if count >= item.get("max_owned", 1):
        return {"ok": False, "error": "Already at max stacks."}
    price = item["price"]
    if int(state.get("crypto", 0)) < price:
        return {"ok": False, "error": f"Not enough crypto (need {price})."}

    state["crypto"] = int(state.get("crypto", 0)) - price
    kind = "exploit" if "exploit" in item else ("title" if item.get("effect", {}).get("title") else "upgrade")
    if kind == "exploit":
        # Nemesis is statically defined in content.py (store_only=True).
        # Buying only records ownership; is_action_unlocked reads store_exploits.
        state.setdefault("store_exploits", [])
        if item_id not in state["store_exploits"]:
            state["store_exploits"].append(item_id)
        owned[item_id] = 1
    elif kind == "title":
        owned[item_id] = 1
        # titles live in inventory so the existing title system can use them
        state.setdefault("inventory", []).append({
            "uid": random.randbytes(6).hex(), "id": item_id, "name": item["name"],
            "rarity": "legendary", "kind": "title", "icon": item["icon"],
            "desc": item["desc"], "effect": item["effect"], "level": 1, "equipped": False,
        })
    else:
        owned[item_id] = count + 1
    st.add_log(state, f"Bought {item['name']} for {price} crypto.", "market")
    return {"ok": True, "item": item["name"], "spent": price}


def _window_seed(hours: int, salt: str = "") -> int:
    return int(time.time() // (hours * 3600)) + hash(salt) % 100000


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
    price = view["price"]
    if state["credits"] < price:
        return {"ok": False, "error": "Not enough credits."}

    state["credits"] -= price
    kind = item["kind"]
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
