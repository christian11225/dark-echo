"""
Dark Echo — tactical hack engine.
Turn-based hacking: spend AP on exploits (damage the firewall, raise trace),
stealth (lower trace) and utility (scan / disconnect). Beat the firewall
before your trace hits 100% or the turn limit runs out.
"""

import random
import time
from .content import (ALL_ACTIONS, EXPLOITS, STEALTH, UTILITY,
                      get_target, available_targets)
from . import state as st
from . import engine
from . import loot as loot_mod
from . import achievements as ach_mod
from . import enemies as enemies_mod
from . import store as store_mod

TRACE_MAX = 100.0
BASE_AP = 3


def get_enemy(h: dict) -> dict:
    """Return the enemy for a hack session.
    Random enemies are stored inline in the session (they vanish on board
    refresh); fixed targets are looked up from content."""
    if h.get("enemy"):
        return h["enemy"]
    return get_target(h["target_id"]) or {}


def _shuffled_weaknesses(h: dict, enemy: dict) -> dict:
    """For 'shuffler' modifiers: swap weaknesses after shuffle_turn."""
    mod = enemies_mod.get_modifier(enemy)
    st_turn = mod.get("shuffle_turn")
    if st_turn and h["turn"] > st_turn:
        if not h.get("_shuffled"):
            h["_shuffled"] = True
            h["_orig_weaknesses"] = dict(enemy.get("weaknesses", {}))
            # pick a new random weakness set (standard exploits only)
            import random as _r
            ids = [e for e, a in EXPLOITS.items() if not a.get("store_only")]
            enemy["weaknesses"] = {eid: round(_r.uniform(1.6, 3.0), 1)
                                   for eid in _r.sample(ids, k=min(2, len(ids)))}
            h["weaknesses_revealed"] = False  # must re-scan!
            _hlog(h, "🎲 The target SHUFFLES its defences! Weaknesses changed — re-scan!", "warning")
    return enemy.get("weaknesses", {})


# --- session lifecycle --------------------------------------------------------

def start_hack(state: dict, target_id: str, enemy: dict | None = None) -> dict:
    if state.get("hack") and state["hack"].get("status") == "active":
        return {"ok": False, "error": "A hack is already in progress."}
    if enemy is not None:
        target = enemy
        target_id = enemy["id"]
    else:
        target = get_target(target_id)
    if not target:
        return {"ok": False, "error": "Unknown target."}
    # Random board enemies are single-use: once cracked they're greyed out and
    # the player must refresh the board for fresh targets. (Story targets can
    # be re-hacked for practice.)
    if target.get("is_random") and (
        target.get("id") in state.get("board_cleared", [])
        or target.get("id") in state.get("cleared", [])
    ):
        return {"ok": False, "error": "Target already cracked — refresh the board for new enemies."}
    if state["level"] < target.get("req_level", 1):
        return {"ok": False, "error": f"Requires level {target.get('req_level', 1)}."}
    if state["rep"] < target.get("req_rep", 0):
        return {"ok": False, "error": f"Requires {target.get('req_rep', 0)} reputation."}

    ap_max = (BASE_AP + int(st.skill_bonus(state, "ap_bonus"))
              + int(store_mod.crypto_bonus(state, "ap_bonus")))
    state["hack"] = {
        "target_id": target_id,
        "enemy": target if enemy is not None else None,   # store random enemies inline
        "firewall": float(target["firewall"]),
        "firewall_max": float(target["firewall"]),
        "trace": 0.0,
        "turn": 1,
        "turn_limit": target["turn_limit"],
        "ap": ap_max,
        "ap_max": ap_max,
        "cooldowns": {},
        "weaknesses_revealed": False,
        "details_revealed": False,
        "last_exploit": None,       # for counter_ice modifier
        # anti-mindless: adaptive resistance + combo tracking
        "attack_counts": {},        # aid -> times used on this target
        "combo": 0,                 # consecutive *different* actions
        "last_action": None,
        "log": [{"msg": f"Connecting to {target['name']}…", "kind": "info"},
                {"msg": f"Firewall detected: {target['firewall']} units.", "kind": "info"}],
        "status": "active",
        "started_at": int(time.time()),
    }
    mod = enemies_mod.get_modifier(target)
    if target.get("modifier", "none") != "none":
        _hlog(state["hack"], f"{mod['icon']} Modifier: {mod['name']} — {mod['desc']}", "warning")
    st.add_log(state, f"Started hacking {target['name']}.", "hack")
    return {"ok": True}


