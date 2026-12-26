#!/usr/bin/env python3
"""Dark Echo — defence / store / codebreaker tests."""
import sys, random, time
sys.path.insert(0, ".")
from app.game import state as st, defense as D, store as S, codebreaker as CB

passed = failed = 0
def check(name, cond):
    global passed, failed
    if cond: passed += 1; print(f"  ✓ {name}")
    else: failed += 1; print(f"  ✗ FAIL: {name}")

print("== defence: raid chance ==")
s = st.default_state()
s["credits"] = 10000
c0 = D.raid_chance(s, 3600)
check("base raid chance > 0 for 1h offline", c0 > 0)
# firewall skill reduces chance
s["skills"] = {"def_firewall": 5}
c1 = D.raid_chance(s, 3600)
check("firewall skill lowers raid chance", c1 < c0)
print(f"    chance base={c0:.3f} with fw5={c1:.3f}")
# short offline = no raid
check("no raid for <15min offline", D.raid_chance(s, 600) == 0.0)

print("== defence: raid steals credits ==")
s2 = st.default_state()
s2["credits"] = 5000
rng = random.Random(0)
# force a raid by trying many times
raid = None
for _ in range(200):
    s2["credits"] = 5000
    raid = D.roll_offline_raid(s2, 7200, rng)
    if raid: break
check("raid eventually happens", raid is not None)
if raid:
    check("raid steals credits", raid["stolen"] > 0 and s2["credits"] < 5000)
    check("raid recorded in state", s2.get("last_raid") is not None)
    print(f"    stolen={raid['stolen']} remaining={s2['credits']:.0f}")

print("== defence: traceback ==")
s3 = st.default_state()
s3["credits"] = 1000
s3["last_raid"] = {"stolen": 500, "at": int(time.time()), "traced_back": False, "recovered": 0}
s3["skills"] = {"def_firewall": 8}  # high chance
rng2 = random.Random(1)
res = D.do_traceback(s3, rng2)
check("traceback runs", res["ok"])
check("traceback marks raid", s3["last_raid"]["traced_back"])
res2 = D.do_traceback(s3, rng2)
check("no double traceback", not res2["ok"])

print("== store: stock rotates ==")
s4 = st.default_state()
s4["credits"] = 100000
stock1 = S.get_stock(s4)
check("stock has items", len(stock1["stock"]) > 0)
check("black market has items", len(stock1["black_market"]) > 0)
check("rotate timer present", stock1["rotate_in"] > 0)
print(f"    stock: {[i['name'] for i in stock1['stock']]}")
print(f"    black market: {[i['name'] for i in stock1['black_market']]}")

print("== store: buy ==")
# buy first affordable stock item
item = stock1["stock"][0]
before = s4["credits"]
res = S.buy_item(s4, item["id"])
check("buy succeeds", res["ok"])
check("credits deducted", s4["credits"] < before)

print("== store: sell duplicate ==")
# give two identical gear items then sell one
s5 = st.default_state()
s5["credits"] = 0
s5["inventory"] = [
    {"uid": "a", "id": "lucky_socks", "name": "Lucky Socks", "rarity": "uncommon", "kind": "gear", "icon": "x", "desc": "", "effect": {}, "equipped": False},
    {"uid": "b", "id": "lucky_socks", "name": "Lucky Socks", "rarity": "uncommon", "kind": "gear", "icon": "x", "desc": "", "effect": {}, "equipped": False},
]
res = S.sell_item(s5, "a")
check("sell duplicate ok", res["ok"] and res["earned"] > 0)
check("one copy remains", len(s5["inventory"]) == 1)
# can't sell last copy
res = S.sell_item(s5, "b")
check("can't sell last copy", not res["ok"])

print("== codebreaker: start + guess ==")
s6 = st.default_state()
s6["level"] = 5
r = CB.start_heist(s6, 0, random.Random(5))
check("heist starts", r["ok"])
view = r["view"]
check("view has no code leak", "code" not in (view.get("active") or {}))
cb = s6["cb_active"]
check("code length matches tier", len(cb["code"]) == cb["digits"])
check("attempt registered", CB.attempts_remaining_today(s6) == CB.MAX_PER_HOUR - 1)

# make a correct guess -> win
correct = list(cb["code"])
res = CB.make_guess(s6, correct)
check("correct guess wins", res["ok"] and s6["cb_active"]["status"] == "won")
check("reward applied", s6["credits"] > 0)
print(f"    reward: {s6['cb_active'].get('reward')}")

print("== codebreaker: scoring ==")
code = ["1","2","3","4"]
exact, partial = CB._score(code, ["1","2","3","4"])
check("all exact", exact == 4 and partial == 0)
exact, partial = CB._score(code, ["4","3","2","1"])
check("all partial (reversed)", exact == 0 and partial == 4)
exact, partial = CB._score(code, ["1","9","9","9"])
check("one exact", exact == 1 and partial == 0)

print("== codebreaker: hourly limit ==")
s7 = st.default_state()
s7["level"] = 1
rng3 = random.Random(2)
for i in range(CB.MAX_PER_HOUR):
    CB.start_heist(s7, 0, rng3)
    CB.abandon_heist(s7)
check("limit reached", CB.attempts_remaining_today(s7) == 0)
r = CB.start_heist(s7, 0, rng3)
check("can't exceed hourly limit", not r["ok"])

print(f"\n{'='*40}\nPASSED: {passed}  FAILED: {failed}")
sys.exit(1 if failed else 0)
