"""Parallel paired-colour A/B and Node-backed house-ladder benchmark.

Usage:
  # Engine vs Node house rung (exact server.mjs with jitter=4):
  python3.13 dev/ab_ladder.py ladder dev/engine_s3b.py nodes-125k 50 [--bn 24000] [--workers 3]
  # Engine vs Engine paired-colour A/B:
  python3.13 dev/ab_ladder.py match dev/engine_a.py dev/engine_b.py 60 [--bn 24000] [--opp 1385] [--workers 3]
"""
import argparse
import importlib.util
import json
import math
import multiprocessing as mp
import os
import re
import subprocess
import sys
import time

BASE = "/home/hatch/workspace/makefun-checkers"
SERVER_JS = f"{BASE}/kitdl2/tiny-checkers-01-run-20261201-kit/program/env/server.mjs"

RUNGS = {
    "depth-6":      {"depth": 6,  "nodes": 0,      "handicap": [],          "rating": 1087},
    "depth-8":      {"depth": 8,  "nodes": 0,      "handicap": [],          "rating": 1235},
    "nodes-32k":    {"depth": 64, "nodes": 32000,  "handicap": [],          "rating": 1285},
    "nodes-125k":   {"depth": 64, "nodes": 125000, "handicap": [],          "rating": 1385},
    "nodes-500k":   {"depth": 64, "nodes": 500000, "handicap": [],          "rating": 1476},
    "nodes-32k+1":  {"depth": 64, "nodes": 32000,  "handicap": ["a1"],      "rating": 1586},
    "nodes-125k+1": {"depth": 64, "nodes": 125000, "handicap": ["a1"],      "rating": 1691},
    "nodes-32k+2":  {"depth": 64, "nodes": 32000,  "handicap": ["a1", "g1"],"rating": 1886},
    "nodes-125k+2": {"depth": 64, "nodes": 125000, "handicap": ["a1", "g1"],"rating": 2022},
}

SQ_IDX = {"a1": 0, "c1": 1, "e1": 2, "g1": 3}