def get_hack_view(state: dict) -> dict | None:
    """Public view of the active hack session for the frontend."""
    h = state.get("hack")
    if not h:
        return None
    target = get_enemy(h)
    weaknesses = _shuffled_weaknesses(h, target)
    mod = enemies_mod.get_modifier(target)
    return {
        "target": {
            "id": target.get("id"),
            "name": target.get("name"),
            "desc": target.get("desc", ""),
            "tier": target.get("tier", 0),
            "tier_label": target.get("tier_label"),
            "modifier": target.get("modifier", "none"),
            "modifier_info": {"name": mod["name"], "icon": mod["icon"],
                              "desc": mod["desc"], "color": mod["color"]},
            "trace_rate": target.get("trace_rate", 0) if h["details_revealed"] else None,
            "loot": target.get("loot") if h["details_revealed"] else None,
        },
        "firewall": max(0.0, h["firewall"]),
        "firewall_max": h["firewall_max"],
        "trace": h["trace"],
        "turn": h["turn"],
        "turn_limit": h["turn_limit"],
        "ap": h["ap"],
        "ap_max": h["ap_max"],
        "combo": h.get("combo", 0),
        "cooldowns": h["cooldowns"],
        "weaknesses": weaknesses if h["weaknesses_revealed"] else None,
        "log": h["log"][-30:],
        "status": h["status"],
        "loss_reason": h.get("loss_reason"),
        "loot_earned": h.get("loot_earned"),
        "drop": h.get("drop"),
        "achievements_unlocked": h.get("achievements_unlocked", []),
        "actions": _available_actions(state),
    }


def _available_actions(state: dict) -> list[dict]:
    out = []
    h = state["hack"]
    for aid, a in ALL_ACTIONS.items():
        if not engine.is_action_unlocked(state, aid):
            continue
        cd = h["cooldowns"].get(aid, 0)
        ap_cost = a.get("ap", 1)
        disabled = cd > 0 or h["ap"] < ap_cost or h["status"] != "active"
        if h["status"] != "active":
            reason = "Hack ended"
        elif cd > 0:
            reason = f"Cooldown ({cd})"
        elif h["ap"] < ap_cost:
            reason = f"Needs {ap_cost} AP (you have {h['ap']}) — train Overclock in Black Hat"
        else:
            reason = ""
        out.append({
            "id": aid,
            "name": a["name"],
            "desc": a["desc"],
            "kind": a["kind"],
            "ap": ap_cost,
            "cooldown": cd,
            "damage": a.get("damage"),
            "trace": a.get("trace"),
            "trace_reduce": a.get("trace_reduce"),
            "disabled": disabled,
            "disabled_reason": reason,
        })
    return out


# --- actions -------------------------------------------------------------------

def _hlog(h: dict, msg: str, kind: str = "info"):
    h["log"].append({"msg": msg, "kind": kind})
    h["log"] = h["log"][-40:]


