"""
Dark Echo — idle engine.
Handles passive resource generation (online + offline), script purchasing,
research, skill upgrades, heat decay and prestige.
"""

import time
import random
from .content import SCRIPTS, ALL_ACTIONS, SKILLS, xp_for_level
from . import state as st
from . import loot as loot_mod
from . import store as store_mod

BASE_OFFLINE_HOURS = 5
# Time beyond this threshold counts as "offline" and earns at a reduced rate,
# so coming back after hours away doesn't make you instantly rich.
OFFLINE_THRESHOLD_SECONDS = 300   # 5 minutes
OFFLINE_RATE = 0.6                # offline time earns 60%
HEAT_DECAY_PER_HOUR = 4.0       # heat lost per hour idle
HEAT_MAX = 100.0


# --- idle generation ---------------------------------------------------------

def script_output(state: dict) -> dict:
    """Current per-second output of all owned scripts: {'credits': x, 'data': y}."""
    idle_mult = (1.0 + st.skill_bonus(state, "idle_mult")
                 + loot_mod.gear_bonus(state, "idle_mult")
                 + loot_mod.gear_bonus(state, "all_mult")
                 + store_mod.crypto_bonus(state, "all_mult")) * state.get("prestige_mult", 1.0)
    out = {"credits": 0.0, "data": 0.0}
    for sid, count in state.get("scripts", {}).items():
        if count <= 0:
            continue
        s = SCRIPTS.get(sid)
        if not s:
            continue
        rate = s["base_rate"] * count * idle_mult
        if s["resource"] in ("credits", "both"):
            out["credits"] += rate
        if s["resource"] in ("data", "both"):
            out["data"] += rate
    # permanent credit/data multipliers from gear
    out["credits"] *= (1.0 + loot_mod.gear_bonus(state, "credits_mult_perm"))
    out["data"] *= (1.0 + loot_mod.gear_bonus(state, "data_mult_perm"))
    return out


def script_cost(state: dict, script_id: str) -> int:
    """Cost of the next unit of a script (exponential scaling)."""
    s = SCRIPTS[script_id]
    owned = state.get("scripts", {}).get(script_id, 0)
    cost_mult = max(0.5, 1.0 - st.skill_bonus(state, "cost_mult"))
    return int(s["base_cost"] * (s["cost_mult"] ** owned) * cost_mult)


# --- random idle events --------------------------------------------------------

RANDOM_EVENTS = [
    {"id": "cred_dump", "kind": "good", "weight": 30,
     "msg": "Your botnet found a credentials dump!",
     "apply": lambda s, mag: _gain(s, "credits", 60 * mag)},
    {"id": "data_mining", "kind": "good", "weight": 30,
     "msg": "A script struck a data vein!",
     "apply": lambda s, mag: _gain(s, "data", 40 * mag)},
    {"id": "zero_day_find", "kind": "good", "weight": 8,
     "msg": "One of your scripts discovered a zero-day! Bonus data.",
     "apply": lambda s, mag: _gain(s, "data", 300 * mag)},
    {"id": "wallet_fall", "kind": "good", "weight": 5,
     "msg": "A misplaced wallet of credits landed in your lap!",
     "apply": lambda s, mag: _gain(s, "credits", 500 * mag)},
    {"id": "script_detected", "kind": "bad", "weight": 20,
     "msg": "A script got flagged! Data lost in the cleanup.",
     "apply": lambda s, mag: _gain(s, "data", -30 * mag)},
    {"id": "ip_banned", "kind": "bad", "weight": 15,
     "msg": "One of your IPs got banned. Minor credit loss.",
     "apply": lambda s, mag: _gain(s, "credits", -40 * mag)},
    {"id": "heat_spike", "kind": "bad", "weight": 12,
     "msg": "Someone sniffed around your connection. Heat rising!",
     "apply": lambda s, mag: add_heat(s, 8 * mag)},
]


def _gain(state: dict, resource: str, amount: float):
    if resource == "credits":
        state["credits"] = max(0.0, state["credits"] + amount)
        if amount > 0:
            state["total_earned"] = state.get("total_earned", 0.0) + amount
    elif resource == "data":
        state["data"] = max(0.0, state["data"] + amount)


def roll_random_event(state: dict, elapsed_seconds: int, rng: random.Random) -> dict | None:
    """Chance of a random event scales with elapsed time and script count.
    Roughly one event per ~20 min of active idling with a few scripts."""
    script_count = sum(state.get("scripts", {}).values())
    if script_count == 0 or elapsed_seconds < 30:
        return None
    # probability per tick: modest, scales with scripts and time
    chance = min(0.30, 0.004 * script_count * (elapsed_seconds / 60.0))
    if rng.random() > chance:
        return None
    total_w = sum(e["weight"] for e in RANDOM_EVENTS)
    roll = rng.random() * total_w
    acc = 0
    for e in RANDOM_EVENTS:
        acc += e["weight"]
        if roll <= acc:
            mag = max(1.0, state["level"] * 0.15)
            e["apply"](state, mag)
            st.add_log(state, f"⚡ {e['msg']}", e["kind"] if e["kind"] == "good" else "danger")
            return {"id": e["id"], "msg": e["msg"], "kind": e["kind"]}
    return None


