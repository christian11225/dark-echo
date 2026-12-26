#!/usr/bin/env python3
"""Dark Echo — loot / achievements / events tests."""
import sys, random
sys.path.insert(0, ".")
from app.game import state as st
from app.game import engine, hack, loot as L, achievements as A

random.seed(7)
passed = failed = 0
def check(name, cond):
    global passed, failed
    if cond: passed += 1; print(f"  ✓ {name}")
    else: failed += 1; print(f"  ✗ FAIL: {name}")

print("== rarity rolls ==")
rng = random.Random(1)
counts = {r: 0 for r in L.RARITY_ORDER}
none_count = 0
for _ in range(3000):
    r = L.roll_rarity(2, 0, rng)
    if r is None: none_count += 1
    else: counts[r] += 1
total_drops = sum(counts.values())
check("drops happen", total_drops > 0)
check("common most frequent", counts["common"] >= counts["uncommon"] >= counts["rare"])
check("legendary rarest", counts["legendary"] <= counts["epic"] <= counts["rare"])
check("legendary exists but rare", 0 < counts["legendary"] < total_drops * 0.05)
print(f"    distribution over {total_drops} drops: {counts}, none={none_count}")

print("== higher tier = better odds ==")
low = sum(1 for _ in range(2000) if L.roll_rarity(0, 0, rng) in ("epic","legendary"))
high = sum(1 for _ in range(2000) if L.roll_rarity(4, 0, rng) in ("epic","legendary"))
check("high tier yields more epic+", high > low)

print("== item roll respects tier ==")
for _ in range(50):
    it = L.roll_item(0, 0, rng)
    if it:
        check_min = L.ITEM_MIN_TIER[it["id"]]
        assert check_min <= 0, f"{it['id']} dropped at tier 0 but needs {check_min}"
check("tier-0 drops only tier-0 items", True)

print("== cache item applies ==")
s = st.default_state()
s["credits"] = 0
item = {"effect": {"credits_mult": 0.5}, "kind": "cache"}
gained = L.apply_cache_item(s, item, {"credits": 200, "data": 100})
check("cache credits applied", gained.get("credits") == 100 and s["credits"] == 100)

print("== gear equip ==")
s2 = st.default_state()
gear = {"uid": "a1", "id": "lucky_socks", "name": "Lucky Socks", "rarity": "uncommon",
        "kind": "gear", "icon": "x", "desc": "", "effect": {"loot_mult": 0.03}, "equipped": False}
s2["inventory"] = [gear]
r = L.equip_item(s2, "a1")
check("equip ok", r["ok"] and r["equipped"])
check("gear bonus active", L.gear_bonus(s2, "loot_mult") == 0.03)
r = L.equip_item(s2, "a1")
check("unequip ok", r["ok"] and not r["equipped"])
check("gear bonus gone", L.gear_bonus(s2, "loot_mult") == 0.0)

print("== max equipped & unique gear ==")
s3 = st.default_state()
s3["inventory"] = [
    {"uid": f"g{i}", "id": f"gear_{i}", "name": f"G{i}", "rarity": "uncommon",
     "kind": "gear", "icon": "x", "desc": "", "effect": {}, "equipped": False}
    for i in range(5)
]
s3["inventory"].append(
    {"uid": "dup0", "id": "gear_0", "name": "G0", "rarity": "uncommon",
     "kind": "gear", "icon": "x", "desc": "", "effect": {}, "equipped": False}
)
for i in range(3):
    r = L.equip_item(s3, f"g{i}")
    check(f"equip g{i} ok", r["ok"])
r_dup = L.equip_item(s3, "dup0")
check("duplicate gear id blocked", not r_dup["ok"])
r = L.equip_item(s3, "g3")
check("4th equip blocked", not r["ok"])
check("3 equipped", sum(1 for i in s3["inventory"] if i.get("equipped")) == 3)

print("== salvage gear ==")
r_sal_eq = L.salvage_item(s3, "g0")
check("cannot salvage equipped", not r_sal_eq["ok"])
c_before, d_before = s3["credits"], s3["data"]
r_sal = L.salvage_item(s3, "g3")
check("salvage unequipped ok", r_sal["ok"] and s3["credits"] > c_before and s3["data"] > d_before)
check("salvaged item removed", all(i["uid"] != "g3" for i in s3["inventory"]))