def load_mod(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def load_ballots():
    src = open(SERVER_JS).read()
    deck = re.search(r"var ACF_DECK = \[(.*?)\];", src, re.S).group(1)
    names = re.findall(r'"([^"]+)"', deck)
    def sq_name(n):
        sq = ((n - 1) >> 2) * 4 + (3 - ((n - 1) & 3))
        r = sq >> 2
        f = ((sq & 3) << 1) | (r & 1)
        return "abcdefgh"[f] + str(r + 1)
    out = []
    for name in names:
        moves = []
        for mv in name.split():
            a, b = mv.split("-")
            moves.append(sq_name(int(a)) + sq_name(int(b)))
        out.append((name.replace(" ", "-"), moves))
    return out


def start_pos_for(handicap, our_colour):
    board = list("bbbbbbbbbbbb........wwwwwwwwwwww")
    for h in handicap:
        sq = SQ_IDX[h]
        if our_colour == 1:
            sq = 31 - sq
        board[sq] = "."
    return "".join(board) + " b 0"


def pos_str(b, w, k, stm, nc):
    s = "".join(
        ("B" if (k >> i) & 1 else "b") if (b >> i) & 1 else
        ("W" if (k >> i) & 1 else "w") if (w >> i) & 1 else "."
        for i in range(32)
    )
    return f"{s} {'b' if stm == 0 else 'w'} {nc}"


def str_to_masks(pos_s):
    bs, ss, ncs = pos_s.split()
    b = w = k = 0
    for i, ch in enumerate(bs):
        if ch != ".":
            bit = 1 << i
            if ch in "bB":
                b |= bit
            else:
                w |= bit
            if ch.isupper():
                k |= bit
    return b, w, k, (0 if ss == "b" else 1), int(ncs)


def bayes_elo_from_score(wins, draws, losses, opp_rating, draw_elo=197.0):
    tot = wins + draws + losses
    if tot == 0:
        return opp_rating, 0.0
    # Add 2/312 prior draws per game like score.mjs
    w_prior = 2.0 / 312.0 * tot
    theta = 10.0 ** (draw_elo / 400.0)
    a = 10.0 ** (opp_rating / 400.0)
    def score_fn(r):
        x = 10.0 ** (r / 400.0)
        up = theta * a / (x + theta * a)
        dn = theta * x / (a + theta * x)
        return wins * up - losses * dn + draws * (up - dn) + w_prior * (up - dn)
    lo, hi = -200.0, 3200.0
    for _ in range(80):
        mid = 0.5 * (lo + hi)
        if score_fn(mid) > 0:
            lo = mid
        else:
            hi = mid
    r_hat = 0.5 * (lo + hi)
    # 90% Wilson/t CI on score
    pts = [1.0] * wins + [0.5] * draws + [0.0] * losses
    mean = sum(pts) / tot
    var = sum((x - mean) ** 2 for x in pts) / max(1, tot - 1)
    se = math.sqrt(var / tot)
    return r_hat, 1.645 * se


def _ladder_worker(args):
    eng_path, rung_cfg, items, base_nodes, jitter = args
    M = load_mod(eng_path, "eng")
    if base_nodes is not None and hasattr(M, "BASE_NODES"):
        M.BASE_NODES = base_nodes
    p = subprocess.Popen(
        ["node", f"{BASE}/dev/house_bridge.mjs"],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True
    )
    def rpc(obj):
        p.stdin.write(json.dumps(obj) + "\n")
        p.stdin.flush()
        return json.loads(p.stdout.readline())

    eng = M.Engine()
    results = []
    tot_nodes = 0
    tot_moves = 0
    tot_time = 0.0
    max_move_t = 0.0

    for idx, (bname, bmoves, our_colour, seed) in items:
        spos = start_pos_for(rung_cfg["handicap"], our_colour)
        res = rpc({
            "cmd": "new",
            "gid": idx,
            "start_pos": spos,
            "ballot_moves": bmoves,
            "depth": rung_cfg["depth"],
            "nodes": rung_cfg["nodes"],
            "seed": seed,
            "jitter": jitter,
        })
        if "error" in res:
            continue
        eng.tt.clear()
        if isinstance(eng.hist, dict):
            eng.hist.clear()
        else:
            eng.hist[:] = [0] * len(eng.hist)
        eng.last_ply = 999
        if hasattr(eng, "new_game"):
            eng.new_game()

        # After 3-ply ballot, White (stm=1) is to move.
        # If our_colour == 0 (Black), house plays White's move first!
        if our_colour == 0 and res["end"] is None:
            res = rpc({"cmd": "step", "gid": idx, "house_turn": True})

        while res["end"] is None:
            t0 = time.perf_counter()
            mv = eng.choose_move(res["pos"], res["legal"], rung_cfg["rating"], res["plies"])
            dt = time.perf_counter() - t0
            tot_time += dt
            if dt > max_move_t:
                max_move_t = dt
            tot_nodes += getattr(eng, "nodes", 0)
            tot_moves += 1
            res = rpc({"cmd": "step", "gid": idx, "move": mv, "house_turn": True})

        rpc({"cmd": "drop", "gid": idx})
        end = res["end"]
        if end["result"] == "draw":
            pts = 0.5
        elif (end["result"] == "black" and our_colour == 0) or (end["result"] == "white" and our_colour == 1):
            pts = 1.0
        else:
            pts = 0.0
        results.append((idx // 2, our_colour, pts, end["reason"], res["plies"]))

    p.stdin.close()
    p.wait()
    return results, tot_nodes, tot_moves, tot_time, max_move_t


def run_ladder(args):
    rung_cfg = RUNGS[args.target]
    ballots = load_ballots()
    # Select evenly spaced ballots up to args.n_ballots
    n_b = min(args.n_ballots, len(ballots))
    step = len(ballots) / n_b
    chosen = [ballots[int(i * step)] for i in range(n_b)]
    items = []
    idx = 0
    for bi, (bname, bmoves) in enumerate(chosen):
        for our_colour in (0, 1):
            items.append((idx, (bname, bmoves, our_colour, 10007 + idx)))
            idx += 1
    chunks = [items[i::args.workers] for i in range(args.workers) if items[i::args.workers]]
    t0 = time.perf_counter()
    with mp.Pool(len(chunks)) as pool:
        outs = pool.map(_ladder_worker, [(args.eng_a, rung_cfg, c, args.bn, args.jitter) for c in chunks])
    wall = time.perf_counter() - t0

    all_res = []
    tot_nodes = tot_moves = 0
    tot_time = max_move_t = 0.0
    for res, nd, mv, tm, mt in outs:
        all_res.extend(res)
        tot_nodes += nd; tot_moves += mv; tot_time += tm
        if mt > max_move_t:
            max_move_t = mt

    W = sum(1 for _, _, p, _, _ in all_res if p == 1.0)
    D = sum(1 for _, _, p, _, _ in all_res if p == 0.5)
    L = sum(1 for _, _, p, _, _ in all_res if p == 0.0)
    tot = len(all_res)
    score = (W + 0.5 * D) / tot if tot else 0.0
    elo, ci90 = bayes_elo_from_score(W, D, L, rung_cfg["rating"])
    # Paired-ballot CI
    by_pair = {}
    for pair_id, col, pts, _, _ in all_res:
        by_pair.setdefault(pair_id, []).append(pts)
    pair_means = [sum(v) / len(v) for v in by_pair.values()]
    p_mean = sum(pair_means) / len(pair_means)
    p_var = sum((x - p_mean) ** 2 for x in pair_means) / max(1, len(pair_means) - 1)
    p_ci90 = 1.645 * math.sqrt(p_var / len(pair_means))
    nps = tot_nodes / tot_time if tot_time > 0 else 0.0
    print(
        f"LADDER {os.path.basename(args.eng_a)} vs {args.target}({rung_cfg['rating']}) "
        f"[{tot}g, BN={args.bn or 'default'}, jitter={args.jitter}, {wall:.1f}s]: "
        f"{W}W {D}D {L}L = {score:.3f} +/- {p_ci90:.3f} (90% CI) | "
        f"EstElo={elo:.0f} | {tot_nodes//max(1,tot_moves)} n/mv, {nps:.0f} NPS, max_mv={max_move_t*1000:.0f}ms",
        flush=True,
    )


def _match_worker(args):
    pa, pb, items, bn_a, bn_b, opp_rating, handicap = args
    MA = load_mod(pa, "ma")
    MB = load_mod(pb, "mb")
    if bn_a is not None and hasattr(MA, "BASE_NODES"):
        MA.BASE_NODES = bn_a
    if bn_b is not None and hasattr(MB, "BASE_NODES"):
        MB.BASE_NODES = bn_b
    ea, eb = MA.Engine(), MB.Engine()
    results = []
    stats = [[0, 0, 0.0], [0, 0, 0.0]]  # nodes, moves, time
    for pair_id, (bname, bmoves, a_colour) in items:
        for eng, M in ((ea, MA), (eb, MB)):
            eng.tt.clear()
            if isinstance(eng.hist, dict):
                eng.hist.clear()
            else:
                eng.hist[:] = [0] * len(eng.hist)
            eng.last_ply = 999
            if hasattr(eng, "new_game"):
                eng.new_game()

        b, w, k, stm, nc = str_to_masks(start_pos_for(handicap, a_colour))
        plies = 0
        illegal_ballot = False
        for mv_str in bmoves:
            jm = MA.jump_mask(b, w, k, stm)
            mvs = MA.gen_caps(b, w, k, stm, jm, True) if jm else MA.gen_quiets(b, w, k, stm, True)
            pick = next((m for m in mvs if m[5] == mv_str), None)
            if pick is None:
                illegal_ballot = True
                break
            nc = 0 if jm else nc + 1
            b, w, k, stm = pick[0], pick[1], pick[2], stm ^ 1
            plies += 1
        if illegal_ballot:
            continue

        out_black = 0.5
        while plies < 400:
            if nc >= 40:
                out_black = 0.5
                break
            jm = MA.jump_mask(b, w, k, stm)
            mvs = MA.gen_caps(b, w, k, stm, jm, True) if jm else MA.gen_quiets(b, w, k, stm, True)
            if not mvs:
                out_black = 0.0 if stm == 0 else 1.0
                break
            is_a = (stm == a_colour)
            eng = ea if is_a else eb
            sid = 0 if is_a else 1
            legal = sorted(m[5] for m in mvs)
            t0 = time.perf_counter()
            choice = eng.choose_move(pos_str(b, w, k, stm, nc), legal, opp_rating, plies)
            dt = time.perf_counter() - t0
            stats[sid][0] += getattr(eng, "nodes", 0)
            stats[sid][1] += 1
            stats[sid][2] += dt
            pick = next(m for m in mvs if m[5] == choice)
            nc = 0 if jm else nc + 1
            b, w, k, stm = pick[0], pick[1], pick[2], stm ^ 1
            plies += 1

        pts_a = out_black if a_colour == 0 else (1.0 - out_black)
        results.append((pair_id, a_colour, pts_a))
    return results, stats


def run_match(args):
    ballots = load_ballots()
    n_b = min(args.n_ballots, len(ballots))
    step = len(ballots) / n_b
    chosen = [ballots[int(i * step)] for i in range(n_b)]
    items = []
    for bi, (bname, bmoves) in enumerate(chosen):
        for a_col in (0, 1):
            items.append((bi, (bname, bmoves, a_col)))
    chunks = [items[i::args.workers] for i in range(args.workers) if items[i::args.workers]]
    bn_a = args.bn
    bn_b = args.bnb if args.bnb is not None else args.bn
    t0 = time.perf_counter()
    with mp.Pool(len(chunks)) as pool:
        outs = pool.map(_match_worker, [(args.eng_a, args.target, c, bn_a, bn_b, args.opp, []) for c in chunks])
    wall = time.perf_counter() - t0
    all_res = []
    st = [[0, 0, 0.0], [0, 0, 0.0]]
    for res, s in outs:
        all_res.extend(res)
        for i in (0, 1):
            for j in range(3):
                st[i][j] += s[i][j]
    W = sum(1 for _, _, p in all_res if p == 1.0)
    D = sum(1 for _, _, p in all_res if p == 0.5)
    L = sum(1 for _, _, p in all_res if p == 0.0)
    tot = len(all_res)
    score = (W + 0.5 * D) / tot if tot else 0.0
    by_pair = {}
    for pid, _, p in all_res:
        by_pair.setdefault(pid, []).append(p)
    pmeans = [sum(v) / len(v) for v in by_pair.values()]
    pm = sum(pmeans) / len(pmeans)
    pv = sum((x - pm) ** 2 for x in pmeans) / max(1, len(pmeans) - 1)
    ci90 = 1.645 * math.sqrt(pv / len(pmeans))
    elo_diff = -400.0 * math.log10(max(1e-4, 1.0 / max(1e-4, min(0.9999, score)) - 1.0)) if 0 < score < 1 else (400 if score == 1 else -400)
    nps_a = st[0][0] / max(1e-9, st[0][2])
    nps_b = st[1][0] / max(1e-9, st[1][2])
    print(
        f"MATCH A={os.path.basename(args.eng_a)} vs B={os.path.basename(args.target)} "
        f"[{tot}g, BN={bn_a}/{bn_b}, opp={args.opp}, {wall:.1f}s]: "
        f"A {W}W {D}D {L}L = {score:.3f} +/- {ci90:.3f} (90% CI, dElo={elo_diff:+.0f}) | "
        f"A {st[0][0]//max(1,st[0][1])} n/mv ({nps_a:.0f} NPS) | B {st[1][0]//max(1,st[1][1])} n/mv ({nps_b:.0f} NPS)",
        flush=True,
    )


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["ladder", "match"])
    ap.add_argument("eng_a")
    ap.add_argument("target")
    ap.add_argument("n_ballots", type=int, nargs="?", default=50)
    ap.add_argument("--bn", type=int, default=None)
    ap.add_argument("--bnb", type=int, default=None)
    ap.add_argument("--opp", type=int, default=1385)
    ap.add_argument("--jitter", type=int, default=4)
    ap.add_argument("--workers", type=int, default=3)
    args = ap.parse_args()
    if args.mode == "ladder":
        run_ladder(args)
    else:
        run_match(args)


if __name__ == "__main__":
    main()
