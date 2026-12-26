"""
Dark Echo — Codebreaker bank heist.
A deduction puzzle: crack the bank's vault code. After each guess you get
hints — how many digits are correct AND in the right position (exact), and
how many are correct but misplaced (partial). Limited attempts, scaled
difficulty, max 3 heists per hour, and better loot than normal hacking.
"""

import random
import time
from . import state as st

MAX_PER_HOUR = 3
BASE_ATTEMPTS = 9

# difficulty tiers: (digits, symbols, label, loot_mult)
TIERS = [
    {"digits": 3, "symbols": 6, "label": "Vault 101", "loot_mult": 1.0, "min_level": 1},
    {"digits": 4, "symbols": 8, "label": "Vault 202", "loot_mult": 2.2, "min_level": 5},
    {"digits": 4, "symbols": 10, "label": "Vault 303", "loot_mult": 4.0, "min_level": 10},
    {"digits": 5, "symbols": 10, "label": "Vault 404", "loot_mult": 7.0, "min_level": 16},
    {"digits": 6, "symbols": 12, "label": "Vault 505", "loot_mult": 12.0, "min_level": 24},
]
SYMBOLS = ["0", "1", "2", "3", "4", "5", "6", "7", "8", "9", "A", "B"]


def attempts_remaining_today(state: dict) -> int:
    """Heists remaining in the current hour window."""
    now = int(time.time())
    window = now // 3600
    used = state.get("cb_window", {})
    if used.get("window") != window:
        return MAX_PER_HOUR
    return max(0, MAX_PER_HOUR - used.get("count", 0))


def _register_attempt(state: dict):
    now = int(time.time())
    window = now // 3600
    used = state.setdefault("cb_window", {})
    if used.get("window") != window:
        used["window"] = window
        used["count"] = 0
    used["count"] = used.get("count", 0) + 1


def best_tier_for_level(level: int) -> int:
    best = 0
    for i, t in enumerate(TIERS):
        if level >= t["min_level"]:
            best = i
    return best


def start_heist(state: dict, tier_index: int | None = None, rng: random.Random | None = None) -> dict:
    """Start a new codebreaker heist. Returns the puzzle view or an error."""
    rng = rng or random
    remaining = attempts_remaining_today(state)
    if remaining <= 0:
        return {"ok": False, "error": f"No heists left this hour ({MAX_PER_HOUR}/hour). Come back later."}
    if state.get("cb_active"):
        return {"ok": False, "error": "A heist is already in progress."}

    max_tier = best_tier_for_level(state["level"])
    if tier_index is None:
        tier_index = max_tier
    tier_index = max(0, min(tier_index, max_tier))
    tier = TIERS[tier_index]

    code = [rng.choice(SYMBOLS[:tier["symbols"]]) for _ in range(tier["digits"])]
    state["cb_active"] = {
        "code": code,
        "digits": tier["digits"],
        "symbols": tier["symbols"],
        "tier": tier_index,
        "tier_label": tier["label"],
        "loot_mult": tier["loot_mult"],
        "attempts_max": BASE_ATTEMPTS,
        "attempts_used": 0,
        "history": [],       # [{guess, exact, partial}]
        "status": "active",
        "started_at": int(time.time()),
    }
    _register_attempt(state)
    st.add_log(state, f"🏦 Bank heist started: {tier['label']} ({tier['digits']} digits).", "info")
    return {"ok": True, "view": get_view(state)}


def _score(code: list, guess: list) -> tuple[int, int]:
    """Return (exact, partial): exact = right digit right place; partial = right digit wrong place."""
    exact = sum(1 for a, b in zip(code, guess) if a == b)
    # count partial via multiset difference
    from collections import Counter
    code_c = Counter(code)
    guess_c = Counter(guess)
    total_correct = sum((code_c & guess_c).values())
    partial = total_correct - exact
    return exact, partial


def make_guess(state: dict, guess: list) -> dict:
    cb = state.get("cb_active")
    if not cb or cb["status"] != "active":
        return {"ok": False, "error": "No active heist."}
    if len(guess) != cb["digits"]:
        return {"ok": False, "error": f"Code must be {cb['digits']} digits."}
    allowed = set(SYMBOLS[:cb["symbols"]])
    if any(g not in allowed for g in guess):
        return {"ok": False, "error": "Invalid symbol in guess."}
    if cb["attempts_used"] >= cb["attempts_max"]:
        return {"ok": False, "error": "No attempts left."}

    exact, partial = _score(cb["code"], guess)
    cb["attempts_used"] += 1
    cb["history"].append({"guess": list(guess), "exact": exact, "partial": partial})

    won = exact == cb["digits"]
    out_of_attempts = cb["attempts_used"] >= cb["attempts_max"]
    if won:
        cb["status"] = "won"
        reward = compute_reward(state, cb, won=True)
        _apply_reward(state, reward)
        cb["reward"] = reward
        st.add_log(state, f"🔓 Vault cracked! +{reward['credits']} credits, +{reward['data']} data.", "success")
    elif out_of_attempts:
        cb["status"] = "lost"
        cb["reward"] = None
        st.add_log(state, "🔒 The vault locked down. Heist failed.", "danger")

    return {"ok": True, "view": get_view(state), "last": {"guess": guess, "exact": exact, "partial": partial}}


def compute_reward(state: dict, cb: dict, won: bool) -> dict:
    """Reward scales with tier, level, and remaining attempts (faster = more)."""
    if not won:
        return {"credits": 0, "data": 0, "xp": 0}
    tier_mult = cb["loot_mult"]
    level_mult = 1.0 + state["level"] * 0.12
    attempts_left = cb["attempts_max"] - cb["attempts_used"]
    speed_bonus = 1.0 + attempts_left * 0.08
    prestige = state.get("prestige_mult", 1.0)
    credits = int(300 * tier_mult * level_mult * speed_bonus * prestige)
    data = int(120 * tier_mult * level_mult * speed_bonus * prestige)
    xp = int(80 * tier_mult * level_mult)
    return {"credits": credits, "data": data, "xp": xp}


def _apply_reward(state: dict, reward: dict):
    state["credits"] += reward["credits"]
    state["data"] += reward["data"]
    state["total_earned"] = state.get("total_earned", 0.0) + reward["credits"]
    st.grant_xp(state, reward["xp"])


def get_view(state: dict) -> dict | None:
    cb = state.get("cb_active")
    base = {
        "attempts_remaining_hour": attempts_remaining_today(state),
        "max_per_hour": MAX_PER_HOUR,
        "tiers": TIERS,
        "best_tier": best_tier_for_level(state["level"]),
        "symbols": SYMBOLS,
    }
    if not cb:
        return {**base, "active": None}
    # don't leak the code until the heist is over
    view = {k: v for k, v in cb.items() if k != "code"}
    if cb["status"] != "active":
        view["code"] = cb["code"]  # reveal on completion
    return {**base, "active": view}


def abandon_heist(state: dict):
    state["cb_active"] = None