def perform_action(state: dict, action_id: str) -> dict:
    h = state.get("hack")
    if not h or h["status"] != "active":
        return {"ok": False, "error": "No active hack."}
    a = ALL_ACTIONS.get(action_id)
    if not a:
        return {"ok": False, "error": "Unknown action."}
    if not engine.is_action_unlocked(state, action_id):
        return {"ok": False, "error": "Action not unlocked."}
    if h["cooldowns"].get(action_id, 0) > 0:
        return {"ok": False, "error": "Action is on cooldown."}
    ap_cost = a.get("ap", 1)
    if h["ap"] < ap_cost:
        return {"ok": False, "error": "Not enough AP. End your turn."}

    target = get_enemy(h)
    h["ap"] -= ap_cost
    if a.get("cooldown", 0) > 0:
        h["cooldowns"][action_id] = a["cooldown"] + 1  # +1: ticks down at end of turn

    kind = a["kind"]
    if kind == "exploit":
        _do_exploit(state, h, target, action_id, a)
    elif kind == "stealth":
        _do_stealth(state, h, action_id, a)
    elif kind == "utility":
        _do_utility(state, h, action_id, a)

    _check_status(state, h, target)
    return {"ok": True, "view": get_hack_view(state)}


def _do_exploit(state: dict, h: dict, target: dict, aid: str, a: dict):
    mod = enemies_mod.get_modifier(target)
    weaknesses = _shuffled_weaknesses(h, target)
    mult = weaknesses.get(aid, 1.0)
    dmg_mult = ((1.0 + st.skill_bonus(state, "damage_mult")
                 + loot_mod.gear_bonus(state, "damage_mult")
                 + store_mod.crypto_bonus(state, "damage_mult"))
                * state.get("prestige_mult", 1.0))
    damage = a["damage"] * mult * dmg_mult

    # --- Adaptive firewall: repeating the same exploit lets the target adapt.
    # Each prior use of THIS action on THIS target builds resistance (-12% each,
    # floor at 40% damage). Encourages rotating your attacks instead of spamming.
    counts = h.setdefault("attack_counts", {})
    times_used = counts.get(aid, 0)
    resist_mult = max(0.40, 1.0 - 0.12 * times_used)
    if times_used > 0:
        damage *= resist_mult
        if resist_mult < 1.0:
            _hlog(h, f"🧱 The target has adapted to {a['name']} — damage x{resist_mult:.2f}", "warning")

    # --- Combo: alternating to a *different* exploit builds a damage bonus
    # (+8% per stack, max 5 = +40%). Repeating the same exploit resets it.
    # Stealth/utility actions are "neutral": they pause but don't break combo.
    last = h.get("last_action")
    if last is not None:
        if last != aid:
            h["combo"] = min(5, h.get("combo", 0) + 1)
        else:
            h["combo"] = 0
    combo_mult = 1.0 + 0.08 * h.get("combo", 0)
    if h.get("combo", 0) > 0:
        damage *= combo_mult
    counts[aid] = times_used + 1
    h["last_action"] = aid

    crit_chance = (st.skill_bonus(state, "crit_chance")
                   + loot_mod.gear_bonus(state, "crit_chance")
                   + (0.15 if h.get("details_revealed") else 0.0))  # Deep Scan buff
    crit = random.random() < crit_chance
    if crit:
        damage *= 2.0

    # Zero-day luck: small chance the exploit hits a raw memory flaw — triple
    # damage and no trace at all. Rolled BEFORE damage is applied.
    zero_day = random.random() < 0.06
    if zero_day:
        damage *= 3.0

    h["firewall"] -= damage

    # skill bonus lowers trace; gear bonus is signed (negative gear lowers, positive raises)
    trace_mult = max(0.2, 1.0 - st.skill_bonus(state, "trace_mult")
                     + loot_mod.gear_bonus(state, "trace_mult")
                     + store_mod.crypto_bonus(state, "trace_mult"))
    # honeypot: trace rises 2x as fast
    if "trace_mult" in mod:
        trace_mult *= mod["trace_mult"]
    trace_gain = a["trace"] * trace_mult
    if mult <= 0.5:
        trace_gain *= 1.5  # using a resisted exploit is extra noisy

    # counter_ice: repeating the same exploit back-to-back triggers a counter
    if mod.get("counter_trace") and h.get("last_exploit") == aid:
        trace_gain += mod["counter_trace"]
        _hlog(h, f"🔁 Counter-ICE! Repeating {a['name']} triggers a counter (+{mod['counter_trace']}% trace)", "danger")
    h["last_exploit"] = aid

    # mirror: reflect part of the attack back as extra trace
    if mod.get("reflect"):
        trace_gain += int(a["trace"] * mod["reflect"])
        _hlog(h, f"🪞 Mirror reflects part of the attack (+{int(a['trace'] * mod['reflect'])}% trace)", "warning")

    if zero_day:
        trace_gain = 0.0
        _hlog(h, f"⚡ ZERO-DAY! {a['name']} hits a raw memory flaw — triple damage, no trace!", "success")

    h["trace"] = min(TRACE_MAX, h["trace"] + trace_gain)

    weak_msg = f" (weakness! x{mult})" if mult > 1.0 else (f" (resisted x{mult})" if mult < 1.0 else "")
    crit_msg = " 💥 CRIT!" if crit else ""
    combo_msg = f" 🔥combo x{h['combo']}" if h.get("combo", 0) > 0 else ""
    _hlog(h, f"{a['name']} → {int(damage)} firewall damage{weak_msg}{crit_msg}{combo_msg} "
             f"(+{int(trace_gain)}% trace)", "exploit")


