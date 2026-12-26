"""
Dark Echo — defence system.
While you're offline, other hackers may target YOU. A successful raid steals
credits. Your Firewall skill and Antivirus gear reduce the chance and the
damage. After a raid you can attempt a "trace-back" to recover part of it.
"""

import random
import time
from . import state as st
from . import loot as loot_mod

# --- tuning -------------------------------------------------------------------
BASE_RAID_CHANCE_PER_HOUR = 0.18     # 18% per offline hour at zero defence
MAX_RAID_CHANCE = 0.65
RAID_STEAL_MIN = 0.08                # steal at least 8% of credits
RAID_STEAL_MAX = 0.22                # up to 22%
TRACEBACK_RECOVER = 0.60             # recover up to 60% of what was stolen


def firewall_level(state: dict) -> int:
    """Effective firewall strength from the Sentinel skill + firewall gear."""
    return int(st.skill_bonus(state, "firewall") + loot_mod.gear_bonus(state, "firewall"))


def antivirus_level(state: dict) -> int:
    """Antivirus strength from the Sentinel skill + antivirus gear."""
    return int(st.skill_bonus(state, "antivirus") + loot_mod.gear_bonus(state, "antivirus"))


def raid_chance(state: dict, offline_seconds: int) -> float:
    """Probability of at least one raid during this offline period."""
    hours = offline_seconds / 3600.0
    if hours < 0.25:
        return 0.0
    fw = firewall_level(state)
    av = antivirus_level(state)
    # each firewall point reduces chance multiplicatively; antivirus adds flat reduction
    reduction = (0.92 ** fw) * (1.0 - min(0.5, av * 0.08))
    chance = BASE_RAID_CHANCE_PER_HOUR * hours * reduction
    return min(MAX_RAID_CHANCE, max(0.0, chance))


def roll_offline_raid(state: dict, offline_seconds: int, rng: random.Random) -> dict | None:
    """Roll for a raid during offline time. Returns raid info or None."""
    chance = raid_chance(state, offline_seconds)
    if chance <= 0 or rng.random() > chance:
        return None
    credits = state.get("credits", 0.0)
    if credits < 50:
        return None  # nothing worth stealing early on
    av = antivirus_level(state)
    # antivirus reduces the stolen fraction
    steal_frac = rng.uniform(RAID_STEAL_MIN, RAID_STEAL_MAX) * (1.0 - min(0.6, av * 0.1))
    stolen = int(credits * steal_frac)
    stolen = max(1, stolen)
    state["credits"] = max(0.0, credits - stolen)
    raid = {
        "stolen": stolen,
        "at": int(time.time()),
        "offline_hours": round(offline_seconds / 3600.0, 1),
        "traced_back": False,
        "recovered": 0,
    }
    state["last_raid"] = raid
    st.add_log(state, f"🚨 You were hacked while offline! −{stolen} credits stolen.", "danger")
    return raid


def traceback_chance(state: dict) -> float:
    """Chance a trace-back succeeds, based on firewall skill."""
    fw = firewall_level(state)
    return min(0.9, 0.35 + fw * 0.07)


def do_traceback(state: dict, rng: random.Random) -> dict:
    """Attempt to recover part of the last raid's stolen credits."""
    raid = state.get("last_raid")
    if not raid or raid.get("traced_back"):
        return {"ok": False, "error": "No untraced raid to trace back."}
    chance = traceback_chance(state)
    raid["traced_back"] = True
    if rng.random() < chance:
        recovered = int(raid["stolen"] * TRACEBACK_RECOVER * rng.uniform(0.6, 1.0))
        state["credits"] += recovered
        raid["recovered"] = recovered
        st.add_log(state, f"🎯 Trace-back successful! Recovered {recovered} credits.", "success")
        return {"ok": True, "success": True, "recovered": recovered}
    st.add_log(state, "❌ Trace-back failed — the attacker covered their tracks.", "danger")
    return {"ok": True, "success": False, "recovered": 0}


def consume_raid_notice(state: dict) -> dict | None:
    """Return and clear the pending raid notice (shown once on login)."""
    raid = state.get("last_raid")
    if raid and not raid.get("notified"):
        raid["notified"] = True
        return raid
    return None
