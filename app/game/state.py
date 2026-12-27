"""
Dark Echo — player game state.
A single dict per player, stored as JSON in SQLite. This module defines the
default state, migrations and helper accessors.
"""

import time
from .content import SKILLS, xp_for_level

STATE_VERSION = 1


def default_state() -> dict:
    return {
        "version": STATE_VERSION,
        "created_at": int(time.time()),
        "last_tick": int(time.time()),
        "event_accum": 0,        # accumulates elapsed time for random events
        # --- resources ---
        "credits": 0.0,
        "data": 0.0,
        "crypto": 0,             # premium currency from the Port Override grid
        "crypto_upgrades": {},   # crypto item_id -> stacks owned (permanent bonuses)
        "xp": 0,
        "level": 1,
        "rep": 0,
        "heat": 0.0,
        # --- progression ---
        "skill_points": 0,
        "skills": {},            # skill_id -> rank
        "researched": [],        # action ids unlocked via research
        "cleared": [],           # target ids defeated
        "prestiges": 0,
        "prestige_mult": 1.0,    # permanent multiplier from burning identities
        "total_earned": 0.0,     # lifetime credits (for stats)
        "hacks_won": 0,
        "hacks_lost": 0,
        # --- idle scripts: script_id -> count owned ---
        "scripts": {},
        # --- loot & collection ---
        "inventory": [],         # dropped items (see loot.py)
        "active_title": None,    # cosmetic title shown next to username
        "achievements": [],      # unlocked achievement ids
        # --- onboarding / hints ---
        "seen_hints": [],        # hint ids already shown
        "flags": {},             # one-shot event flags (ghost_run, survived_raid, …)
        # --- random enemy board ---
        "target_board": [],      # current list of random enemies
        "board_updated": 0,      # timestamp of last board generation
        # --- defence ---
        "last_raid": None,       # info about the most recent offline raid
        # --- store purchases ---
        "store_scripts": [],     # store-exclusive script ids owned
        "store_exploits": [],    # store-exclusive exploit ids owned
        # --- codebreaker bank heist ---
        "cb_active": None,       # active heist puzzle state
        "cb_window": {},         # {window, count} for the hourly heist limit
        # --- active hack session (or None) ---
        "hack": None,
        # --- stats / log ---
        "log": [],               # recent events, newest first (capped)
    }


def migrate(state: dict) -> dict:
    """Bring an old state dict up to the current version."""
    base = default_state()
    for key, val in base.items():
        state.setdefault(key, val)
    state["version"] = STATE_VERSION
    # cap log
    state["log"] = state.get("log", [])[:50]
    return state


# --- helpers ---------------------------------------------------------------

def skill_rank(state: dict, skill_id: str) -> int:
    return int(state.get("skills", {}).get(skill_id, 0))


def skill_bonus(state: dict, effect: str) -> float:
    """Sum per_rank * rank over all skills providing `effect`."""
    total = 0.0
    for sid, rank in state.get("skills", {}).items():
        sk = SKILLS.get(sid)
        if sk and sk["effect"] == effect and rank > 0:
            total += sk["per_rank"] * rank
    return total


def add_log(state: dict, message: str, kind: str = "info"):
    state.setdefault("log", []).insert(0, {
        "t": int(time.time()), "msg": message, "kind": kind,
    })
    state["log"] = state["log"][:50]


def xp_progress(state: dict) -> tuple[int, int]:
    """Return (xp_into_level, xp_needed) for the current level."""
    need = xp_for_level(state["level"])
    return state["xp"], need


def grant_xp(state: dict, amount: int) -> int:
    """Add XP, handle (multiple) level-ups. Returns levels gained."""
    mult = 1.0 + skill_bonus(state, "xp_mult")
    state["xp"] += int(amount * mult)
    gained = 0
    while state["xp"] >= xp_for_level(state["level"]):
        state["xp"] -= xp_for_level(state["level"])
        state["level"] += 1
        state["skill_points"] += 1
        gained += 1
        add_log(state, f"Level up! You are now level {state['level']}. +1 skill point.", "level")
    return gained