print("== trace_mult gear sign ==")
s_tr = st.default_state()
s_tr["inventory"] = [
    {"uid": "pc", "id": "phantom_cloak", "name": "Phantom Cloak", "rarity": "epic",
     "kind": "gear", "icon": "x", "desc": "", "effect": {"trace_mult": -0.15}, "equipped": True}
]
hack.start_hack(s_tr, "tut1")
hack.perform_action(s_tr, "sqli")  # base trace 12 -> with -15% should be 10.2, NOT 13.8
check("phantom cloak lowers trace", s_tr["hack"]["trace"] < 12.0)

print("== prestige preserves loot & achievements ==")
s_pr = st.default_state()
s_pr["level"] = 12
s_pr["inventory"] = [{"uid": "ec", "id": "echo_core", "name": "The Echo Core", "rarity": "legendary",
                      "kind": "gear", "icon": "x", "desc": "", "effect": {"all_mult": 0.5}, "equipped": True}]
s_pr["active_title"] = "Ghost"
s_pr["achievements"] = ["first_blood"]
s_pr["seen_hints"] = ["hack"]
res_pr = engine.do_prestige(s_pr)
check("prestige ok", res_pr["ok"])
ns = res_pr["state"]
check("prestige keeps inventory", len(ns["inventory"]) == 1 and ns["inventory"][0]["id"] == "echo_core")
check("prestige keeps title", ns["active_title"] == "Ghost")
check("prestige keeps achievements", "first_blood" in ns["achievements"])
check("prestige keeps seen_hints", "hack" in ns["seen_hints"])

print("== deep scan bonus ==")
s_ds = st.default_state()
s_ds["level"] = 5
hack.start_hack(s_ds, "tut1")
hack.perform_action(s_ds, "deepscan")
v_ds = hack.get_hack_view(s_ds)
check("deepscan reveals target loot & trace_rate", v_ds["target"]["loot"] is not None and v_ds["target"]["trace_rate"] is not None)
hack.end_turn(s_ds)
# tut1 trace_rate=4, with -15% deep scan -> 3.4
check("deepscan lowers countermeasure trace", s_ds["hack"]["trace"] < 4.0)

print("== achievements ==")
s4 = st.default_state()
newly = A.check_achievements(s4)
check("no achievements at start", len(newly) == 0)
s4["hacks_won"] = 1
newly = A.check_achievements(s4)
check("first_blood unlocks", any(a["id"] == "first_blood" for a in newly))
check("reward applied", s4["credits"] >= 50)
check("achievement stored", "first_blood" in s4["achievements"])
# idempotent
newly2 = A.check_achievements(s4)
check("no double unlock", len(newly2) == 0)

print("== legendary achievement ==")
s5 = st.default_state()
s5["inventory"] = [{"rarity": "legendary", "kind": "gear", "effect": {}, "uid": "x", "id": "echo_core", "name": "Echo Core"}]
newly = A.check_achievements(s5)
check("legendary_find unlocks", any(a["id"] == "legendary_find" for a in newly))
check("rare_find also unlocks", any(a["id"] == "rare_find" for a in newly))

print("== random events ==")
s6 = st.default_state()
s6["scripts"] = {"harvester": 5}
s6["level"] = 5
rng2 = random.Random(3)
events = 0
for _ in range(200):
    ev = engine.roll_random_event(s6, 120, rng2)
    if ev: events += 1
check("events occur over time", events > 0)
print(f"    {events} events in 200 rolls")
s7 = st.default_state()
check("no events without scripts", engine.roll_random_event(s7, 3600, rng2) is None)

print("== hack win produces possible drop + achievements ==")
s8 = st.default_state()
hack.start_hack(s8, "tut1")
for _ in range(15):
    if s8["hack"]["status"] != "active": break
    v = hack.get_hack_view(s8)
    act = next((a for a in v["actions"] if a["id"] == "sqli" and not a["disabled"]), None)
    if act: hack.perform_action(s8, "sqli")
    if s8["hack"]["status"] == "active": hack.end_turn(s8)
check("hack won", s8["hack"]["status"] == "won")
check("first_blood achievement logged", "first_blood" in s8.get("achievements", []))
view = hack.get_hack_view(s8)
check("view exposes drop field", "drop" in view)
check("view exposes achievements_unlocked", "achievements_unlocked" in view)

print(f"\n{'='*40}\nPASSED: {passed}  FAILED: {failed}")
sys.exit(1 if failed else 0)