def tick(state: dict, now: int | None = None) -> dict:
    """Advance the simulation to `now`. Returns a summary of gains.
    Call this on every API request so progress is always up to date."""
    now = now or int(time.time())
    last = int(state.get("last_tick", now))
    elapsed = max(0, now - last)
    if elapsed <= 0:
        return {"elapsed": 0, "credits": 0.0, "data": 0.0}

    out = script_output(state)
    # heat slowly decays while time passes
    hours = elapsed / 3600.0
    state["heat"] = max(0.0, state.get("heat", 0.0) - HEAT_DECAY_PER_HOUR * hours)

    # Offline time (beyond the threshold) earns at a reduced rate so a long
    # absence doesn't dump a huge lump sum on the player.
    if elapsed > OFFLINE_THRESHOLD_SECONDS:
        effective = OFFLINE_THRESHOLD_SECONDS + (elapsed - OFFLINE_THRESHOLD_SECONDS) * OFFLINE_RATE
    else:
        effective = float(elapsed)
    credits = out["credits"] * effective
    data = out["data"] * effective
    state["credits"] += credits
    state["data"] += data
    state["total_earned"] = state.get("total_earned", 0.0) + credits
    state["last_tick"] = now

    # random idle event (accumulate across short online polls so events actually fire)
    event = None
    accum = int(state.get("event_accum", 0)) + elapsed
    if accum >= 30:
        event = roll_random_event(state, accum, random)
        state["event_accum"] = 0
    else:
        state["event_accum"] = accum

    return {"elapsed": elapsed, "credits": credits, "data": data, "event": event}


def offline_summary(state: dict) -> dict | None:
    """Compute offline earnings without applying them (for the welcome modal).
    tick() applies everything; this just reports what tick produced."""
    return None  # placeholder — tick() return value is used directly


def offline_cap_hours(state: dict) -> int:
    return BASE_OFFLINE_HOURS + int(st.skill_bonus(state, "offline_hours"))


def apply_offline_cap(state: dict, elapsed_seconds: int) -> int:
    """Clamp the elapsed time used for idle gains to the offline cap.
    Online ticks are short so this only matters after long absences."""
    cap = offline_cap_hours(state) * 3600
    return min(elapsed_seconds, cap)


# --- market actions ----------------------------------------------------------

def _unit_cost(state: dict, script_id: str, owned: int) -> int:
    """Cost of one unit when `owned` are already held."""
    s = SCRIPTS[script_id]
    cost_mult = max(0.5, 1.0 - st.skill_bonus(state, "cost_mult"))
    return int(s["base_cost"] * (s["cost_mult"] ** owned) * cost_mult)


def script_cost(state: dict, script_id: str) -> int:
    """Cost of the next unit of a script (exponential scaling)."""
    return _unit_cost(state, script_id, state.get("scripts", {}).get(script_id, 0))


def buy_script(state: dict, script_id: str, amount: int = 1) -> dict:
    if script_id not in SCRIPTS:
        return {"ok": False, "error": "Unknown script."}
    s = SCRIPTS[script_id]
    if s.get("store_only"):
        return {"ok": False, "error": "This script is only available through the store."}
    if state["level"] < s["unlock_level"]:
        return {"ok": False, "error": f"Requires level {s['unlock_level']}."}

    owned_now = state.get("scripts", {}).get(script_id, 0)

    if amount == -1:
        # "max": buy as many as affordable (cap 500 per transaction)
        amount, total = 0, 0
        while amount < 500:
            c = _unit_cost(state, script_id, owned_now + amount)
            if state["credits"] - total < c:
                break
            total += c
            amount += 1
        if amount == 0:
            return {"ok": False, "error": "Not enough credits."}
    else:
        amount = max(1, min(int(amount), 100))
        total = sum(_unit_cost(state, script_id, owned_now + i) for i in range(amount))

    if state["credits"] < total:
        return {"ok": False, "error": "Not enough credits."}
    state["credits"] -= total
    state["scripts"][script_id] = owned_now + amount
    st.add_log(state, f"Purchased {amount}x {s['name']} for {total} credits.", "market")
    return {"ok": True, "spent": total, "bought": amount, "owned": state["scripts"][script_id]}


def research_action(state: dict, action_id: str) -> dict:
    if action_id not in ALL_ACTIONS:
        return {"ok": False, "error": "Unknown action."}
    a = ALL_ACTIONS[action_id]
    if action_id in state.get("researched", []) or a.get("research_cost", 0) == 0:
        return {"ok": False, "error": "Already available."}
    if state["level"] < a["unlock_level"]:
        return {"ok": False, "error": f"Requires level {a['unlock_level']}."}
    cost = a["research_cost"]
    if state["data"] < cost:
        return {"ok": False, "error": "Not enough data."}
    state["data"] -= cost
    state.setdefault("researched", []).append(action_id)
    st.add_log(state, f"Researched {a['name']}.", "research")
    return {"ok": True, "spent": cost}