def _do_stealth(state: dict, h: dict, aid: str, a: dict):
    # neutral action: pauses combo without clearing last_action
    stealth_mult = 1.0 + st.skill_bonus(state, "stealth_mult")
    reduce = a["trace_reduce"] * stealth_mult
    before = h["trace"]
    h["trace"] = max(0.0, h["trace"] - reduce)
    _hlog(h, f"{a['name']} → trace -{int(before - h['trace'])}% "
             f"(now {int(h['trace'])}%)", "stealth")


def _do_utility(state: dict, h: dict, aid: str, a: dict):
    # neutral action: pauses combo without clearing last_action
    effect = a.get("effect")
    if effect == "reveal_weaknesses":
        h["weaknesses_revealed"] = True
        target = get_enemy(h)
        weak = _shuffled_weaknesses(h, target)
        vulns = [f"{ALL_ACTIONS[e]['name']} (x{m})" for e, m in weak.items() if e in ALL_ACTIONS and m > 1.0]
        resists = [f"{ALL_ACTIONS[e]['name']} (x{m})" for e, m in weak.items() if e in ALL_ACTIONS and m < 1.0]
        parts = [f"Weaknesses: {', '.join(vulns) or 'none'}"]
        if resists:
            parts.append(f"Resisted: {', '.join(resists)}")
        _hlog(h, f"Port scan complete. {' · '.join(parts)}.", "utility")
    elif effect == "reveal_details":
        h["details_revealed"] = True
        _hlog(h, "Deep scan complete. Target telemetry unlocked (+15% crit, -15% countermeasure trace).", "utility")
    elif effect == "disconnect":
        h["status"] = "disconnected"
        _hlog(h, "You disconnect before they trace you.", "warning")


