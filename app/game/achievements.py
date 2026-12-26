"""
Dark Echo — achievements.
Milestones that reward players for hitting goals. Checked after every
meaningful action; unlocks grant one-time rewards and sometimes titles.
"""

from . import state as st

# condition(state) -> bool; reward applied once on unlock
ACHIEVEMENTS = {
    "first_blood": {
        "name": "First Blood",
        "desc": "Win your first hack.",
        "icon": "🩸",
        "condition": lambda s: s.get("hacks_won", 0) >= 1,
        "reward": {"credits": 50},
    },
    "script_kiddie": {
        "name": "Script Kiddie",
        "desc": "Win 5 hacks.",
        "icon": "📜",
        "condition": lambda s: s.get("hacks_won", 0) >= 5,
        "reward": {"data": 100},
    },
    "habitual": {
        "name": "Habitual Offender",
        "desc": "Win 25 hacks.",
        "icon": "🔁",
        "condition": lambda s: s.get("hacks_won", 0) >= 25,
        "reward": {"credits": 2000, "data": 500},
    },
    "level_10": {
        "name": "Double Digits",
        "desc": "Reach level 10.",
        "icon": "🔟",
        "condition": lambda s: s["level"] >= 10,
        "reward": {"skill_points": 1},
    },
    "level_25": {
        "name": "Silver Tongue",
        "desc": "Reach level 25.",
        "icon": "🥈",
        "condition": lambda s: s["level"] >= 25,
        "reward": {"skill_points": 2, "data": 5000},
    },
    "level_50": {
        "name": "Half Century",
        "desc": "Reach level 50.",
        "icon": "🥇",
        "condition": lambda s: s["level"] >= 50,
        "reward": {"skill_points": 3, "credits": 100000},
    },
    "ghost_run": {
        "name": "Clean Getaway",
        "desc": "Win a hack while staying under 20% trace.",
        "icon": "👻",
        "condition": lambda s: s.get("flags", {}).get("ghost_run", False),
        "reward": {"data": 250},
    },
    "first_prestige": {
        "name": "New Identity",
        "desc": "Burn your first identity (prestige).",
        "icon": "🔥",
        "condition": lambda s: s.get("prestiges", 0) >= 1,
        "reward": {"credits": 500},
    },
    "prestige_5": {
        "name": "Serial Burner",
        "desc": "Prestige 5 times.",
        "icon": "♻",
        "condition": lambda s: s.get("prestiges", 0) >= 5,
        "reward": {"skill_points": 2},
    },
    "rich": {
        "name": "High Roller",
        "desc": "Earn 10,000 credits in total.",
        "icon": "💰",
        "condition": lambda s: s.get("total_earned", 0) >= 10_000,
        "reward": {"data": 500},
    },
    "whale": {
        "name": "Whale",
        "desc": "Earn 1,000,000 credits in total.",
        "icon": "🐋",
        "condition": lambda s: s.get("total_earned", 0) >= 1_000_000,
        "reward": {"credits": 50000},
    },
    "collector": {
        "name": "Collector",
        "desc": "Find 10 loot items.",
        "icon": "🗃",
        "condition": lambda s: len(s.get("inventory", [])) >= 10,
        "reward": {"data": 1000},
    },
    "rare_find": {
        "name": "Rare Find",
        "desc": "Find a Rare or better item.",
        "icon": "💎",
        "condition": lambda s: any(
            i.get("rarity") in ("rare", "epic", "legendary")
            for i in s.get("inventory", [])),
        "reward": {"credits": 1000},
    },
    "legendary_find": {
        "name": "Mythic",
        "desc": "Find a Legendary item.",
        "icon": "🌟",
        "condition": lambda s: any(
            i.get("rarity") == "legendary" for i in s.get("inventory", [])),
        "reward": {"skill_points": 2, "credits": 25000},
    },
    "botnet": {
        "name": "Bot Herder",
        "desc": "Own 10 scripts at once.",
        "icon": "🤖",
        "condition": lambda s: sum(s.get("scripts", {}).values()) >= 10,
        "reward": {"credits": 500},
    },
    "black_vault": {
        "name": "Vault Cracker",
        "desc": "Breach The Black Vault.",
        "icon": "🏦",
        "condition": lambda s: "black1" in s.get("cleared", []),
        "reward": {"skill_points": 2, "data": 5000},
    },
    "heat_dodger": {
        "name": "Heat Dodger",
        "desc": "Survive a police raid (heat hit 100%).",
        "icon": "🚔",
        "condition": lambda s: s.get("flags", {}).get("survived_raid", False),
        "reward": {"credits": 300},
    },
}


def check_achievements(state: dict) -> list[dict]:
    """Check all achievements; unlock new ones, apply rewards.
    Returns a list of newly unlocked achievements (for notifications)."""
    unlocked = state.setdefault("achievements", [])
    newly = []
    for aid, a in ACHIEVEMENTS.items():
        if aid in unlocked:
            continue
        try:
            if a["condition"](state):
                unlocked.append(aid)
                reward = a.get("reward", {})
                if "credits" in reward:
                    state["credits"] += reward["credits"]
                    state["total_earned"] = state.get("total_earned", 0.0) + reward["credits"]
                if "data" in reward:
                    state["data"] += reward["data"]
                if "skill_points" in reward:
                    state["skill_points"] += reward["skill_points"]
                newly.append({
                    "id": aid, "name": a["name"], "desc": a["desc"],
                    "icon": a["icon"], "reward": reward,
                })
                st.add_log(state, f"🏆 Achievement: {a['name']}", "achievement")
        except Exception:
            continue
    return newly


def achievement_view(state: dict) -> list[dict]:
    unlocked = set(state.get("achievements", []))
    return [
        {
            "id": aid, "name": a["name"], "desc": a["desc"],
            "icon": a["icon"], "unlocked": aid in unlocked,
            "reward": a.get("reward", {}),
        }
        for aid, a in ACHIEVEMENTS.items()
    ]