def is_action_unlocked(state: dict, action_id: str) -> bool:
    a = ALL_ACTIONS.get(action_id)
    if not a:
        return False
    if a.get("store_only"):
        return action_id in state.get("store_exploits", [])
    if state["level"] < a.get("unlock_level", 1):
        return False
    if a.get("research_cost", 0) == 0:
        return True
    return action_id in state.get("researched", [])


def upgrade_skill(state: dict, skill_id: str) -> dict:
    if skill_id not in SKILLS:
        return {"ok": False, "error": "Unknown skill."}
    sk = SKILLS[skill_id]
    rank = st.skill_rank(state, skill_id)
    if rank >= sk["max_rank"]:
        return {"ok": False, "error": "Already at max rank."}
    if state["level"] < sk["unlock_level"]:
        return {"ok": False, "error": f"Requires level {sk['unlock_level']}."}
    if state["skill_points"] < 1:
        return {"ok": False, "error": "No skill points available."}
    state["skill_points"] -= 1
    state.setdefault("skills", {})[skill_id] = rank + 1
    st.add_log(state, f"{sk['name']} raised to rank {rank + 1}.", "skill")
    return {"ok": True, "rank": rank + 1}


# --- heat --------------------------------------------------------------------

def add_heat(state: dict, amount: float):
    state["heat"] = min(HEAT_MAX, state.get("heat", 0.0) + amount)
    if state["heat"] >= HEAT_MAX:
        # Police raid: lose a chunk of credits, heat resets partially
        lost = state["credits"] * 0.25
        state["credits"] -= lost
        state["heat"] = 50.0
        state.setdefault("flags", {})["survived_raid"] = True
        st.add_log(state,
                   f"🚔 POLICE RAID! Your heat hit the maximum. "
                   f"You lost {int(lost)} credits bribing your way out.", "danger")


def lay_low(state: dict) -> dict:
    """Spend credits to reduce heat instantly."""
    heat = state.get("heat", 0.0)
    if heat <= 0:
        return {"ok": False, "error": "You are already invisible."}
    cost = int(50 * heat)
    if state["credits"] < cost:
        return {"ok": False, "error": f"Laying low costs {cost} credits."}
    state["credits"] -= cost
    state["heat"] = 0.0
    st.add_log(state, "You lay low and let your heat die down.", "info")
    return {"ok": True, "spent": cost}


# --- prestige ------------------------------------------------------------------

def prestige_gain(state: dict) -> float:
    """Multiplier gained by burning this identity now."""
    level = state["level"]
    if level < 10:
        return 0.0
    return round(0.25 * (level / 10.0) ** 1.5, 3)


def can_prestige(state: dict) -> bool:
    return state["level"] >= 10


def do_prestige(state: dict) -> dict:
    gain = prestige_gain(state)
    if gain <= 0:
        return {"ok": False, "error": "Reach level 10 to burn an identity."}
    keep_rep = state["rep"]
    keep_cleared = list(state.get("cleared", []))
    keep_researched = list(state.get("researched", []))
    keep_inventory = [dict(i) for i in state.get("inventory", [])]
    keep_title = state.get("active_title")
    keep_achievements = list(state.get("achievements", []))
    keep_hints = list(state.get("seen_hints", []))
    keep_flags = dict(state.get("flags", {}))
    keep_created = state.get("created_at", int(time.time()))
    mult = state.get("prestige_mult", 1.0) + gain
    prestiges = state.get("prestiges", 0) + 1
    total_earned = state.get("total_earned", 0.0)
    hacks_won = state.get("hacks_won", 0)
    hacks_lost = state.get("hacks_lost", 0)

    fresh = st.default_state()
    fresh["created_at"] = keep_created
    fresh["rep"] = keep_rep
    fresh["cleared"] = keep_cleared
    fresh["researched"] = keep_researched
    fresh["inventory"] = keep_inventory
    fresh["active_title"] = keep_title
    fresh["achievements"] = keep_achievements
    fresh["seen_hints"] = keep_hints
    fresh["flags"] = keep_flags
    fresh["prestige_mult"] = round(mult, 3)
    fresh["prestiges"] = prestiges
    fresh["total_earned"] = total_earned
    fresh["hacks_won"] = hacks_won
    fresh["hacks_lost"] = hacks_lost
    # small starter boost per prestige
    fresh["credits"] = 100.0 * prestiges
    st.add_log(fresh, f"Identity burned. Permanent multiplier is now x{mult:.2f}.", "prestige")
    return {"ok": True, "state": fresh, "gain": gain}