def end_turn(state: dict) -> dict:
    h = state.get("hack")
    if not h or h["status"] != "active":
        return {"ok": False, "error": "No active hack."}
    target = get_enemy(h)
    mod = enemies_mod.get_modifier(target)

    # target fights back: passive trace growth (honeypot doubles it)
    trace_mult = max(0.2, 1.0 - st.skill_bonus(state, "trace_mult")
                     + loot_mod.gear_bonus(state, "trace_mult")
                     + store_mod.crypto_bonus(state, "trace_mult"))
    if h.get("details_revealed"):
        trace_mult *= 0.85  # Deep Scan: -15% countermeasure trace
    if "trace_mult" in mod:
        trace_mult *= mod["trace_mult"]
    # random variance so you can't perfectly predict when you'll be traced
    gain = target.get("trace_rate", 5) * trace_mult * random.uniform(0.75, 1.35)
    h["trace"] = min(TRACE_MAX, h["trace"] + gain)
    _hlog(h, f"— Turn {h['turn']} ends. Target countermeasures: +{int(gain)}% trace.", "turn")

    # Countermeasure surge: the target gets lucky and spikes your trace hard.
    if random.random() < 0.12:
        surge = random.uniform(12, 26)
        h["trace"] = min(TRACE_MAX, h["trace"] + surge)
        _hlog(h, f"🚨 COUNTERMEASURE SURGE! The target spikes your trace +{int(surge)}%!", "danger")

    # regenerator: firewall repairs itself
    if mod.get("regen_pct"):
        regen = h["firewall_max"] * mod["regen_pct"]
        h["firewall"] = min(h["firewall_max"], h["firewall"] + regen)
        _hlog(h, f"♻ Regenerator repairs {int(regen)} firewall!", "warning")
    elif random.random() < 0.07:
        # surprise firewall patch (not stacking with the regenerator modifier)
        patch = h["firewall_max"] * random.uniform(0.04, 0.09)
        h["firewall"] = min(h["firewall_max"], h["firewall"] + patch)
        _hlog(h, f"🛡 The target patches its firewall on the fly (+{int(patch)})!", "warning")

    h["turn"] += 1
    h["ap"] = h["ap_max"]
    # ap_drain: lose AP at the start of each turn after the first
    if mod.get("ap_drain") and h["turn"] > 1:
        h["ap"] = max(0, h["ap"] - mod["ap_drain"])
        _hlog(h, f"🩸 AP Drain: -{mod['ap_drain']} AP this turn.", "danger")
    # reset counter-ice memory each turn is NOT done — it tracks consecutive exploits
    for aid in list(h["cooldowns"]):
        h["cooldowns"][aid] -= 1
        if h["cooldowns"][aid] <= 0:
            del h["cooldowns"][aid]

    if h["turn"] > h["turn_limit"]:
        h["status"] = "lost"
        h["loss_reason"] = "The connection was terminated by the target."
        _hlog(h, "Connection terminated — out of turns!", "danger")

    _check_status(state, h, target)
    return {"ok": True, "view": get_hack_view(state)}


# --- resolution -----------------------------------------------------------------

def _check_status(state: dict, h: dict, target: dict):
    if h["status"] != "active":
        if h["status"] in ("won", "lost", "disconnected"):
            _resolve(state, h, target)
        return
    if h["firewall"] <= 0:
        h["status"] = "won"
        _hlog(h, "🔓 FIREWALL BREACHED! Access granted.", "success")
        _resolve(state, h, target)
    elif h["trace"] >= TRACE_MAX:
        h["status"] = "lost"
        h["loss_reason"] = "Your trace hit 100% — they found you."
        _hlog(h, "🚨 TRACE COMPLETE — you've been identified!", "danger")
        _resolve(state, h, target)


