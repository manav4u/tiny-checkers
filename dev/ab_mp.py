"""Parallel A/B match harness using multiprocessing across CPU cores."""
import importlib.util
import multiprocessing as mp
import os
import random
import sys
import time


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def pos_str(b, w, k, stm, nc):
    s = "".join(
        ("B" if (k >> i) & 1 else "b")
        if (b >> i) & 1
        else ("W" if (k >> i) & 1 else "w")
        if (w >> i) & 1
        else "."
        for i in range(32)
    )
    return f"{s} {'b' if stm == 0 else 'w'} {nc}"


def _worker(args):
    path_a, path_b, seeds, base_nodes_a, base_nodes_b, opp_rating = args
    A = load(path_a, "mod_a")
    B = load(path_b, "mod_b")
    A.BASE_NODES = base_nodes_a
    B.BASE_NODES = base_nodes_b
    G = A

    def legal(b, w, k, stm):
        jm = G.jump_mask(b, w, k, stm)
        mv = G.gen_caps(b, w, k, stm, jm, True) if jm else G.gen_quiets(b, w, k, stm, True)
        return jm, mv

    ea, eb = A.Engine(), B.Engine()
    stats = {0: [0, 0, 0.0], 1: [0, 0, 0.0]}
    W = D = L = 0
    score = 0.0

    for seed in seeds:
        for cand_black in (True, False):
            ea.tt.clear()
            eb.tt.clear()
            if isinstance(ea.hist, dict):
                ea.hist.clear()
            else:
                ea.hist[:] = [0] * len(ea.hist)
            if isinstance(eb.hist, dict):
                eb.hist.clear()
            else:
                eb.hist[:] = [0] * len(eb.hist)
            rng = random.Random(seed)
            engines = {0: (1, eb) if cand_black else (0, ea), 1: (0, ea) if cand_black else (1, eb)}
            b, w, k, stm, nc = 0x00000FFF, 0xFFF00000, 0, 0, 0
            for _ in range(6):
                jm, mv = legal(b, w, k, stm)
                if not mv:
                    out_black = 0.0 if stm == 0 else 1.0
                    break
                pick = rng.choice(mv)
                nc = 0 if jm else nc + 1
                b, w, k, stm = pick[0], pick[1], pick[2], stm ^ 1
            else:
                plies = 6
                out_black = 0.5
                while plies < 400:
                    if nc >= 40:
                        out_black = 0.5
                        break
                    jm, mv = legal(b, w, k, stm)
                    if not mv:
                        out_black = 0.0 if stm == 0 else 1.0
                        break
                    side_id, eng = engines[stm]
                    t0 = time.perf_counter()
                    choice = eng.choose_move(pos_str(b, w, k, stm, nc), sorted(m[5] for m in mv), opp_rating, plies)
                    dt = time.perf_counter() - t0
                    stats[side_id][0] += getattr(eng, "nodes", 0)
                    stats[side_id][1] += 1
                    stats[side_id][2] += dt
                    pick = next(m for m in mv if m[5] == choice)
                    nc = 0 if jm else nc + 1
                    b, w, k, stm = pick[0], pick[1], pick[2], stm ^ 1
                    plies += 1

            out_cand = out_black if cand_black else 1.0 - out_black
            score += out_cand
            if out_cand == 1.0:
                W += 1
            elif out_cand == 0.5:
                D += 1
            else:
                L += 1
    return W, D, L, score, stats


def run_ab(path_a, path_b, n_pairs=40, base_nodes_a=12000, opp_rating=1385, workers=4, base_nodes_b=None):
    if base_nodes_b is None:
        base_nodes_b = base_nodes_a
    seeds = [1000 + g for g in range(n_pairs)]
    chunks = [seeds[i::workers] for i in range(workers) if seeds[i::workers]]
    t0 = time.perf_counter()
    with mp.Pool(len(chunks)) as pool:
        res = pool.map(_worker, [(path_a, path_b, c, base_nodes_a, base_nodes_b, opp_rating) for c in chunks])
    W = sum(r[0] for r in res)
    D = sum(r[1] for r in res)
    L = sum(r[2] for r in res)
    score = sum(r[3] for r in res)
    tot = 2 * n_pairs
    na = sum(r[4][0][0] for r in res)
    ma = sum(r[4][0][1] for r in res)
    ta = sum(r[4][0][2] for r in res)
    nb = sum(r[4][1][0] for r in res)
    mb = sum(r[4][1][1] for r in res)
    tb = sum(r[4][1][2] for r in res)
    wall = time.perf_counter() - t0
    print(
        f"A={path_a} vs B={path_b} ({tot}g, BN={base_nodes_a}/{base_nodes_b}, opp={opp_rating}, {wall:.1f}s): "
        f"B W{W}-D{D}-L{L} ({score/tot*100:.1f}%) | "
        f"A {na//max(1,ma)} n/mv ({ta:.1f}s) | B {nb//max(1,mb)} n/mv ({tb:.1f}s)",
        flush=True,
    )


if __name__ == "__main__":
    pa = sys.argv[1]
    pb = sys.argv[2]
    np = int(sys.argv[3]) if len(sys.argv) > 3 else 40
    bn = int(sys.argv[4]) if len(sys.argv) > 4 else 12000
    opp = int(sys.argv[5]) if len(sys.argv) > 5 else 1385
    bnb = int(sys.argv[6]) if len(sys.argv) > 6 else bn
    run_ab(pa, pb, np, bn, opp, base_nodes_b=bnb)
