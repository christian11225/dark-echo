#!/usr/bin/env python3
"""Dark Echo — random enemy board + modifier tests."""
import sys, random
sys.path.insert(0, ".")
from app.game import state as st, hack, enemies as E

passed = failed = 0
def check(name, cond):
    global passed, failed
    if cond: passed += 1; print(f"  ✓ {name}")
    else: failed += 1; print(f"  ✗ FAIL: {name}")

print("== board generation ==")
board = E.generate_board(5, seed=42)
check("board has enemies", len(board) == E.BOARD_SIZE)
check("enemies have names", all(e["name"] for e in board))
check("enemies have firewall", all(e["firewall"] > 0 for e in board))
check("enemies have weaknesses", all(len(e["weaknesses"]) >= 1 for e in board))
check("enemies have loot", all(e["loot"]["credits"] > 0 for e in board))

print("== scaling around level ==")
low = E.generate_board(2, seed=1)
high = E.generate_board(20, seed=1)
avg_low = sum(e["firewall"] for e in low) / len(low)
avg_high = sum(e["firewall"] for e in high) / len(high)
check("higher level = tougher enemies", avg_high > avg_low)
print(f"    avg firewall lvl2={avg_low:.0f} lvl20={avg_high:.0f}")

print("== variance: some too tough ==")
board20 = E.generate_board(5, seed=7)
labels = [e["tier_label"] for e in board20]
print(f"    tier labels: {labels}")
check("has tier labels", all(l in ("easy","even","hard","deadly") for l in labels))

print("== modifiers appear at higher levels ==")
rng = random.Random(3)
mods_seen = set()
for _ in range(60):
    e = E.generate_enemy(20, rng, 0)
    mods_seen.add(e["modifier"])
check("multiple modifiers appear at lvl20", len(mods_seen) > 1)
print(f"    modifiers seen: {sorted(mods_seen)}")

rng2 = random.Random(3)
mods_low = set(E.generate_enemy(1, rng2, 0)["modifier"] for _ in range(20))
check("level 1 mostly no modifier", mods_low <= {"none", "honeypot"})

print("== hack with a random enemy (inline) ==")
s = st.default_state()
s["level"] = 5
enemy = E.generate_enemy(5, random.Random(9), 0)
r = hack.start_hack(s, enemy["id"], enemy=enemy)
check("start random hack ok", r["ok"])
check("enemy stored inline", s["hack"].get("enemy") is not None)
view = hack.get_hack_view(s)
check("view shows enemy name", view["target"]["name"] == enemy["name"])
check("view shows modifier info", "modifier_info" in view["target"])

print("== counter_ice modifier ==")
s2 = st.default_state()
s2["level"] = 10
ce = E.generate_enemy(10, random.Random(1), 0)
ce["modifier"] = "counter_ice"
ce["firewall"] = 100000  # don't die
ce["weaknesses"] = {}
hack.start_hack(s2, ce["id"], enemy=ce)
# use sqli twice in a row. Seed the global RNG so the new random mechanics
# (zero-day, surges, trace variance) can't make this test flaky.
random.seed(0)  # deterministic: no zero-day/surge interference
s2["hack"]["ap"] = 10
hack.perform_action(s2, "sqli")
t1 = s2["hack"]["trace"]
s2["hack"]["ap"] = 10
random.seed(0)
hack.perform_action(s2, "sqli")
t2 = s2["hack"]["trace"]
check("counter_ice adds extra trace on repeat", (t2 - t1) > 12)
print(f"    trace after 1st={t1:.0f}, 2nd={t2:.0f} (counter added)")

print("== honeypot doubles trace ==")
s3 = st.default_state()
s3["level"] = 5
he = E.generate_enemy(5, random.Random(2), 0)
he["modifier"] = "honeypot"
he["firewall"] = 100000
he["weaknesses"] = {}
hack.start_hack(s3, he["id"], enemy=he)
s3["hack"]["ap"] = 10
random.seed(0)  # deterministic: no zero-day
hack.perform_action(s3, "sqli")
# sqli base trace 12, honeypot x2 = 24
check("honeypot doubles trace", s3["hack"]["trace"] >= 20)
print(f"    trace after sqli with honeypot: {s3['hack']['trace']:.0f} (base 12)")

print("== regenerator repairs firewall ==")
s4 = st.default_state()
s4["level"] = 10
re = E.generate_enemy(10, random.Random(4), 0)
re["modifier"] = "regenerator"
re["firewall"] = 5000
re["weaknesses"] = {}
hack.start_hack(s4, re["id"], enemy=re)
s4["hack"]["ap"] = 10
random.seed(0)  # deterministic
hack.perform_action(s4, "sqli")
fw_after_hit = s4["hack"]["firewall"]
s4["hack"]["status"] = "active"
random.seed(0)
hack.end_turn(s4)
check("regenerator repaired firewall", s4["hack"]["firewall"] > fw_after_hit)

print(f"\n{'='*40}\nPASSED: {passed}  FAILED: {failed}")
sys.exit(1 if failed else 0)
