#!/usr/bin/env python3
"""Dark Echo — game logic smoke test (no FastAPI needed)."""
import sys, time, random
sys.path.insert(0, ".")

from app.game import state as st
from app.game import engine, hack
from app.game.content import (SCRIPTS, SKILLS, ALL_ACTIONS, TARGETS,
                              available_targets, xp_for_level, get_target)

random.seed(42)
passed = failed = 0

def check(name, cond):
    global passed, failed
    if cond:
        passed += 1
        print(f"  ✓ {name}")
    else:
        failed += 1
        print(f"  ✗ FAIL: {name}")

print("== state ==")
s = st.default_state()
check("default level 1", s["level"] == 1)
check("default credits 0", s["credits"] == 0)
check("xp curve grows", xp_for_level(2) > xp_for_level(1))
check("xp curve infinite", xp_for_level(100) > xp_for_level(50))

print("== idle scripts ==")
s["credits"] = 1000
r = engine.buy_script(s, "harvester", 1)
check("buy harvester ok", r["ok"])
check("credits deducted", s["credits"] < 1000)
check("script owned", s["scripts"].get("harvester") == 1)
cost1 = engine.script_cost(s, "harvester")
r = engine.buy_script(s, "harvester", 1)
cost2 = engine.script_cost(s, "harvester")
check("cost scales up", cost2 > cost1)
out = engine.script_output(s)
check("output positive", out["credits"] > 0)

print("== tick / offline ==")
s["last_tick"] = int(time.time()) - 3600  # 1 hour ago
gains = engine.tick(s)
check("tick elapsed ~3600", 3590 <= gains["elapsed"] <= 3610)
check("tick earned credits", gains["credits"] > 0)
check("offline cap default 5h", engine.offline_cap_hours(s) == 5)
check("offline rate is 60%", engine.OFFLINE_RATE == 0.6)

print("== targets ==")
targets = available_targets(1, 0, [])
check("tutorial target available at lvl1", any(t["id"] == "tut1" for t in targets))
check("corp target locked at lvl1", not any(t["id"] == "corp1" for t in targets))
targets_high = available_targets(30, 200, ["tut1","tut2","corp1","corp2","gov1","gov2","black1"])
check("endgame target generated", any(t["id"].startswith("end") for t in targets_high))

print("== hack flow: win ==")
s2 = st.default_state()
s2["credits"] = 500
engine.buy_script(s2, "harvester", 3)
r = hack.start_hack(s2, "tut1")
check("start hack ok", r["ok"])
check("hack active", s2["hack"]["status"] == "active")
view = hack.get_hack_view(s2)
check("view has actions", len(view["actions"]) > 0)
check("ap starts full", view["ap"] == view["ap_max"])

# port scan reveals weaknesses
r = hack.perform_action(s2, "portscan")
check("portscan ok", r["ok"])
check("weaknesses revealed", s2["hack"]["weaknesses_revealed"])

# spam sqli (tut1 weakness x2) until win or AP out
turns = 0
while s2["hack"]["status"] == "active" and turns < 20:
    turns += 1
    acted = False
    for aid in ["sqli", "brute", "proxy"]:
        if s2["hack"]["status"] != "active":
            break
        v = hack.get_hack_view(s2)
        act = next((a for a in v["actions"] if a["id"] == aid), None)
        if act and not act["disabled"]:
            hack.perform_action(s2, aid)
            acted = True
    if s2["hack"]["status"] == "active":
        hack.end_turn(s2)
check("hack resolved", s2["hack"]["status"] in ("won", "lost", "disconnected"))
print(f"    → tut1 result: {s2['hack']['status']} after {turns} turns, "
      f"trace={s2['hack']['trace']:.0f}%")
check("won gives rewards or lost gives penalty",
      s2["hack"]["status"] != "won" or s2["hacks_won"] == 1)

print("== hack flow: disconnect ==")
s3 = st.default_state()
hack.start_hack(s3, "tut1")
hack.perform_action(s3, "sqli")
r = hack.perform_action(s3, "disconnect")
check("disconnect ok", r["ok"])
check("status disconnected", s3["hack"]["status"] == "disconnected")

print("== hack flow: trace loss ==")
s4 = st.default_state()
hack.start_hack(s4, "gov1") if False else None
# use tut1 but spam loud exploits with no stealth
s4["level"] = 5
s4["researched"] = ["brute"]
hack.start_hack(s4, "tut1")
turns = 0
while s4["hack"]["status"] == "active" and turns < 30:
    turns += 1
    v = hack.get_hack_view(s4)
    act = next((a for a in v["actions"] if a["id"] == "brute" and not a["disabled"]), None)
    if act:
        hack.perform_action(s4, "brute")
    if s4["hack"]["status"] == "active":
        hack.end_turn(s4)
print(f"    → loud run result: {s4['hack']['status']} trace={s4['hack']['trace']:.0f}%")
check("loud run ends", s4["hack"]["status"] != "active")

print("== levels & skills ==")
s5 = st.default_state()
before = s5["level"]
st.grant_xp(s5, xp_for_level(1) + 10)
check("leveled up", s5["level"] == before + 1)
check("got skill point", s5["skill_points"] >= 1)
r = engine.upgrade_skill(s5, "bh_damage")
check("skill upgrade ok", r["ok"])
check("skill rank 1", st.skill_rank(s5, "bh_damage") == 1)
check("damage bonus applied", st.skill_bonus(s5, "damage_mult") > 0)

print("== research ==")
s6 = st.default_state()
s6["level"] = 5
s6["data"] = 10000
check("brute locked initially", not engine.is_action_unlocked(s6, "brute"))
r = engine.research_action(s6, "brute")
check("research ok", r["ok"])
check("brute unlocked", engine.is_action_unlocked(s6, "brute"))

print("== heat ==")
s7 = st.default_state()
s7["credits"] = 10000
engine.add_heat(s7, 50)
check("heat added", s7["heat"] == 50)
engine.add_heat(s7, 60)  # hits 100 -> raid
check("raid triggers at 100", s7["heat"] == 50.0)
check("raid costs credits", s7["credits"] < 10000)
s7["heat"] = 40
r = engine.lay_low(s7)
check("lay low ok", r["ok"] and s7["heat"] == 0)

print("== prestige ==")
s8 = st.default_state()
check("cannot prestige at lvl1", not engine.can_prestige(s8))
s8["level"] = 20
s8["rep"] = 50
s8["credits"] = 99999
s8["scripts"] = {"harvester": 10}
gain = engine.prestige_gain(s8)
check("prestige gain positive", gain > 0)
r = engine.do_prestige(s8)
check("prestige ok", r["ok"])
ns = r["state"]
check("level reset", ns["level"] == 1)
check("credits reset", ns["credits"] < 99999)
check("scripts reset", ns["scripts"] == {})
check("rep kept", ns["rep"] == 50)
check("multiplier increased", ns["prestige_mult"] > 1.0)
check("prestige count", ns["prestiges"] == 1)

print("== endgame scaling ==")
t0 = get_target("end0")
t5 = get_target("end5")
check("endgame targets generate", t0 is not None and t5 is not None)
check("endgame scales up", t5["firewall"] > t0["firewall"])
check("endgame loot scales", t5["loot"]["credits"] > t0["loot"]["credits"])

print(f"\n{'='*40}\nPASSED: {passed}  FAILED: {failed}")
sys.exit(1 if failed else 0)