def _resolve(state: dict, h: dict, target: dict):
    """Apply rewards/penalties once when a hack ends. Idempotent via flag."""
    if h.get("resolved"):
        return
    h["resolved"] = True
    loot = target.get("loot", {"credits": 0, "data": 0, "xp": 0, "rep": 0})
    status = h["status"]

    if status == "won":
        mult = state.get("prestige_mult", 1.0)
        # Ghost bonus: low trace at completion
        ghost_bonus = 0.0
        if h["trace"] < 40:
            ghost_bonus = st.skill_bonus(state, "ghost_loot")
        # gear bonuses: flat loot mult + credit-specific mult + all_mult
        gear_loot = loot_mod.gear_bonus(state, "loot_mult")
        gear_credits = loot_mod.gear_bonus(state, "credits_mult_perm")
        gear_all = (loot_mod.gear_bonus(state, "all_mult")
                    + store_mod.crypto_bonus(state, "all_mult"))
        bonus = 1.0 + ghost_bonus + gear_loot + gear_all
        credit_bonus = bonus + gear_credits

        credits = int(loot["credits"] * mult * credit_bonus)
        data = int(loot["data"] * mult * (bonus + loot_mod.gear_bonus(state, "data_mult_perm")))
        xp = int(loot["xp"] * bonus)
        rep = loot["rep"]

        state["credits"] += credits
        state["data"] += data
        state["total_earned"] = state.get("total_earned", 0.0) + credits
        state["rep"] += rep
        state["hacks_won"] = state.get("hacks_won", 0) + 1
        if target.get("is_random"):
            if target.get("id") not in state.setdefault("board_cleared", []):
                state["board_cleared"].append(target.get("id"))
        elif target.get("id") not in state.setdefault("cleared", []):
            state["cleared"].append(target.get("id"))
        levels = st.grant_xp(state, xp)
        engine.add_heat(state, 4 + target.get("tier", 0) * 3)

        # ghost-run flag for achievement
        if h["trace"] < 20:
            state.setdefault("flags", {})["ghost_run"] = True

        h["loot_earned"] = {"credits": credits, "data": data, "xp": xp, "rep": rep}
        ghost_msg = f" Ghost bonus +{int(ghost_bonus * 100)}%!" if ghost_bonus else ""
        _hlog(h, f"Loot: +{credits} credits, +{data} data, +{xp} XP, +{rep} rep.{ghost_msg}", "success")
        st.add_log(state, f"Hacked {target.get('name')}: +{credits} credits, +{rep} rep.", "success")
        if levels:
            _hlog(h, f"Level up! Now level {state['level']}.", "level")

        # --- rarity drop roll ---
        tier = target.get("tier", 0)
        luck = (st.skill_bonus(state, "luck") + loot_mod.gear_bonus(state, "luck")
                + store_mod.crypto_bonus(state, "luck"))
        drop = loot_mod.roll_item(tier, luck, random,
                                  exclude_titles=set(loot_mod.owned_titles(state)),
                                  player_level=state.get("level", 1))
        if drop:
            if drop["kind"] == "cache":
                gained = loot_mod.apply_cache_item(state, drop, loot)
                drop["cache_gained"] = gained
                gain_msg = ", ".join(f"+{v} {k}" for k, v in gained.items())
                _hlog(h, f"📦 {drop['rarity'].upper()} drop: {drop['icon']} {drop['name']}! ({gain_msg})",
                      f"rarity-{drop['rarity']}")
            else:
                state.setdefault("inventory", []).append(drop)
                _hlog(h, f"📦 {drop['rarity'].upper()} drop: {drop['icon']} {drop['name']}! "
                         f"{drop['desc']}", f"rarity-{drop['rarity']}")
            st.add_log(state, f"{drop['rarity'].capitalize()} drop: {drop['name']}!",
                       f"rarity-{drop['rarity']}")
            h["drop"] = drop

        # --- achievements ---
        for a in ach_mod.check_achievements(state):
            _hlog(h, f"🏆 Achievement unlocked: {a['name']}", "achievement")
            h.setdefault("achievements_unlocked", []).append(a)

    elif status == "lost":
        penalty = state["credits"] * 0.10
        state["credits"] -= penalty
        state["hacks_lost"] = state.get("hacks_lost", 0) + 1
        engine.add_heat(state, 18)
        consolation_xp = int(loot.get("xp", 50) * 0.15)
        st.grant_xp(state, consolation_xp)
        h["loot_earned"] = {"credits": -int(penalty), "xp": consolation_xp}
        _hlog(h, f"Caught! You lost {int(penalty)} credits in damages. Heat +18.", "danger")
        st.add_log(state, f"Caught hacking {target.get('name')}. Lost {int(penalty)} credits.", "danger")

    elif status == "disconnected":
        # partial loot proportional to firewall damage dealt
        progress = 1.0 - max(0.0, h["firewall"]) / max(1.0, h["firewall_max"])
        fraction = 0.5 * progress
        credits = int(loot.get("credits", 0) * fraction)
        data = int(loot.get("data", 0) * fraction)
        state["credits"] += credits
        state["data"] += data
        h["loot_earned"] = {"credits": credits, "data": data}
        _hlog(h, f"Disconnected with partial loot: +{credits} credits, +{data} data.", "warning")
        engine.add_heat(state, 3)


def abandon_hack(state: dict):
    """Clear a finished hack session so a new one can be started."""
    state["hack"] = None
