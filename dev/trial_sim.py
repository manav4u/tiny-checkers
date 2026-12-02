"""Fast parallel 24-game adaptive gauntlet trial simulator using Node house_bridge.

Simulates practice/trial-0..6 (or synthetic seeds) with exact server.mjs
BayesElo rating, adaptive schedule, house perturbation (jitter=4), and
trial-level wall-clock timing.

Usage:
  python3.13 dev/trial_sim.py dev/engine_v8.py [--trials 7] [--workers 3] [--pool]
"""
import argparse
import glob
import importlib.util
import json
import math
import multiprocessing as mp
import os
import re
import subprocess
import time

BASE = "/home/hatch/workspace/makefun-checkers"
KIT_DIR = f"{BASE}/kitdl2/tiny-checkers-01-run-20261201-kit"
SERVER_JS = f"{KIT_DIR}/program/env/server.mjs"
SQ_IDX = {"a1": 0, "c1": 1, "e1": 2, "g1": 3}


def load_mod(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def load_book():
    src = open(SERVER_JS).read()
    deck = re.search(r"var ACF_DECK = \[(.*?)\];", src, re.S).group(1)
    names = re.findall(r'"([^"]+)"', deck)

    def sq_name(n):
        sq = ((n - 1) >> 2) * 4 + (3 - ((n - 1) & 3))
        r = sq >> 2
        f = ((sq & 3) << 1) | (r & 1)
        return "abcdefgh"[f] + str(r + 1)

    out = {}
    for name in names:
        bid = name.replace(" ", "-")
        moves = [sq_name(int(a)) + sq_name(int(b)) for mv in name.split() for a, b in [mv.split("-")]]
        out[bid] = moves
    return out


def tie_bit(seed, a, b):
    h = (seed * 2654435761) & 0xFFFFFFFF
    h ^= (a * 2246822519) & 0xFFFFFFFF
    h ^= (b * 3266489917) & 0xFFFFFFFF
    h = ((h ^ (h >> 16)) * 2146121005) & 0xFFFFFFFF
    h = ((h ^ (h >> 15)) * 2221713035) & 0xFFFFFFFF
    h ^= h >> 16
    return h & 1


def posterior_weights(played, ladder):
    levels = [lv["rating"] for lv in ladder["levels"]]
    base = levels[0]
    step = ladder["grid"]["step"]
    margin = ladder["grid"]["margin"]
    lo = base - margin
    pts = (levels[-1] - base + 2 * margin) // step + 1
    mean = ladder["prior"]["mean"]
    sd = ladder["prior"]["sd"]
    theta = 10.0 ** (ladder["draw_elo"] / 400.0)
    edge = 10.0 ** (ladder["advantage_elo"] / 400.0)
    xs = [10.0 ** ((lo + g * step - base) / 400.0) for g in range(pts)]
    as_ = [10.0 ** ((r - base) / 400.0) for r in levels]
    w = [math.exp(-0.5 * (((lo + g * step - mean) / sd) ** 2)) for g in range(pts)]

    for u in played:
        a = as_[u["level"]]
        o = u["outcome"]
        wh = u.get("white")
        top = 0.0
        for g in range(pts):
            xe = xs[g] * edge if wh is True else xs[g]
            ae = a * edge if wh is False else a
            if o == 2:
                pr = xe / (xe + theta * ae)
            elif o == 1:
                pr = (theta * theta - 1.0) * xe * ae / ((xe + theta * ae) * (ae + theta * xe))
            else:
                pr = ae / (ae + theta * xe)
            v = w[g] * pr
            w[g] = v
            if v > top:
                top = v
        if top > 0:
            inv = 1.0 / top
            for g in range(pts):
                w[g] *= inv
    return w, lo, step


def quantile_of(w, lo, step, q):
    tot = sum(w)
    tgt = q * tot
    cum = 0.0
    for g, wg in enumerate(w):
        nxt = cum + wg
        if wg > 0 and nxt >= tgt:
            return lo + g * step - step / 2.0 + step * (tgt - cum) / wg
        cum = nxt
    return lo + (len(w) - 1) * step + step / 2.0


def pick_next_level(played, spec):
    levels = spec["ladder"]["levels"]
    seed = spec["schedule_seed"]
    at = len(played)
    lo, hi = -1, len(levels)
    bracket = True
    for u in played:
        o = u["outcome"]
        if o == 1:
            bracket = False
            break
        k = u["level"]
        if o == 2:
            lo = max(lo, k)
        else:
            hi = min(hi, k)
    if bracket and lo < hi and hi - lo >= 2:
        span = hi - lo
        q = span // 2
        r = span - q * 2
        if 2 * r > 2 or (2 * r == 2 and tie_bit(seed, at, 1) == 1):
            q += 1
        return max(lo + 1, min(hi - 1, lo + q))

    w, grid_lo, step = posterior_weights(played, spec["ladder"])
    med = quantile_of(w, grid_lo, step, 0.5)
    best = 0
    best_gap = abs(levels[0]["rating"] - med)
    for k in range(1, len(levels)):
        gap = abs(levels[k]["rating"] - med)
        if gap < best_gap or (gap == best_gap and tie_bit(seed, at, 1) == 1):
            best = k
            best_gap = gap
    return best


def exact_trial_elo(played, spec):
    """Bisect exact BayesElo rating matching score.mjs (including 2/312 virtual draws)."""
    levels = [lv["rating"] for lv in spec["ladder"]["levels"]]
    theta = 10.0 ** (spec["ladder"]["draw_elo"] / 400.0)
    edge = 10.0 ** (spec["ladder"]["advantage_elo"] / 400.0)
    v_w = 1.0 / 156.0

    def ll_deriv(r):
        x = 10.0 ** (r / 400.0)
        d = 0.0
        for u in played:
            a = 10.0 ** (levels[u["level"]] / 400.0)
            xe = x * edge if u["white"] else x
            ae = a if u["white"] else a * edge
            p_win_term = theta * ae / (xe + theta * ae)
            p_loss_term = theta * xe / (ae + theta * xe)
            o = u["outcome"]
            if o == 2:
                d += p_win_term
            elif o == 0:
                d -= p_loss_term
            else:
                d += p_win_term - p_loss_term
            d += v_w * (p_win_term - p_loss_term)
        return d

    lo, hi = 0.0, 3200.0
    if ll_deriv(0.0) <= 0:
        return 0
    for _ in range(70):
        mid = 0.5 * (lo + hi)
        if ll_deriv(mid) > 0:
            lo = mid
        else:
            hi = mid
    return round(0.5 * (lo + hi))


def start_pos_for(handicap, colour):
    board = list("bbbbbbbbbbbb........wwwwwwwwwwww")
    for h in handicap:
        sq = SQ_IDX[h]
        if colour == "white":
            sq = 31 - sq
        board[sq] = "."
    return "".join(board) + " b 0"


def _run_trial(args):
    tid, spec, eng_path, bn, trial_seed, jitter, pool_mode = args
    M = load_mod(eng_path, "eng")
    if bn is not None and hasattr(M, "BASE_NODES"):
        M.BASE_NODES = bn
    book = load_book()
    p = subprocess.Popen(
        ["node", f"{BASE}/dev/house_bridge.mjs"],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True
    )

    def rpc(obj):
        p.stdin.write(json.dumps(obj) + "\n")
        p.stdin.flush()
        return json.loads(p.stdout.readline())

    eng = M.Engine()
    if pool_mode and hasattr(eng, "pool_mode"):
        eng.pool_mode = True

    played = []
    taken_ballots = set()
    first_col = 0 if spec["first_colour"] == "black" else 1
    tot_time = 0.0
    max_mv_t = 0.0
    tot_nodes = 0
    tot_moves = 0
    per_lvl = {}

    for gnum in range(1, spec["plan"]["target"]["max_units"] + 1):
        lv_idx = pick_next_level(played, spec)
        lv = spec["ladder"]["levels"][lv_idx]
        col = "black" if ((first_col + gnum - 1) % 2 == 0) else "white"
        spos = start_pos_for(lv["handicap"], col)

        chosen_bid = None
        res = None
        for bid in spec["ballots"]:
            if bid in taken_ballots:
                continue
            bmoves = book[bid]
            # Try opening in Node bridge
            r0 = rpc({
                "cmd": "new",
                "gid": gnum,
                "start_pos": spos,
                "ballot_moves": bmoves,
                "depth": lv["depth"] if lv["kind"] == "alphabeta" else 1,
                "nodes": lv["nodes"],
                "seed": trial_seed * 100 + gnum,
                "jitter": jitter,
            })
            if "error" in r0:
                continue
            chosen_bid = bid
            res = r0
            break
        taken_ballots.add(chosen_bid)

        if not pool_mode:
            if hasattr(eng, "new_game"):
                eng.new_game()
        else:
            eng.tt.clear()
            if isinstance(eng.hist, dict):
                eng.hist.clear()
            else:
                eng.hist[:] = [0] * len(eng.hist)
            eng.last_ply = 999
            if hasattr(eng, "begin_game"):
                eng.begin_game(gnum)

        if col == "black" and res["end"] is None:
            res = rpc({"cmd": "step", "gid": gnum, "house_turn": True})

        while res["end"] is None:
            t0 = time.perf_counter()
            mv = eng.choose_move(res["pos"], res["legal"], lv["rating"], res["plies"])
            dt = time.perf_counter() - t0
            tot_time += dt
            if dt > max_mv_t:
                max_mv_t = dt
            tot_nodes += getattr(eng, "nodes", 0)
            tot_moves += 1
            res = rpc({"cmd": "step", "gid": gnum, "move": mv, "house_turn": True})

        rpc({"cmd": "drop", "gid": gnum})
        end = res["end"]
        if end["result"] == "draw":
            outcome = 1
        elif end["result"] == col:
            outcome = 2
        else:
            outcome = 0
        played.append({"level": lv_idx, "outcome": outcome, "white": (col == "white")})
        st = per_lvl.setdefault(lv["id"], [0, 0, 0])
        st[2 - outcome] += 1

    p.stdin.close()
    p.wait()

    elo = exact_trial_elo(played, spec)
    W = sum(1 for u in played if u["outcome"] == 2)
    D = sum(1 for u in played if u["outcome"] == 1)
    L = sum(1 for u in played if u["outcome"] == 0)
    return {
        "tid": tid, "elo": elo, "W": W, "D": D, "L": L,
        "time": tot_time, "max_mv": max_mv_t, "nodes": tot_nodes,
        "moves": tot_moves, "per_lvl": per_lvl,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("engine")
    ap.add_argument("--trials", type=int, default=7)
    ap.add_argument("--bn", type=int, default=None)
    ap.add_argument("--jitter", type=int, default=4)
    ap.add_argument("--seed", type=int, default=100)
    ap.add_argument("--workers", type=int, default=3)
    ap.add_argument("--pool", action="store_true")
    args = ap.parse_args()

    gpaths = sorted(glob.glob(f"{KIT_DIR}/practice/trial-*/input/env/gauntlet.json"))
    specs = [json.load(open(gp)) for gp in gpaths]
    tasks = []
    for i in range(args.trials):
        spec = specs[i % len(specs)]
        tasks.append((i, spec, args.engine, args.bn, args.seed + i, args.jitter, args.pool))

    t0 = time.perf_counter()
    with mp.Pool(min(args.workers, len(tasks))) as pool:
        res = pool.map(_run_trial, tasks)
    wall = time.perf_counter() - t0

    elos = [r["elo"] for r in res]
    mean_elo = sum(elos) / len(elos)
    sd = math.sqrt(sum((e - mean_elo) ** 2 for e in elos) / max(1, len(elos) - 1))
    ci90 = 1.645 * sd / math.sqrt(len(elos)) if len(elos) > 1 else 0.0
    max_t = max(r["time"] for r in res)
    tot_nodes = sum(r["nodes"] for r in res)
    tot_time = sum(r["time"] for r in res)
    agg_lvl = {}
    for r in res:
        print(
            f"  T{r['tid']:02d}: Elo={r['elo']:4d} | {r['W']:2d}W {r['D']:2d}D {r['L']:2d}L | "
            f"think={r['time']:.1f}s max_mv={r['max_mv']*1000:.0f}ms {r['nodes']//1000}kN | {r['per_lvl']}"
        )
        for k, (w, d, l) in r["per_lvl"].items():
            cur = agg_lvl.setdefault(k, [0, 0, 0])
            cur[0] += w; cur[1] += d; cur[2] += l
    print(
        f"\nSUMMARY {os.path.basename(args.engine)} ({len(res)} trials, pool={args.pool}, wall={wall:.1f}s): "
        f"MeanElo={mean_elo:.1f} +/- {ci90:.1f} (90% CI) | MaxThink={max_t:.1f}s | NPS={tot_nodes/max(1e-9, tot_time):.0f}"
    )
    for k, (w, d, l) in sorted(agg_lvl.items()):
        n = w + d + l
        print(f"  {k:14s}: {w:3d}W {d:3d}D {l:3d}L ({(w+0.5*d)/n:.3f} over {n}g)")


if __name__ == "__main__":
    main()
