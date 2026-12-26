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
    "bm_singularity": {
        "name": "Exploit: Singularity", "kind": "exploit", "icon": "🌀", "price": 90000,
        "desc": "Legendary exploit. 900 damage, moderate trace.",
        "exploit": {"damage": 900, "trace": 30, "ap": 4, "cooldown": 5}, "rarity": "legendary",
    },
}

SELL_PRICES = {  # fraction of value when selling duplicates
    "common": 0.25, "uncommon": 0.3, "rare": 0.35, "epic": 0.4, "legendary": 0.5,
}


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

    def item_view(iid, table):
        it = table[iid]
        owned = _owned_count(state, iid, it)
        return {**it, "id": iid, "owned": owned,
                "affordable": state["credits"] >= it["price"]}

    return {
        "stock": [item_view(i, STORE_ITEMS) for i in stock],
        "black_market": [item_view(i, BLACK_MARKET_ITEMS) for i in black],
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
    item = table[item_id]
    # check it's actually in the current rotation
    stock = get_stock(state)
    available = {i["id"] for i in stock["stock"] + stock["black_market"]}
    if item_id not in available:
        return {"ok": False, "error": "Item not in current stock."}
    if state["credits"] < item["price"]:
        return {"ok": False, "error": "Not enough credits."}

    state["credits"] -= item["price"]
    kind = item["kind"]
    if kind == "gear":
        state.setdefault("inventory", []).append({
            "uid": random.randbytes(6).hex(), "id": item_id, "name": item["name"],
            "rarity": item["rarity"], "kind": "gear", "icon": item["icon"],
            "desc": item["desc"], "effect": item["effect"], "equipped": False,
        })
    elif kind == "script":
        state.setdefault("store_scripts", []).append(item_id)
        # store scripts act as an extra idle generator
        state.setdefault("scripts", {})
        sc = item["script"]
        sid = f"store_{item_id}"
        from .content import SCRIPTS as _S
        _S[sid] = {"name": item["name"], "desc": item["desc"], "resource": sc["resource"],
                   "base_rate": sc["base_rate"], "base_cost": 10**9, "cost_mult": 2.0,
                   "unlock_level": 1}
        state["scripts"][sid] = state["scripts"].get(sid, 0) + 1
    elif kind == "exploit":
        state.setdefault("store_exploits", []).append(item_id)
        state.setdefault("researched", []).append(item_id)
        from .content import ALL_ACTIONS, EXPLOITS as _E
        ex = item["exploit"]
        _E[item_id] = {"name": item["name"].replace("Exploit: ", ""), "desc": item["desc"],
                       "damage": ex["damage"], "trace": ex["trace"], "ap": ex["ap"],
                       "cooldown": ex["cooldown"], "unlock_level": 1, "research_cost": 0,
                       "kind": "exploit"}
        ALL_ACTIONS[item_id] = _E[item_id]
    st.add_log(state, f"Bought {item['name']} for {item['price']} credits.", "market")
    return {"ok": True, "item": item["name"], "spent": item["price"]}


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
    price = int(base.get(item["rarity"], 100) * SELL_PRICES.get(item["rarity"], 0.3))
    state["credits"] += price
    state["inventory"] = [i for i in inv if i["uid"] != uid]
    st.add_log(state, f"Sold {item['name']} for {price} credits.", "market")
    return {"ok": True, "item": item["name"], "earned": price}
