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

print("== crypto crate (lootbox) ==")
s3 = st.default_state(); s3["level"] = 50
s3["crypto"] = 1000

# crate view
view = store.get_crate_view(s3)
check("crate view has price", view["crate_price"] == store.CRATE_PRICE)
check("crate view shows balance", view["crypto"] == 1000)
check("crate view can_afford", view["can_afford"] is True)
check("crate view has odds", len(view["odds"]) > 0)
check("odds sum to ~100", abs(sum(o["chance"] for o in view["odds"]) - 100) < 1.0)
check("crate view lists upgrades", len(view["upgrades"]) > 0)

# not enough crypto
s4 = st.default_state(); s4["crypto"] = 5
r = store.open_crate(s4, random.Random(1))
check("not enough crypto rejected", r.get("ok") is False)
check("crypto not deducted on failure", s4["crypto"] == 5)

# opening a crate deducts crypto and gives a reward
r = store.open_crate(s3, random.Random(42))
check("open crate ok", r.get("ok") is True)
check("crypto deducted by crate price", s3["crypto"] == 1000 - store.CRATE_PRICE)
check("reward present", bool(r.get("reward")))
check("crates_opened incremented", s3.get("crates_opened") == 1)
print(f"    sample reward: {r.get('reward')}")

# over many crates we eventually see upgrades and the rare pulls appear sometimes
s5 = st.default_state(); s5["level"] = 50; s5["crypto"] = 10**6
kinds = {}
for i in range(400):
    rr = store.open_crate(s5, random.Random(i))
    kinds[rr.get("kind")] = kinds.get(rr.get("kind"), 0) + 1
check("crates give credits sometimes", kinds.get("credits", 0) > 0)
check("crates give upgrades sometimes", kinds.get("upgrade", 0) > 0)
check("common rewards dominate", kinds.get("credits", 0) + kinds.get("xp", 0) + kinds.get("data", 0) > 200)
print(f"    400 crates: {kinds}")

# AP core granted via _grant_crate_item raises ap_max (and max 1 enforced)
s6 = st.default_state(); s6["level"] = 50
store._grant_crate_item(s6, "crypto_ap_core")
check("AP core granted", s6["crypto_upgrades"].get("crypto_ap_core") == 1)
check("crypto_bonus ap", store.crypto_bonus(s6, "ap_bonus") == 1)
t = TARGETS[0] if isinstance(TARGETS, list) else list(TARGETS.values())[0]
hack.start_hack(s6, t["id"])
check("ap_max raised by AP core", s6["hack"]["ap_max"] == 4)  # base 3 + 1
# second grant converts to credits (max 1 reached)
credits_before = s6["credits"]
msg = store._grant_crate_item(s6, "crypto_ap_core")
check("maxed AP core converts to credits", s6["credits"] > credits_before)
check("AP core still max 1", s6["crypto_upgrades"].get("crypto_ap_core") == 1)

# Nemesis via crate grant unlocks the exploit
store._grant_crate_item(s6, "crypto_exploit_nemesis")
check("nemesis in store_exploits", "crypto_exploit_nemesis" in s6.get("store_exploits", []))
from app.game import engine
check("nemesis unlocked", engine.is_action_unlocked(s6, "crypto_exploit_nemesis"))

# Overclock skill nerfed to max rank 3
from app.game.content import SKILLS
check("Overclock max_rank nerfed to 3", SKILLS["bh_ap"]["max_rank"] == 3)

print("== solver / hint ==")
# solver finds a valid solution for every tier, and hint returns it
for tier_idx in range(len(pg.TIERS)):
    tier = pg.TIERS[tier_idx]
    s = st.default_state(); s["level"] = 99
    pg.start_puzzle(s, tier_idx, random.Random(777 + tier_idx))
    grid = [row[:] for row in s["pg_active"]["grid"]]
    sol = pg.solve_grid(grid, tier["size"])
    check(f"solver tier {tier_idx} finds solution", sol is not None)
    if sol:
        g = [row[:] for row in grid]
        for (rr, cc) in sol:
            pg._apply(g, tier["size"], rr, cc)
        check(f"solver tier {tier_idx} solution actually solves", pg._is_solved(g))
    h = pg.hint(s)
    check(f"hint tier {tier_idx} ok", h.get("ok") is True and h.get("count", 0) > 0)

# hint with no active grid
s_empty = st.default_state()
h = pg.hint(s_empty)
check("hint without active grid fails", h.get("ok") is False)

print()
print("=" * 40)
print(f"PASSED: {passed}  FAILED: {failed}")
sys.exit(1 if failed else 0)
