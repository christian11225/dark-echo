#!/usr/bin/env python3
"""Dark Echo — Port Override grid + crypto exchange tests."""
import sys, random, itertools
sys.path.insert(0, ".")
from app.game import state as st, portgrid as pg, store, hack
from app.game.content import TARGETS

passed = failed = 0
def check(name, cond):
    global passed, failed
    if cond:
        passed += 1; print(f"  ✓ {name}")
    else:
        failed += 1; print(f"  ✗ FAIL: {name}")


def solve_bruteforce(grid, size):
    """Find a set of clicks that solves the grid (brute force, small boards).
    Returns list of (r,c) clicks or None."""
    cells = [(r, c) for r in range(size) for c in range(size)]
    for n in range(0, size * size + 1):
        for combo in itertools.combinations(cells, n):
            g = [row[:] for row in grid]
            for (r, c) in combo:
                pg._apply(g, size, r, c)
            if pg._is_solved(g):
                return list(combo)
    return None


print("== grid generation & solvability ==")
for tier_idx in range(len(pg.TIERS)):
    tier = pg.TIERS[tier_idx]
    solvable = 0
    trials = 6 if tier["size"] <= 4 else 3
    for seed in range(trials):
        s = st.default_state(); s["level"] = 99
        rng = random.Random(1000 + seed + tier_idx * 50)
        r = pg.start_puzzle(s, tier_idx, rng)
        if not r.get("ok"):
            continue
        grid = [row[:] for row in s["pg_active"]["grid"]]
        size = tier["size"]
        if pg._is_solved(grid):
            continue  # shouldn't happen (generator avoids solved boards)
        sol = solve_bruteforce(grid, size)
        if sol is not None:
            solvable += 1
    check(f"tier {tier_idx} ({tier['label']} {tier['size']}x{tier['size']}) always solvable",
          solvable == trials)

print("== solving awards crypto ==")
s = st.default_state(); s["level"] = 99
rng = random.Random(7)
r = pg.start_puzzle(s, 0, rng)   # 3x3
grid = [row[:] for row in s["pg_active"]["grid"]]
sol = solve_bruteforce(grid, 3)
check("found a solution", sol is not None)
crypto_before = s.get("crypto", 0)
result = None
for (r_, c_) in sol:
    result = pg.click(s, r_, c_)
check("puzzle solved flag", result.get("solved") is True)
check("crypto awarded", s.get("crypto", 0) > crypto_before)
check("earned matches potential>0", result.get("earned", 0) > 0)
print(f"    earned {result.get('earned')} crypto in {result.get('moves')} moves (par {result.get('par')})")

print("== efficiency bonus: fewer moves = more crypto ==")
# solve same seed with the minimal solution vs extra wasted moves
def solve_with_waste(waste):
    sx = st.default_state(); sx["level"] = 99
    rx = random.Random(7)
    pg.start_puzzle(sx, 0, rx)
    g = [row[:] for row in sx["pg_active"]["grid"]]
    solution = solve_bruteforce(g, 3)
    # waste moves: click a cell twice (net zero) before solving
    res = None
    for _ in range(waste):
        pg.click(sx, 0, 0); pg.click(sx, 0, 0)  # toggles twice = no net change, +2 moves
    for (r_, c_) in solution:
        res = pg.click(sx, r_, c_)
    return res.get("earned", 0), res.get("moves", 0)

eff_fast, mv_fast = solve_with_waste(0)
eff_slow, mv_slow = solve_with_waste(3)
check("fewer moves earns >= crypto", eff_fast >= eff_slow)
print(f"    fast: {eff_fast}₿ in {mv_fast} moves | slow: {eff_slow}₿ in {mv_slow} moves")

print("== max per hour enforced ==")
s2 = st.default_state(); s2["level"] = 99
for i in range(pg.MAX_PER_HOUR):
    pg.start_puzzle(s2, 0, random.Random(i))
    pg.abandon(s2)
r = pg.start_puzzle(s2, 0, random.Random(999))
check("blocks after max per hour", r.get("ok") is False)
check("attempts_remaining is 0", pg.attempts_remaining(s2) == 0)

print("== crypto exchange ==")
s3 = st.default_state(); s3["level"] = 50
s3["crypto"] = 1000
# buy AP core
r = store.buy_crypto_item(s3, "crypto_ap_core")
check("buy AP core ok", r.get("ok") is True)
check("crypto deducted", s3["crypto"] == 1000 - 40)
check("AP core recorded", s3["crypto_upgrades"].get("crypto_ap_core") == 1)
check("crypto_bonus ap", store.crypto_bonus(s3, "ap_bonus") == 1)
# AP core actually raises ap_max in a hack
t = TARGETS[0] if isinstance(TARGETS, list) else list(TARGETS.values())[0]
hack.start_hack(s3, t["id"])
check("ap_max raised by AP core", s3["hack"]["ap_max"] == 4)  # base 3 + 1

# buy Nemesis exploit
r = store.buy_crypto_item(s3, "crypto_exploit_nemesis")
check("buy Nemesis ok", r.get("ok") is True)
check("nemesis in store_exploits", "crypto_exploit_nemesis" in s3.get("store_exploits", []))
from app.game import engine
check("nemesis unlocked", engine.is_action_unlocked(s3, "crypto_exploit_nemesis"))

# max stacks enforced
s3["crypto"] = 10000
store.buy_crypto_item(s3, "crypto_ap_core")
store.buy_crypto_item(s3, "crypto_ap_core")
r = store.buy_crypto_item(s3, "crypto_ap_core")  # 4th, max is 3
check("max stacks enforced", r.get("ok") is False)

# not enough crypto
s4 = st.default_state(); s4["crypto"] = 5
r = store.buy_crypto_item(s4, "crypto_midas")  # costs 80
check("not enough crypto rejected", r.get("ok") is False)

# crypto stock view
view = store.get_crypto_stock(s3)
check("stock view has items", len(view["items"]) > 0)
check("stock view shows crypto balance", view["crypto"] == s3["crypto"])

print()
print("=" * 40)
print(f"PASSED: {passed}  FAILED: {failed}")
sys.exit(1 if failed else 0)
